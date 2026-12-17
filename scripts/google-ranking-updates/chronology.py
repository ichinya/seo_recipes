"""Offline chronology contract for reviewed Google Search status snapshots.

This labels source-calendar days, including partial boundary days. It does not
fetch current status, establish GSC data completeness, or attribute site impact.
"""

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo


DEFAULT_FIXTURE = Path(__file__).parent / "fixtures" / "2026-12-17.json"
TIMESTAMP_FIELDS = ("dashboard_began_at", "announced_at", "started_at", "confirmed_at",
                    "completed_at", "completion_reported_at")


def iso_day(value):
    if not isinstance(value, str) or len(value) != 10:
        raise ValueError("expected a date-only YYYY-MM-DD value")
    result = date.fromisoformat(value)
    if result.isoformat() != value:
        raise ValueError("expected a date-only YYYY-MM-DD value")
    return result


def instant(value):
    if not isinstance(value, str):
        raise ValueError("expected a timestamp with timezone")
    result = datetime.fromisoformat(value)
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("timestamp timezone is required")
    return result


def state(event):
    """An estimate or the dashboard's began-at field cannot start/end rollout."""
    if event["completed_at"] is not None:
        return "COMPLETED"
    if event["effective_start"] is not None:
        return "ROLLING_OUT"
    return "ANNOUNCED"


def validate_snapshot(snapshot):
    if snapshot["schema_version"] != 1:
        raise ValueError("unsupported snapshot schema")
    checked = instant(snapshot["checked_at"])
    source_zone = ZoneInfo(snapshot["source_timezone"])
    check_zone = ZoneInfo(snapshot["checked_date_timezone"])
    if checked.astimezone(check_zone).date() != iso_day(snapshot["checked_on"]):
        raise ValueError("editorial date disagrees with checked_at in its timezone")
    source_cutoff = checked.astimezone(source_zone).date()
    seen = set()
    for event in snapshot["events"]:
        if event["id"] in seen:
            raise ValueError("duplicate incident ID")
        seen.add(event["id"])
        if event["source_url"] != "https://status.search.google.com/incidents/" + event["id"]:
            raise ValueError("source URL must identify the same incident")
        if event["kind"] not in ("core", "spam"):
            raise ValueError("unsupported fixture kind")
        for field in TIMESTAMP_FIELDS:
            if event[field] is not None and instant(event[field]) > checked:
                raise ValueError("snapshot contains a future source message")
        if event["scheduled_month"] is not None:
            month = event["scheduled_month"]
            if not isinstance(month, str) or len(month) != 7:
                raise ValueError("expected YYYY-MM planned month")
            iso_day(month + "-01")
        estimate = event["estimated_max_days"]
        if estimate is not None and (type(estimate) is not int or estimate <= 0):
            raise ValueError("invalid duration estimate")
        start = event["effective_start"]
        if start is None:
            if event["announced_at"] is None or any(event[field] is not None for field in
                    ("start_precision", "started_at", "confirmed_at", "completed_at", "completion_reported_at")):
                raise ValueError("announcement has no confirmed rollout dates")
        else:
            start = iso_day(start)
            if start > source_cutoff or event["confirmed_at"] is None:
                raise ValueError("actual start requires an observed confirmation")
            if instant(event["confirmed_at"]).astimezone(source_zone).date() < start:
                raise ValueError("confirmation cannot precede actual start")
            precision = event["start_precision"]
            if precision == "day":
                if event["started_at"] is not None:
                    raise ValueError("date-only start must not invent a timestamp")
            elif precision == "minute":
                if instant(event["started_at"]).astimezone(source_zone).date() != start:
                    raise ValueError("start date and timestamp disagree")
            else:
                raise ValueError("actual start needs an explicit precision")
            if event["completed_at"] is not None:
                if event["completion_reported_at"] is None:
                    raise ValueError("completion requires a source message")
                completed = instant(event["completed_at"])
                if completed.astimezone(source_zone).date() < start:
                    raise ValueError("completion precedes start")
                if event["started_at"] and completed < instant(event["started_at"]):
                    raise ValueError("completion precedes precise start")
                if instant(event["completion_reported_at"]).astimezone(source_zone).date() < start:
                    raise ValueError("completion message precedes start")
                # Preserve source discrepancies such as a post two minutes before
                # the card's end. Never overwrite one timestamp with the other.
            elif event["completion_reported_at"] is not None:
                raise ValueError("completion message requires a separate actual end")
        if event["state"] != state(event):
            raise ValueError("state disagrees with confirmed chronology")
    return snapshot


def load_snapshot(path=DEFAULT_FIXTURE):
    return validate_snapshot(json.loads(Path(path).read_text(encoding="utf-8")))


def day_events(snapshot, day):
    """Observed event IDs touching this calendar day; no future extrapolation.

    checked_at supplies the source-zone cut-off, not a complete report day.
    """
    validate_snapshot(snapshot)
    target = iso_day(day)
    zone = ZoneInfo(snapshot["source_timezone"])
    if target > instant(snapshot["checked_at"]).astimezone(zone).date():
        raise ValueError("day is outside the verified snapshot")
    result = []
    for event in snapshot["events"]:
        start = event["effective_start"]
        if start is None or target < iso_day(start):
            continue
        end = event["completed_at"]
        if end is None or target <= instant(end).astimezone(zone).date():
            result.append(event["id"])
    return result


def overlap_days(snapshot, first_id, second_id, begin, end):
    start, finish = iso_day(begin), iso_day(end)
    if start > finish:
        raise ValueError("reversed range")
    ids = {event["id"] for event in snapshot["events"]}
    if first_id == second_id or not {first_id, second_id} <= ids:
        raise ValueError("two distinct known incidents are required")
    days = []
    while start <= finish:
        active = day_events(snapshot, start.isoformat())
        if first_id in active and second_id in active:
            days.append(start.isoformat())
        start += timedelta(days=1)
    return days


def core_analysis_ready(event, evaluated_at):
    """A minimum wait gate only; completeness and other updates remain unchecked."""
    if event["kind"] != "core":
        raise ValueError("the full-week rule here is specific to core analysis")
    if event["completed_at"] is None or event["completion_reported_at"] is None:
        return False
    evaluated = instant(evaluated_at)
    return (evaluated >= instant(event["completed_at"]) + timedelta(days=7)
            and evaluated >= instant(event["completion_reported_at"]))
