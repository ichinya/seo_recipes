"""Offline exercise, not a production DNS or control-panel client."""

import json
from datetime import datetime, timezone
from pathlib import Path

from isolation import experiment


FIXTURE = Path(__file__).with_name("snapshots.json")
OLD_TTL = 600
SUSPENDED = {
    "panel": "deny", "session": "closed", "api": "deny", "mcp": "deny",
    "ftp": "deny", "ftp_session": "closed", "inbound": "accept",
    "mail_read": "deny", "mail_send": "deny", "forward": "deny",
    "queue": "held", "dns_job": "deny",
}
RESTORED = {"panel": "allow", "domain_mail": "deny", "admin_hold": "held"}
SITE = {
    "dnssec": "valid", "tls_name": "shop.example", "tls_chain": "trusted",
    "robots.txt": "User-agent: *\nAllow: /", "sitemap": ["/", "/catalog/"],
}
RECORDS = {
    "before": {"A": ["192.0.2.10"], "AAAA": ["2001:db8::10"],
               "NS": ["ns1.old.example", "ns2.old.example"], "DS": "old-key-id"},
    "after": {"A": ["192.0.2.20"], "AAAA": ["2001:db8::20"],
              "NS": ["ns1.new.example", "ns2.new.example"], "DS": "new-key-id",
              "site_owner": "A", "backup_owner": "A"},
}
URL_FIELDS = ("status", "redirects", "canonical", "robots", "x_robots_tag", "marker")
URLS = {
    "/": [200, [], "https://shop.example/", "index,follow", None, "storefront-v3"],
    "/old/": [301, ["/catalog/"], "https://shop.example/catalog/", "index,follow", None, "catalog-v2"],
    "/catalog/": [200, [], "https://shop.example/catalog/", "index,follow", None, "catalog-v2"],
    "/static/site.css": [200, [], None, None, None, "asset-rev-18"],
}
ISOLATION = ("owner_conflict", "b_intact", "normal", "rollback", "retry", "concurrent")
MISSING = object()


def instant(value):
    try:
        dt = datetime.fromisoformat(value)
        return dt if dt.tzinfo else None
    except (ValueError, TypeError):
        return None


def evaluate(snapshots, isolation):
    rows = []

    def mapping(value):
        return value if isinstance(value, dict) else {}

    snapshots = {name: mapping(sample) for name, sample in snapshots.items()}

    def check(sample, channel, expected, actual, *, minimum=False):
        source, at = sample.get("source"), sample.get("at")
        known = (instant(at) is not None and isinstance(source, str) and source.strip()
                 and actual is not MISSING and actual != "UNKNOWN"
                 and (actual is not None or expected is None))
        if not known:
            status = "UNKNOWN"
        elif minimum:
            status = "PASS" if type(actual) is int and actual >= expected else "UNKNOWN"
        else:
            status = "PASS" if type(actual) is type(expected) and actual == expected else "BLOCK"
        rows.append({"channel": channel, "at": at, "source": source, "status": status,
                     "expected": {"minimum": expected} if minimum else expected,
                     "observed": "UNKNOWN" if actual is MISSING else actual})

    lab = {"at": datetime.now(timezone.utc).isoformat(), "source": "local SQLite experiment"}
    for key in ISOLATION:
        check(lab, "isolation." + key, True, isolation.get(key, MISSING))

    for phase in ("suspended_new", "suspended_legacy", "restarted", "restored"):
        sample = snapshots.get(phase, {})
        for key, expected in (RESTORED if phase == "restored" else SUSPENDED).items():
            check(sample, phase + "." + key, expected, mapping(sample.get("observed")).get(key, MISSING))

    for phase, records in RECORDS.items():
        sample = snapshots.get(phase, {})
        seen = mapping(sample.get("observed"))
        for key, expected in (SITE | records).items():
            check(sample, phase + "." + key, expected, seen.get(key, MISSING))
        for path, values in URLS.items():
            response = mapping(seen.get("urls")).get(path)
            for idx, (field, expected) in enumerate(zip(URL_FIELDS, values, strict=True)):
                actual = response[idx] if isinstance(response, list) and idx < len(response) else MISSING
                check(sample, f"{phase}:{path}:{field}", expected, actual)

    after = snapshots.get("after", {})
    seen = mapping(after.get("observed"))
    ready = instant(snapshots.get("restored", {}).get("at"))
    start = instant(seen.get("switched_at"))
    end = instant(after.get("at"))
    window = seen.get("observed_seconds", MISSING)
    # Do not count pre-switch time or infer observation from elapsed time alone.
    if not (ready and start and end and ready <= start < end
            and type(window) is int and 0 <= window <= (end - start).total_seconds()):
        window = MISSING
    check(after, "window.seconds", OLD_TTL, window, minimum=True)
    check(after, "window.requests", 1, seen.get("requests", MISSING), minimum=True)
    check(after, "window.5xx", 0, seen.get("http_5xx", MISSING))
    for earlier, later in (("before", "suspended_new"), ("before", "suspended_legacy"),
                           ("suspended_new", "restarted"), ("suspended_legacy", "restarted"),
                           ("restarted", "restored"), ("restored", "after")):
        first = instant(snapshots.get(earlier, {}).get("at"))
        last = instant(snapshots.get(later, {}).get("at"))
        check(snapshots.get(later, {}), f"{earlier} < {later}", True,
              first < last if first and last else MISSING)

    states = {row["status"] for row in rows}
    decision = "BLOCK" if "BLOCK" in states else "UNKNOWN" if "UNKNOWN" in states else "PASS"
    return {"scope": "synthetic-only", "decision": decision, "checks": rows}


if __name__ == "__main__":
    report = evaluate(json.loads(FIXTURE.read_text(encoding="utf-8")), experiment())
    print(json.dumps(report, indent=2))
    raise SystemExit({"PASS": 0, "BLOCK": 1, "UNKNOWN": 2}[report["decision"]])
