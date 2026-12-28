"""Read captured Vercel CLI JSONL locally; never query an account or infer billing.

The manifest is an SEO Recipes capture contract, not a Vercel API payload.
Provider records remain observations: requestId and invocationId are not event IDs.
"""
import argparse
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath
import re
import sys

MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_TOTAL_BYTES = 16 * 1024 * 1024
MAX_CAPTURES = 32
MAX_RECORDS = 20000
SOURCE_TYPES = {"runtime": "log", "requests": "request", "function-invocations": "invocation"}
IDENTITY_FIELDS = ("projectId", "environment", "deploymentId", "requestId", "invocationId")
STRING_FIELDS = IDENTITY_FIELDS + ("pathType", "errorCode", "level", "cacheResult", "functionStartType")
MEASURES = ("functionDurationMs", "functionCpuTimeMs", "coldStartDurationMs", "peakMemoryMb")
TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$")


def known(value):
    return isinstance(value, str) and bool(value.strip())


def timestamp(value):
    """Explicit timezone and at most microsecond precision, including on Python 3.9."""
    if not isinstance(value, str) or not TIME_RE.fullmatch(value) or value.endswith("-00:00"):
        raise ValueError("invalid timestamp")
    text = value.replace("Z", "+00:00")
    if int(text[-5:-3]) > 23 or int(text[-2:]) > 59:
        raise ValueError("invalid timezone offset")
    text = re.sub(r"\.(\d{1,6})(?=[+-])", lambda m: "." + m[1].ljust(6, "0"), text)
    try:
        return datetime.fromisoformat(text).astimezone(timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise ValueError("invalid timestamp") from exc


def utc(value):
    return value.isoformat(timespec="microseconds").replace("+00:00", "Z")


def strict_json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    def reject_constant(_):
        raise ValueError("non-finite JSON number")

    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("non-finite JSON number")
        return number

    return json.loads(text, object_pairs_hook=pairs, parse_constant=reject_constant, parse_float=finite_float)


def json_lines(body):
    if not isinstance(body, bytes) or len(body) > MAX_FILE_BYTES:
        raise ValueError("invalid capture size")
    try:
        text = body.decode("utf-8", errors="strict")
        lines = text.split("\n") if text else []
        if lines and lines[-1] == "":
            lines.pop()
        rows = [strict_json(line) for line in lines]
    except (ValueError, UnicodeError) as exc:
        raise ValueError("invalid UTF-8 JSONL capture") from exc
    if any(not isinstance(row, dict) for row in rows):
        raise ValueError("JSONL lines must be objects")
    return rows


def field(data, name, selected):
    if name not in data:
        return {"state": "EXCLUDED" if selected is not None and name not in selected else "MISSING", "value": None}
    if data[name] is None:
        return {"state": "NULL", "value": None}
    return {"state": "PRESENT", "value": data[name]}


def normalize_record(data, capture, ordinal):
    selected = capture.get("fields")
    values = {name: field(data, name, selected) for name in STRING_FIELDS + MEASURES + ("timestamp", "httpStatus", "truncated")}
    issues = []
    for name in STRING_FIELDS:
        item = values[name]
        if item["state"] == "PRESENT" and not isinstance(item["value"], str):
            item.update(state="INVALID", value=None)
        elif item["state"] == "PRESENT" and not item["value"].strip() and name != "errorCode":
            item.update(state="EMPTY", value=None)
    for name in MEASURES:
        item = values[name]
        if item["state"] == "PRESENT":
            value = item["value"]
            if type(value) not in (int, float) or not math.isfinite(value) or value < -1:
                item.update(state="INVALID", value=None)
            elif value == -1:
                item.update(state="NOT_RECORDED", value=None)
            elif value < 0:
                item.update(state="INVALID", value=None)
    status = values["httpStatus"]
    if status["state"] == "PRESENT" and not (type(status["value"]) is int and 100 <= status["value"] <= 599):
        status.update(state="INVALID", value=None)
    truncated = values["truncated"]
    if truncated["state"] == "PRESENT" and type(truncated["value"]) is not bool:
        truncated.update(state="INVALID", value=None)
    time = values["timestamp"]
    if time["state"] == "PRESENT":
        try:
            if capture.get("timestamp_encoding") == "iso8601":
                parsed = timestamp(time["value"])
            elif capture.get("timestamp_encoding") == "epoch_ms" and type(time["value"]) is int:
                parsed = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=time["value"])
            else:
                raise ValueError("timestamp encoding unknown")
            time["value"] = utc(parsed)
            start, end = window(capture.get("window"))
            if not start <= parsed < end:
                issues.append("record_outside_requested_window")
        except (ValueError, TypeError, OverflowError):
            time.update(state="INVALID", value=None)
            issues.append("record_timestamp_invalid")
    if selected is not None and set(data) - set(selected):
        issues.append("projection_manifest_mismatch")
    scope = capture.get("scope") if isinstance(capture.get("scope"), dict) else {}
    for api, local in (("projectId", "project_id"), ("environment", "environment"), ("deploymentId", "deployment_id")):
        item = values[api]
        if known(scope.get(local)) and item["state"] == "PRESENT" and item["value"] != scope[local]:
            issues.append("record_scope_mismatch")
    if capture["source"] == "requests" and values["pathType"]["value"] == "background_func":
        issues.append("background_record_in_requests_source")
    if values["truncated"]["value"] is True:
        issues.append("runtime_record_truncated")
    try:
        start, end = window(capture.get("window"))
        record_window = {"start": utc(start), "end": utc(end)}
    except ValueError:
        record_window = None
    error = values["errorCode"]
    outcome = "UNKNOWN"
    if capture["source"] == "function-invocations" and error["state"] == "PRESENT":
        outcome = "REPORTED_ERROR" if error["value"] else "NO_REPORTED_ERROR"
    return {"observation": {"capture_id": capture["capture_id"], "ordinal": ordinal},
            "source": capture["source"], "team_id": scope.get("team_id"),
            "scope_evidence_known": known(capture.get("scope_evidence")) and
                all(known(scope.get(key)) for key in ("team_id", "project_id", "environment")),
            "window": record_window,
            "fields": values, "invocation_outcome": outcome,
            "issues": sorted(set(issues))}


def window(value):
    if not isinstance(value, dict):
        raise ValueError("missing window")
    start, end = timestamp(value.get("start")), timestamp(value.get("end"))
    if start >= end:
        raise ValueError("invalid window")
    return start, end


def _read_artifact(descriptor, loader, issues, stream):
    if descriptor is None:
        issues.append(stream + "_not_captured")
        return None, None
    if not isinstance(descriptor, dict) or not known(descriptor.get("path")):
        raise ValueError("invalid artifact descriptor")
    path = Path(descriptor["path"])
    if PureWindowsPath(descriptor["path"]).anchor or ".." in path.parts or "\\" in descriptor["path"]:
        raise ValueError("artifact must be relative to the manifest")
    body = loader(descriptor["path"])
    if not isinstance(body, bytes) or len(body) > MAX_FILE_BYTES:
        raise ValueError("capture exceeds local byte budget")
    digest = hashlib.sha256(body).hexdigest()
    if descriptor.get("sha256") is None:
        issues.append(stream + "_integrity_unknown")
    elif descriptor["sha256"] != digest:
        raise ValueError("artifact digest mismatch")
    return body, digest


def analyze_capture(capture, loader):
    if not isinstance(capture, dict) or capture.get("source") not in SOURCE_TYPES:
        raise ValueError("unknown log source")
    if not all(known(capture.get(key)) for key in ("capture_id", "query_id")):
        raise ValueError("local capture and query IDs are required")
    if type(capture.get("page_index")) is not int or capture["page_index"] < 0:
        raise ValueError("invalid local page index")
    if type(capture.get("records_only")) is not bool:
        raise ValueError("explicit records_only is required")
    selected = capture.get("fields")
    if selected is not None and (not isinstance(selected, list) or not selected or
                                 not all(known(name) for name in selected) or len(set(selected)) != len(selected)):
        raise ValueError("fields must be null or a unique nonempty list")
    issues = []
    if capture.get("timestamp_encoding") not in ("iso8601", "epoch_ms"):
        issues.append("timestamp_encoding_unknown")
    try:
        start, end = window(capture.get("window"))
        captured = timestamp(capture.get("captured_at"))
        if captured < end:
            raise ValueError("capture precedes query end")
    except ValueError:
        start = end = captured = None
        issues.append("window_or_capture_time_unknown")
    scope = capture.get("scope") if isinstance(capture.get("scope"), dict) else {}
    if not all(known(scope.get(key)) for key in ("team_id", "project_id", "environment")) or not known(capture.get("scope_evidence")):
        issues.append("scope_unknown")
    if not isinstance(capture.get("filter"), str):
        issues.append("filter_unknown")
    if not re.fullmatch(r"\d+\.\d+\.\d+", str(capture.get("cli_version", ""))):
        issues.append("cli_version_unknown")
    elif capture["records_only"] or selected is not None:
        if tuple(map(int, capture["cli_version"].split("."))) < (69, 6, 0):
            issues.append("output_modifiers_before_69_6_0")
    if "cursor_in" not in capture or not (capture["cursor_in"] is None or known(capture["cursor_in"])):
        issues.append("input_cursor_unknown")
    if type(capture.get("exit_code")) is not int or capture["exit_code"] != 0:
        issues.append("command_did_not_confirm_success")
    bodies, hashes = {}, {}
    for stream in ("stdout", "stderr"):
        bodies[stream], hashes[stream] = _read_artifact(capture.get(stream), loader, issues, stream)
    records, summaries, warnings = [], [], []
    for stream in ("stdout", "stderr"):
        for line in json_lines(bodies[stream] or b""):
            if capture["records_only"] and stream == "stdout":
                if line.get("type") in SOURCE_TYPES.values() and isinstance(line.get("data"), dict):
                    raise ValueError("typed envelope in records-only stdout")
                records.append(line)
                continue
            kind = line.get("type")
            if kind in SOURCE_TYPES.values():
                if stream != "stdout" or kind != SOURCE_TYPES[capture["source"]] or not isinstance(line.get("data"), dict):
                    raise ValueError("record source or channel mismatch")
                if summaries:
                    raise ValueError("record after summary")
                records.append(line["data"])
            elif kind in ("summary", "warning"):
                if stream != ("stderr" if capture["records_only"] else "stdout"):
                    issues.append("metadata_channel_mismatch")
                if kind == "summary":
                    summaries.append(line)
                else:
                    if summaries:
                        issues.append("warning_after_summary")
                    warnings.append(line.get("reason"))
            elif line.get("status") == "error":
                issues.append("cli_error_document")
            else:
                raise ValueError("unrecognized CLI JSONL line")
    if len(records) > MAX_RECORDS:
        raise ValueError("too many captured records")
    summary = summaries[0] if len(summaries) == 1 else None
    if summary is None:
        issues.append("summary_missing_or_ambiguous")
    pagination = {"has_more": None, "next": None}
    excluded = None
    if summary is not None:
        if type(summary.get("recordsReturned")) is not int or summary["recordsReturned"] != len(records):
            issues.append("summary_record_count_mismatch")
        try:
            if window(summary.get("timeRange")) != (start, end):
                issues.append("summary_window_mismatch")
        except ValueError:
            issues.append("summary_window_unknown")
        page = summary.get("pagination")
        if isinstance(page, dict) and type(page.get("hasMore")) is bool and "next" in page:
            if (page["hasMore"] and known(page["next"])) or (page["hasMore"] is False and page["next"] is None):
                pagination = {"has_more": page["hasMore"], "next": page["next"]}
            else:
                issues.append("pagination_inconsistent")
        else:
            issues.append("pagination_unknown")
        if isinstance(summary.get("excludedIntervals"), list):
            excluded = summary["excludedIntervals"]
            try:
                for interval in excluded:
                    window(interval)
            except ValueError:
                issues.append("excluded_intervals_invalid")
            if excluded:
                issues.append("excluded_intervals_present")
        else:
            issues.append("excluded_intervals_unknown")
    if "stream_gap" in warnings:
        issues.append("stream_gap_warning")
    if any(reason not in ("deprecated", "limit_clamped", "stream_gap") for reason in warnings):
        issues.append("unknown_warning")
    retention = capture.get("retention") if isinstance(capture.get("retention"), dict) else {}
    retention_state = "UNKNOWN"
    try:
        earliest = timestamp(retention.get("available_since"))
        if not known(retention.get("evidence")) or start is None or earliest > captured:
            raise ValueError("unknown retention evidence")
        retention_state = "REQUESTED_WINDOW_AVAILABLE" if start >= earliest else "OUTSIDE_AVAILABLE_WINDOW"
    except ValueError:
        pass
    if retention_state != "REQUESTED_WINDOW_AVAILABLE":
        issues.append("retention_" + retention_state.lower())
    normalized = [normalize_record(row, capture, ordinal) for ordinal, row in enumerate(records)]
    for row in normalized:
        issues.extend(row["issues"])
    return {"capture_id": capture["capture_id"], "query_id": capture["query_id"],
            "source": capture["source"], "page_index": capture["page_index"],
            "cursor_in": capture.get("cursor_in"), "scope": deepcopy(scope),
            "window": {"start": utc(start), "end": utc(end)} if start else None,
            "filter": capture.get("filter"), "records_only": capture["records_only"], "fields": selected,
            "cli_version": capture.get("cli_version"), "timestamp_encoding": capture.get("timestamp_encoding"),
            "artifact_sha256": hashes, "observed_records": len(records), "pagination": pagination,
            "excluded_intervals": excluded, "retention_state": retention_state,
            "warnings": warnings, "issues": sorted(set(issues)), "records": normalized}


def query_report(captures):
    pages = sorted(captures, key=lambda row: row["page_index"])
    issues = [issue for page in pages for issue in page["issues"]]
    context = lambda page: (page["source"], page["scope"], page["window"], page["filter"])
    if any(context(page) != context(pages[0]) for page in pages[1:]):
        issues.append("query_context_changed")
    profile = lambda page: (page["records_only"], page["fields"], page["cli_version"], page["timestamp_encoding"])
    if any(profile(page) != profile(pages[0]) for page in pages[1:]):
        issues.append("output_profile_changed_between_pages")
    if [page["page_index"] for page in pages] != list(range(len(pages))):
        issues.append("page_sequence_incomplete_or_duplicated")
    expected, seen = None, set()
    for index, page in enumerate(pages):
        if page["cursor_in"] != expected:
            issues.append("cursor_chain_mismatch")
        more, following = page["pagination"]["has_more"], page["pagination"]["next"]
        if index + 1 < len(pages) and more is not True:
            issues.append("continuation_without_has_more")
        if following is not None:
            if following in seen or following == page["cursor_in"]:
                issues.append("cursor_loop")
            seen.add(following)
        expected = following
    last_more = pages[-1]["pagination"]["has_more"]
    if last_more is True:
        issues.append("more_pages_available")
    return {"query_id": pages[0]["query_id"], "source": pages[0]["source"],
            "capture_state": "CAPTURED_QUERY" if not issues else "INCOMPLETE_EVIDENCE",
            "pagination_state": "EXHAUSTED" if last_more is False and not any("cursor" in s or "continuation" in s or "page_sequence" in s or s == "query_context_changed" for s in issues)
            else "MORE_AVAILABLE" if last_more is True else "UNKNOWN",
            "observed_records": sum(page["observed_records"] for page in pages),
            "population_completeness": "NOT_ESTABLISHED", "population_count": None,
            "issues": sorted(set(issues))}


def correlate(records):
    requests, invocations, unlinked = {}, {}, []
    def value(row, key):
        item = row["fields"][key]
        return item["value"] if item["state"] == "PRESENT" else None
    for row in records:
        scope = (row["team_id"], value(row, "projectId"), value(row, "environment"), value(row, "deploymentId"))
        interval = row["window"]
        valid = all(known(item) for item in scope) and row["scope_evidence_known"] and not row["issues"] and value(row, "timestamp") is not None and interval is not None
        context = scope + ((interval["start"], interval["end"]) if interval else (None, None))
        request, invocation = value(row, "requestId"), value(row, "invocationId")
        if valid and known(request):
            key = context + (request,)
            group = requests.setdefault(key, {"scope": list(scope), "window": interval, "request_id": request,
                "runtime": [], "requests": [], "function-invocations": [], "relation": "SHARED_REQUEST_ID_ONLY"})
            group[row["source"]].append(row["observation"])
        else:
            reason = "BACKGROUND_WITHOUT_REQUEST_ID" if valid and row["source"] == "function-invocations" and value(row, "pathType") == "background_func" and not known(request) else "UNKNOWN_SCOPE_TIME_OR_REQUEST_ID"
            unlinked.append({**row["observation"], "reason": reason})
        if valid and row["source"] == "function-invocations" and known(invocation):
            key = context + (invocation,)
            group = invocations.setdefault(key, {"scope": list(scope), "window": interval, "invocation_id": invocation, "records": [], "request_ids": [], "relation": "SHARED_INVOCATION_ID_ONLY"})
            group["records"].append(row["observation"])
            if known(request) and request not in group["request_ids"]:
                group["request_ids"].append(request)
    return {"request_groups": list(requests.values()), "invocation_groups": list(invocations.values()),
            "unlinked": unlinked, "event_deduplication": "NOT_PERFORMED", "causality": "NOT_ESTABLISHED"}


def analyze(manifest, loader):
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        raise ValueError("unsupported local manifest schema")
    captures = manifest.get("captures")
    if not isinstance(captures, list) or not 1 <= len(captures) <= MAX_CAPTURES:
        raise ValueError("capture budget exceeded or no manifest captures")
    total_bytes = 0
    def bounded_loader(path):
        nonlocal total_bytes
        body = loader(path)
        total_bytes += len(body)
        if total_bytes > MAX_TOTAL_BYTES:
            raise ValueError("total capture byte budget exceeded")
        return body
    seen, reports, duplicates = {}, [], []
    for capture in captures:
        report = analyze_capture(capture, bounded_loader)
        identity = report["capture_id"]
        signature = (capture, report["artifact_sha256"])
        if identity in seen:
            if seen[identity] != signature:
                raise ValueError("conflicting local capture identity")
            duplicates.append(identity)
            continue
        seen[identity] = signature
        reports.append(report)
    records = [row for capture in reports for row in capture["records"]]
    if len(records) > MAX_RECORDS:
        raise ValueError("total record budget exceeded")
    by_query = defaultdict(list)
    for report in reports:
        by_query[report["query_id"]].append(report)
    queries = [query_report(pages) for pages in by_query.values()]
    return {"schema_version": 1, "capture_state": "CAPTURED_QUERIES" if all(q["capture_state"] == "CAPTURED_QUERY" for q in queries) else "INCOMPLETE_EVIDENCE",
            "observed_records": {source: sum(row["source"] == source for row in records) for source in SOURCE_TYPES},
            "duplicate_captures_ignored": duplicates, "queries": queries, "captures": reports,
            "correlation": correlate(records), "billing_events": None,
            "population_completeness": "NOT_ESTABLISHED", "live_qualification": "NOTRUN"}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Analyze local Vercel CLI JSONL and capture manifests; no network.")
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args(argv)
    try:
        root = args.manifest.resolve().parent
        def read(path):
            target = (root / path).resolve()
            if not target.is_relative_to(root):
                raise ValueError("artifact escapes manifest directory")
            with target.open("rb") as handle:
                return handle.read(MAX_FILE_BYTES + 1)
        with args.manifest.open("rb") as handle:
            body = handle.read(MAX_FILE_BYTES + 1)
        if len(body) > MAX_FILE_BYTES:
            raise ValueError("manifest exceeds byte budget")
        report = analyze(strict_json(body.decode("utf-8")), read)
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
        return 0 if report["capture_state"] == "CAPTURED_QUERIES" else 2
    except (ValueError, UnicodeError, OSError, TypeError, OverflowError):
        print("Invalid local manifest or capture; no completeness or correlation claim was produced.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
