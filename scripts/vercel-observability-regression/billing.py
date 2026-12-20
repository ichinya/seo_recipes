"""Offline Plus-event estimate. Inputs are a local model, not Vercel API payloads."""
from datetime import datetime
from decimal import Decimal, InvalidOperation, localcontext
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

COUNT_KEYS = {"cdn_requests", "isr_writes", "image_cache_writes", "other_plus_events"}
TIMESTAMP_PATTERN = re.compile(
    r"(?P<base>[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2})"
    r"(?:\.(?P<fraction>[0-9]{1,6}))?(?P<offset>[Zz]|[+-][0-9]{2}:[0-9]{2})"
)


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("timestamp must be an RFC3339 string with an offset")
    match = TIMESTAMP_PATTERN.fullmatch(value)
    if match is None:
        raise ValueError("timestamp needs seconds, an explicit offset and at most six fractional digits")
    normalized = match["base"]
    if match["fraction"]:
        normalized += "." + match["fraction"].ljust(6, "0")
    offset = match["offset"]
    normalized += "+00:00" if offset.upper() == "Z" else offset
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError("invalid timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp needs an explicit offset")
    return parsed


def money(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{1,12}(?:\.\d{1,12})?", value):
        raise ValueError("money/rate must be a nonnegative decimal string")
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError("invalid decimal") from exc
    return result


def unknown(status, reason):
    return {"status": status, "reason": reason, "billable_events": None,
            "gross_usd": None, "net_usd": None, "infrastructure": "NOT_ESTIMATED"}


def estimate(window, context, rate=None, credit=None):
    """Estimate one project/configuration interval; keep unknown totals as None."""
    if not isinstance(window, dict) or not isinstance(context, dict):
        return unknown("INVALID_INPUT", "window and context must be objects")
    if window.get("unit") != "events":
        return unknown("UNKNOWN_UNIT", "ISR write units and bytes are not Plus events")
    if window.get("taxonomy") != "separate-post-change-events":
        return unknown("UNKNOWN_TAXONOMY", "mixed legacy CDN counts cannot be added to ISR events")
    if window.get("complete") is not True:
        return unknown("PARTIAL_USAGE", "missing counts cannot be replaced with zero")
    counts = window.get("counts")
    if not isinstance(counts, dict) or set(counts) != COUNT_KEYS:
        return unknown("UNKNOWN_COUNTS", "all four normalized categories are required")
    if any(type(n) is not int or n < 0 or n > 2**63 - 1 for n in counts.values()):
        return unknown("INVALID_COUNTS", "counts must be nonnegative supported integers")
    try:
        start, end = timestamp(window.get("start")), timestamp(window.get("end"))
    except ValueError as exc:
        return unknown("INVALID_PERIOD", str(exc))
    if start >= end:
        return unknown("INVALID_PERIOD", "the interval is [start, end), with start < end")
    if context.get("configuration_stable") is not True:
        return unknown("NEEDS_SPLIT", "split intervals at plan/Plus/project configuration changes")
    plan = context.get("plan")
    if plan not in {"pro", "enterprise", "hobby"}:
        return unknown("UNKNOWN_PLAN", "plan has not been qualified")
    if type(context.get("plus_enabled")) is not bool or type(context.get("project_included")) is not bool:
        return unknown("UNKNOWN_CONFIG", "Plus and project inclusion must be known")
    if plan == "hobby" and context["plus_enabled"]:
        return unknown("INVALID_PLAN", "the verified Plus availability is Pro/Enterprise")
    if not context["plus_enabled"] or not context["project_included"]:
        return {"status": "NO_PLUS_CHARGE", "billable_events": 0,
                "gross_usd": "0", "net_usd": "0", "infrastructure": "NOT_ESTIMATED"}
    cdn_mode = context.get("cdn_mode")
    if cdn_mode not in {"flat_rate", "usage_based"}:
        return unknown("UNKNOWN_CDN_MODE", "Flat Rate applicability must be verified for this scope")
    if cdn_mode == "flat_rate" and plan != "pro":
        return unknown("INVALID_PLAN", "do not apply the Pro Flat Rate transition to another plan")
    cdn_billable = 0 if cdn_mode == "flat_rate" else counts["cdn_requests"]
    isr_billable = counts["isr_writes"]
    if cdn_mode == "flat_rate" and isr_billable:
        boundary = context.get("isr_boundary")
        if not isinstance(boundary, dict) or boundary.get("confirmed") is not True or not boundary.get("evidence"):
            return unknown("UNKNOWN_BOUNDARY", "the announcement does not specify the cutover hour/timezone")
        try:
            cutover = timestamp(boundary.get("at"))
            zone = ZoneInfo(boundary.get("timezone"))
            if cutover.astimezone(zone).date().isoformat() != "2027-01-20":
                raise ValueError("confirmed local cutover must fall on the announced date")
        except (ValueError, TypeError, ZoneInfoNotFoundError):
            return unknown("UNKNOWN_BOUNDARY", "a valid confirmed boundary and IANA timezone are required")
        if end <= cutover:
            isr_billable = 0
        elif start < cutover:
            return unknown("NEEDS_SPLIT", "counts spanning the boundary cannot be prorated by time")
    billable = cdn_billable + isr_billable + counts["other_plus_events"]
    # Image cache writes are deliberately absent from the Plus subtotal.
    if billable:
        if not isinstance(rate, dict) or rate.get("confirmed") is not True or not rate.get("evidence"):
            return unknown("UNKNOWN_RATE", "a verified rate snapshot is required")
        if rate.get("currency") != "USD" or rate.get("unit") != "per_million_events":
            return unknown("UNKNOWN_RATE", "rate currency/unit has not been qualified")
        try:
            rate_value = money(rate.get("value"))
        except ValueError as exc:
            return unknown("UNKNOWN_RATE", str(exc))
        with localcontext() as decimal_context:
            decimal_context.prec = 50
            gross = Decimal(billable) * rate_value / Decimal(1_000_000)
    else:
        gross = Decimal(0)
    result = {"status": "GROSS_ESTIMATE", "billable_events": billable,
              "billable_counts": {"cdn_requests": cdn_billable, "isr_writes": isr_billable,
                                  "other_plus_events": counts["other_plus_events"]},
              "excluded_image_events": counts["image_cache_writes"],
              "gross_usd": format(gross, "f"), "net_usd": None,
              "infrastructure": "NOT_ESTIMATED"}
    if credit is None:
        return result
    if plan != "pro" or not isinstance(credit, dict) or credit.get("allocated") is not True or not credit.get("evidence"):
        return {**result, "status": "UNKNOWN_CREDIT"}
    try:
        if credit.get("currency") != "USD":
            raise ValueError("unqualified credit currency")
        allocation = money(credit.get("value"))
    except ValueError:
        return {**result, "status": "UNKNOWN_CREDIT"}
    with localcontext() as decimal_context:
        decimal_context.prec = 50
        result["credit_applied_usd"] = format(min(gross, allocation), "f")
        result["net_usd"] = format(max(Decimal(0), gross - allocation), "f")
    result["status"] = "NET_ESTIMATE"
    return result
