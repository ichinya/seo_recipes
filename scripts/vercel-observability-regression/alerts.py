"""Interpret local alert evidence. Does not verify signatures, contact Vercel or send alerts."""
from copy import deepcopy
from datetime import timedelta
import json

from billing import timestamp


def capture_identity(record):
    if not isinstance(record, dict):
        return None
    identity = tuple(record.get(key) for key in
                     ("team_id", "project_id", "destination_id", "delivery_id", "attempt_id"))
    return identity if all(isinstance(value, str) and value for value in identity) else None


def group_conflicts(record):
    """Compare known identities without filling an absent optional payload field."""
    facts = record.get("event_facts")
    if not isinstance(facts, dict):
        return False
    observed, payload_group = record.get("group_id"), facts.get("groupId")
    return observed is not None and payload_group is not None and observed != payload_group


def timeline_durations(timeline):
    """Unknown/missing endpoints stay None; offset-aware observations are comparable."""
    values = {}
    for key in ("started_at", "detected_at", "published_at", "resolved_at"):
        raw = timeline.get(key)
        values[key] = None if raw is None else timestamp(raw)
    ordered = [values[key] for key in ("started_at", "detected_at", "published_at") if values[key] is not None]
    if any(b < a for a, b in zip(ordered, ordered[1:])):
        raise ValueError("timeline ordering is contradictory")
    pairs = (("detection_seconds", "started_at", "detected_at"),
             ("publication_seconds", "detected_at", "published_at"),
             ("resolution_seconds", "started_at", "resolved_at"))
    result = {}
    for name, first, last in pairs:
        a, b = values[first], values[last]
        if a is None or b is None:
            result[name] = None
        elif b < a:
            raise ValueError("timeline ordering is contradictory")
        else:
            result[name] = (b - a).total_seconds()
    return result


def audit_coverage(requested_start, requested_end, exported_at, complete, access):
    if access is not True:
        return "UNAVAILABLE"
    try:
        start, end, exported = map(timestamp, (requested_start, requested_end, exported_at))
    except ValueError:
        return "UNKNOWN"
    if start >= end or end > exported:
        return "UNKNOWN"
    if complete is not True or start < exported - timedelta(days=90):
        return "PARTIAL"
    return "COVERED_INTERVAL"


def delivery_state(record, expected_scope):
    """Scope includes destination; raw 2xx is never a durable/consumer receipt."""
    if not isinstance(record, dict) or not isinstance(expected_scope, dict):
        return "UNKNOWN"
    keys = ["team_id", "project_id", "destination_id"]
    if expected_scope.get("group_id"):
        keys.append("group_id")
    for key in keys:
        if not expected_scope.get(key) or not record.get(key):
            return "UNKNOWN_SCOPE"
        if record[key] != expected_scope[key]:
            return "REJECTED"
    if record.get("event_type") != "alerts.triggered":
        return "REJECTED"
    if record.get("signature_verified") is not True:
        return "UNVERIFIED"
    if group_conflicts(record):
        return "INCONSISTENT"
    if capture_identity(record) is None:
        return "UNKNOWN_ID"
    try:
        attempted = timestamp(record.get("attempted_at"))
    except ValueError:
        return "UNKNOWN_TIME"
    status = record.get("http_status")
    ack = type(status) is int and 200 <= status < 300
    # Sender-observed response timing matters; a late 200 may still result in a retry.
    elapsed = record.get("response_seconds")
    timely_ack = ack and type(elapsed) in (int, float) and 0 <= elapsed < 30
    stored = record.get("durably_stored") is True
    processed = record.get("consumer_processed") is True
    if processed and not stored:
        return "INCONSISTENT"
    if stored:
        try:
            stored_at = timestamp(record.get("stored_at"))
            if stored_at < attempted:
                return "INCONSISTENT"
            if processed and timestamp(record.get("processed_at")) < stored_at:
                return "INCONSISTENT"
        except ValueError:
            return "UNKNOWN_TIME"
        if processed:
            return "PROCESSED"
        return "STORED" if timely_ack else "STORED_ACK_MISSING"
    return "HTTP_ACK_ONLY" if timely_ack else "NO_CONFIRMED_RECEIPT"


def evidence_key(value):
    """Compare JSON values without treating true as 1 or false as 0."""
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def deduplicate_attempts(records):
    """Dedup repeated local capture IDs, not all publications of an alert group."""
    seen = {}
    deliveries = {}
    for record in records:
        identity = capture_identity(record)
        if identity is None:
            raise ValueError("missing identity; cannot safely deduplicate")
        event_facts = record.get("event_facts")
        if not isinstance(event_facts, dict) or not event_facts:
            raise ValueError("normalized event facts are required to compare repeats")
        if group_conflicts(record):
            raise ValueError("payload group contradicts the normalized group identity")
        delivery_key = identity[:-1]
        facts = evidence_key([record.get("group_id"), record.get("event_type"), event_facts])
        if delivery_key in deliveries and deliveries[delivery_key] != facts:
            raise ValueError("conflicting event facts for the same delivery ID")
        deliveries[delivery_key] = facts
        if identity in seen and evidence_key(seen[identity]) != evidence_key(record):
            raise ValueError("conflicting observations for the same capture")
        seen[identity] = record
    return list(seen.values())


def report_attempts(records):
    """Use strict deduplication per delivery; keep unresolved evidence visible."""
    groups, results = {}, []
    for index, record in enumerate(records):
        identity = capture_identity(record)
        if identity is None:
            results.append((index, record, None, None))
        else:
            groups.setdefault(identity[:-1], []).append((index, record))
    for group in groups.values():
        try:
            unique = deduplicate_attempts([record for _, record in group])
            for record in unique:
                index = next(index for index, original in group if original is record)
                results.append((index, record, None, None))
        except ValueError as exc:
            # Missing facts cannot be upgraded to a successful receipt; distinct
            # conflicting versions must survive for review instead of choosing one.
            state = "UNKNOWN_EVENT_FACTS" if any(
                not isinstance(record.get("event_facts"), dict) or not record["event_facts"]
                for _, record in group
            ) else "INCONSISTENT"
            if any(group_conflicts(record) for _, record in group):
                state = "INCONSISTENT"
            retained = set()
            for index, record in group:
                key = evidence_key(record)
                if key in retained:
                    continue
                retained.add(key)
                results.append((index, record, state, str(exc)))
    return sorted(results, key=lambda result: result[0])


def destination_report(destination_id, current_ids, audit_ids, receipts, scope):
    """Configuration, publication targeting and delivery evidence remain independent."""
    selected = []
    for record in receipts:
        observed_destination = record.get("destination_id") if isinstance(record, dict) else None
        if (isinstance(observed_destination, str) and observed_destination
                and observed_destination != destination_id):
            continue
        selected.append(record)
    receipt_views = []
    for _, record, override, error in report_attempts(selected):
        fields = record if isinstance(record, dict) else {}
        view = {key: fields.get(key) for key in (
            "team_id", "project_id", "destination_id", "group_id",
            "delivery_id", "attempt_id", "attempted_at",
        )}
        view["event_facts"] = deepcopy(fields.get("event_facts"))
        view["state"] = override or delivery_state(record, {**scope, "destination_id": destination_id})
        if error or not isinstance(record, dict):
            view["raw_record"] = deepcopy(record)
        if error:
            view["evidence_error"] = error
        receipt_views.append(view)
    return {
        "currently_configured": None if current_ids is None else destination_id in current_ids,
        "targeted_at_publication": None if audit_ids is None else destination_id in audit_ids,
        "receipts": receipt_views,
        "delivery_states": [view["state"] for view in receipt_views] or ["DELIVERY_UNKNOWN"],
    }
