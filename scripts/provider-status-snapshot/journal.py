#!/usr/bin/env python3
"""Validate manually reviewed journal fixtures without network or downtime math.

This is a separate editorial schema, not a raw capture or an automatic provider
adapter. Provider statements remain statements; OBSERVED is never promoted to an
incident. Python 3.10+, standard library only.
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

STATUSES = {
    "incident": {"INVESTIGATING", "IDENTIFIED", "MONITORING", "UNRESOLVED",
                 "RESOLVED", "CANCELLED_NO_CUSTOMER_IMPACT"},
    "maintenance": {"SCHEDULED", "IN_PROGRESS", "VERIFYING", "COMPLETED", "CANCELLED"},
    "observation": {"OBSERVED"},
    "change": {"ANNOUNCED"},
}
TIME_FIELDS = {"published_at", "last_update_at", "closed_at", "impact_started_at",
               "impact_ended_at", "scheduled_start", "scheduled_end"}
FIELDS = {"provider", "id", "identity_kind", "kind", "status", "provider_status",
          "evidence", "impact", "scope", "source_urls", "source_timezone", "times",
          "source_clock", "impact_start_precision", "effective_on", "announced_on",
          "metrics", "document", "note", "checked_at", "source_updated_at",
          "source_document"}
REQUIRED = {"provider", "id", "identity_kind", "kind", "status", "provider_status",
            "evidence", "impact", "scope", "source_urls", "source_timezone",
            "times", "document", "note"}
METRICS = {"latency_city_count", "traceroute_city_count", "unresponsive_city_count"}
CLOSED = {"RESOLVED", "CANCELLED_NO_CUSTOMER_IMPACT", "COMPLETED", "CANCELLED"}


def moment(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("time must be an ISO 8601 string with explicit UTC offset")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.utcoffset() is None:
        raise ValueError("unknown time zone cannot be normalized to UTC")
    return result.astimezone(timezone.utc)


def require_text(value: object, field: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")


def key(record: dict) -> tuple[str, str]:
    # Kind/status/service may change; they must never create a second event ID.
    return record["provider"], record["id"]


def validate_record(record: dict) -> None:
    if not isinstance(record, dict) or set(record) - FIELDS or REQUIRED - set(record):
        raise ValueError("missing or unknown record field (downtime is not supported)")
    for field in ("provider", "id", "scope", "provider_status", "document", "note"):
        require_text(record[field], field)
    if record["identity_kind"] not in {"upstream", "local"}:
        raise ValueError("identity_kind must be upstream or local")
    if record["id"].startswith("local:") != (record["identity_kind"] == "local"):
        raise ValueError("local IDs must be explicit, not invented upstream IDs")
    kind, status = record["kind"], record["status"]
    if kind not in STATUSES or status not in STATUSES[kind]:
        raise ValueError("status is not valid for this kind")
    if record["impact"] not in {"confirmed", "possible", "none", "unknown"}:
        raise ValueError("invalid impact assessment")
    if record["evidence"] not in {"provider_notice", "provider_snapshot", "measurement"}:
        raise ValueError("invalid evidence type")
    if kind == "observation":
        if record["evidence"] not in {"provider_snapshot", "measurement"} or record["impact"] != "unknown":
            raise ValueError("observations do not confirm or deny customer impact")
    elif record["evidence"] != "provider_notice":
        raise ValueError("a measurement/snapshot cannot be promoted to a provider incident")
    if kind == "change" and record["impact"] != "unknown":
        raise ValueError("an announcement is not an impact assessment")
    urls = record["source_urls"]
    if not isinstance(urls, list) or not urls or len(set(urls)) != len(urls):
        raise ValueError("one or more unique source URLs are required")
    for url in urls:
        if not isinstance(url, str):
            raise ValueError("source URL must be a string")
        parsed = urlparse(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("expected a public HTTPS source URL without credentials")
    provenance_times = {name: moment(record[name]) for name in ("checked_at", "source_updated_at")
                        if record.get(name) is not None}
    if "source_updated_at" in provenance_times:
        if "checked_at" not in provenance_times:
            raise ValueError("source update time needs a separate retrieval time")
        if provenance_times["source_updated_at"] > provenance_times["checked_at"]:
            raise ValueError("source update time follows retrieval time")
    if "source_document" in record:
        source_document = record["source_document"]
        if kind != "change" or not isinstance(source_document, dict) or set(source_document) != {
                "url", "edition_on", "body_verified", "sha256", "previous_sha256",
                "independent_diff_verified"}:
            raise ValueError("invalid source-document provenance for a change")
        if source_document["url"] not in urls or type(source_document["body_verified"]) is not bool:
            raise ValueError("source document needs a cited URL and explicit verification state")
        if source_document["edition_on"] is not None:
            date.fromisoformat(source_document["edition_on"])
        for field in ("sha256", "previous_sha256"):
            value = source_document[field]
            if value is not None and (not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None):
                raise ValueError("document fingerprint must be SHA-256 or unknown/null")
        if source_document["body_verified"] and (
                source_document["sha256"] is None or source_document["edition_on"] is None):
            raise ValueError("verified document body needs its fingerprint and edition date")
        comparison = source_document["independent_diff_verified"]
        if comparison is not None and type(comparison) is not bool:
            raise ValueError("independent document comparison must be boolean or unknown/null")
        if comparison and (not source_document["body_verified"] or source_document["previous_sha256"] is None):
            raise ValueError("an independent document diff requires both verified editions")
    document = Path(record["document"])
    if document.is_absolute() or ".." in document.parts or document.suffix != ".md":
        raise ValueError("document must be a relative Markdown repository path")
    zone = record["source_timezone"]
    if zone is not None:
        require_text(zone, "source_timezone")
    times = record["times"]
    if not isinstance(times, dict) or set(times) - TIME_FIELDS:
        raise ValueError("unknown time field; no downtime calculation is supported")
    parsed_times = {name: moment(value) for name, value in times.items() if value is not None}
    if parsed_times and zone is None:
        raise ValueError("unknown source time zone must not acquire normalized timestamps")
    source_clock = record.get("source_clock", {})
    if not isinstance(source_clock, dict) or set(source_clock) - {"opened", "closed", "updated"}:
        raise ValueError("invalid literal source clock")
    for value in source_clock.values():
        require_text(value, "source_clock")
        if datetime.fromisoformat(value).utcoffset() is not None:
            raise ValueError("source_clock preserves literal unknown-zone time only")
    if source_clock and zone is not None:
        raise ValueError("known-zone time belongs in explicit-offset times")
    for first, last in (("published_at", "last_update_at"), ("closed_at", "last_update_at"),
                        ("impact_started_at", "impact_ended_at"), ("scheduled_start", "scheduled_end")):
        if first in parsed_times and last in parsed_times and parsed_times[first] > parsed_times[last]:
            raise ValueError(f"{last} precedes {first}")
    if source_clock.get("opened") and source_clock.get("closed"):
        if datetime.fromisoformat(source_clock["closed"]) < datetime.fromisoformat(source_clock["opened"]):
            raise ValueError("literal closing time precedes opening time")
    impact_times = {name for name in parsed_times if name.startswith("impact_")}
    if impact_times and record["impact"] != "confirmed":
        raise ValueError("unconfirmed impact cannot acquire an impact interval")
    precision = record.get("impact_start_precision")
    if "impact_started_at" in parsed_times:
        if precision not in {"exact", "approximate"}:
            raise ValueError("impact start requires explicit precision")
    elif precision is not None:
        raise ValueError("impact start precision without a start")
    if status == "CANCELLED_NO_CUSTOMER_IMPACT" and record["impact"] != "none":
        raise ValueError("cancelled/no-impact reports must not count as outages")
    has_closure = "closed_at" in parsed_times or "closed" in source_clock
    if (status in CLOSED) != has_closure:
        raise ValueError("closure requires an explicit source time and a closed status")
    if kind != "maintenance" and any(name.startswith("scheduled_") for name in parsed_times):
        raise ValueError("scheduled window belongs to a maintenance event")
    for name in ("effective_on", "announced_on"):
        if name in record:
            if kind != "change" or not isinstance(record[name], str):
                raise ValueError("date-only announcement fields belong to changes")
            date.fromisoformat(record[name])
    metrics = record.get("metrics", {})
    if not isinstance(metrics, dict) or set(metrics) - METRICS:
        raise ValueError("unsupported metrics; city counts cannot be summed as an outage total")
    if metrics and (kind != "observation" or record["evidence"] != "measurement"):
        raise ValueError("measurement metrics belong to observations")
    for value in metrics.values():
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError("city count must be non-negative integer or unknown/null")


def validate(bundle: dict) -> list[dict]:
    if not isinstance(bundle, dict) or set(bundle) != {"schema_version", "fixture_kind", "checked_on", "records"}:
        raise ValueError("invalid journal envelope")
    if bundle["schema_version"] != 1 or bundle["fixture_kind"] != "editor_reviewed_source_facts":
        raise ValueError("unsupported schema or fixture kind; this is not a raw capture")
    date.fromisoformat(bundle["checked_on"])
    records = bundle["records"]
    if not isinstance(records, list) or not records:
        raise ValueError("empty observations do not prove provider health")
    seen = set()
    for record in records:
        validate_record(record)
        identity = key(record)
        if identity in seen:
            raise ValueError(f"duplicate event across briefs: {identity}")
        seen.add(identity)
    return records


def confirmed_impact_records(bundle: dict) -> list[dict]:
    # Counts editorial records with provider-reported impact, never users or minutes.
    return [record for record in validate(bundle)
            if record["kind"] == "incident" and record["impact"] == "confirmed"
            and record["status"] != "CANCELLED_NO_CUSTOMER_IMPACT"]


def compare_snapshots(previous: dict, current: dict) -> dict[str, list[tuple[str, str]]]:
    """Classify editorial deltas without treating omitted events as resolved.

    A repeated provider ID is one event, even if its status or revised aggregate
    changed. These are selections of reviewed facts, not complete status feeds.
    """
    before = {key(record): record for record in validate(previous)}
    after = {key(record): record for record in validate(current)}
    if date.fromisoformat(current["checked_on"]) <= date.fromisoformat(previous["checked_on"]):
        raise ValueError("comparison requires a later checked_on date")
    shared = before.keys() & after.keys()
    # A new retrieval alone is not a changed source fact. Source update times,
    # statuses, metrics and document evidence remain part of the comparison.
    def facts(record):
        return {name: value for name, value in record.items() if name != "checked_at"}
    return {
        "new": sorted(after.keys() - before.keys()),
        "updated": sorted(identity for identity in shared if facts(before[identity]) != facts(after[identity])),
        "unchanged": sorted(identity for identity in shared if facts(before[identity]) == facts(after[identity])),
        "not_reobserved": sorted(before.keys() - after.keys()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("--previous", type=Path, help="compare with an earlier editorial snapshot")
    args = parser.parse_args()
    try:
        bundle = json.loads(args.fixture.read_text(encoding="utf-8"))
        records = validate(bundle)
        print(f"Validated {len(records)} editorial records; "
              f"{len(confirmed_impact_records(bundle))} provider-reported impact records. "
              "No downtime or uptime computed; no network requests made.")
        if args.previous:
            previous = json.loads(args.previous.read_text(encoding="utf-8"))
            changes = compare_snapshots(previous, bundle)
            print("Snapshot comparison: " + ", ".join(
                f"{name}={len(identities)}" for name, identities in changes.items()) + ".")
            print("Omitted events have unknown current state; no completion inferred.")
    except (ValueError, TypeError, OSError) as exc:
        parser.exit(1, f"Invalid journal fixture: {exc}\n")


if __name__ == "__main__":
    main()
