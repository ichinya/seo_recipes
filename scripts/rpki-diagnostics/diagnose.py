"""Read normalized observations; never changes routing or validates certificates.

This is an offline evidence combiner, not an RPKI relying party or a live probe.
"""
import argparse
import ipaddress
import json
import re
from datetime import datetime
from pathlib import Path

STATES = {"Valid", "Invalid", "NotFound"}
TIMESTAMP_PATTERN = re.compile(
    r"(?P<base>[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2})"
    r"(?:\.(?P<fraction>[0-9]{1,6}))?(?P<offset>[Zz]|[+-][0-9]{2}:[0-9]{2})"
)


def implementation_key(value):
    return value.strip().casefold() if isinstance(value, str) else None


def moment(raw):
    if not isinstance(raw, str):
        raise ValueError("a timestamp with timezone is required")
    match = TIMESTAMP_PATTERN.fullmatch(raw)
    if match is None:
        raise ValueError("timestamp requires seconds, an offset and at most six fractional digits")
    normalized = match["base"]
    if match["fraction"]:
        normalized += "." + match["fraction"].ljust(6, "0")
    offset = match["offset"]
    normalized += "+00:00" if offset.upper() == "Z" else offset
    value = datetime.fromisoformat(normalized)
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("a timestamp with timezone is required")
    return value


def route_key(route):
    if not isinstance(route, dict):
        raise ValueError("route is required")
    prefix = route.get("prefix")
    if not isinstance(prefix, str) or not prefix.strip():
        raise ValueError("prefix must be a nonempty string")
    network = ipaddress.ip_network(prefix, strict=True)
    asn = route.get("origin_asn")
    if type(asn) is not int or not 1 <= asn <= 4294967295:
        raise ValueError("a positive 32-bit origin ASN is required")
    return str(network), asn


def freshness(record, now, max_age):
    try:
        age = (now - moment(record.get("measured_at"))).total_seconds()
    except (ValueError, TypeError):
        return "UNKNOWN"
    return "FUTURE" if age < 0 else "STALE" if age > max_age else "FRESH"


def same_route(record, target):
    try:
        return route_key(record.get("route")) == target
    except (ValueError, TypeError):
        return False


def validator_view(record, target, now, max_age):
    reasons = []
    fresh = freshness(record, now, max_age)
    if fresh != "FRESH":
        reasons.append("measurement_" + fresh.lower())
    if record.get("health") != "OK":
        reasons.append("validator_health_unknown_or_failed")
    if record.get("complete") is not True:
        reasons.append("incomplete_snapshot")
    count = record.get("vrp_count")
    if type(count) is not int or count < 0:
        reasons.append("vrp_count_unknown")
    elif count == 0:
        reasons.append("empty_vrp_snapshot")
    if not same_route(record, target):
        reasons.append("route_mismatch")
    if not isinstance(record.get("reported_state"), str) or record["reported_state"] not in STATES:
        reasons.append("state_unknown")
    if not all(isinstance(record.get(k), str) and record[k].strip() for k in ("implementation", "version")):
        reasons.append("implementation_unknown")
    return {
        "id": record.get("id"), "implementation": implementation_key(record.get("implementation")),
        "measured_at": record.get("measured_at"),
        "reported_state": record.get("reported_state"), "freshness": fresh,
        "reviewed_state": "UNKNOWN" if reasons else record["reported_state"],
        "rtr_state": record.get("rtr_state", "UNKNOWN"), "reasons": reasons,
    }


def analyze(snapshot):
    if not isinstance(snapshot, dict):
        raise ValueError("snapshot must be an object")
    if snapshot.get("schema_version") != 1:
        raise ValueError("unsupported observation schema")
    now = moment(snapshot.get("evaluated_at"))
    max_age = snapshot.get("max_age_seconds")
    if type(max_age) is not int or max_age <= 0:
        raise ValueError("a positive freshness budget in seconds is required")
    target = route_key(snapshot.get("route"))
    expected = snapshot.get("expected_validator_ids")
    if (not isinstance(expected, list) or not expected
            or any(not isinstance(x, str) or not x.strip() for x in expected)
            or len(expected) != len(set(expected))):
        raise ValueError("unique expected validator IDs are required")
    records = snapshot.get("validators", [])
    if not isinstance(records, list) or any(not isinstance(x, dict) for x in records):
        raise ValueError("validators must be observation objects")
    views = []
    for identifier in expected:
        found = [x for x in records if x.get("id") == identifier]
        if len(found) != 1:
            views.append({"id": identifier, "reported_state": None,
                          "reviewed_state": "UNKNOWN", "rtr_state": "UNKNOWN",
                          "reasons": ["missing_or_duplicate_observation"]})
        else:
            views.append(validator_view(found[0], target, now, max_age))
    qualified = [v for v in views if v["reviewed_state"] != "UNKNOWN"]
    states = {v["reviewed_state"] for v in qualified}
    diverse = {v.get("implementation") for v in qualified}
    if len(states) > 1:
        consensus = "DISAGREEMENT"
    elif len(qualified) != len(expected) or len(diverse) < 2:
        consensus = "INSUFFICIENT_EVIDENCE"
    else:
        consensus = next(iter(states))
    # RTR transport is a separate observation; up does not certify fresh VRPs.
    rtr_ready = all(v["rtr_state"] == "ESTABLISHED" for v in views)

    collectors = snapshot.get("collectors", [])
    if not isinstance(collectors, list) or any(not isinstance(x, dict) for x in collectors):
        raise ValueError("collectors must be observation objects")
    identities = [(c.get("collector"), c.get("peer_asn")) for c in collectors]
    target_identities = [identity for c, identity in zip(collectors, identities) if same_route(c, target)]
    usable, excluded = [], 0
    for c, identity in zip(collectors, identities):
        if (not isinstance(identity[0], str) or not identity[0].strip()
                or type(identity[1]) is not int or not 1 <= identity[1] <= 4294967295
                or target_identities.count(identity) != 1 or c.get("session") != "STABLE"
                or c.get("complete") is not True or type(c.get("visible")) is not bool
                or not same_route(c, target) or freshness(c, now, max_age) != "FRESH"):
            excluded += 1
        else:
            usable.append(c)
    visible = sum(c["visible"] for c in usable)
    bgp = {"stable_peer_observations": len(usable), "visible": visible,
           "not_visible": len(usable) - visible, "excluded": excluded,
           "peer_asn_count": len({c["peer_asn"] for c in usable}),
           "global_reachability": "NOT_ESTABLISHED"}

    probes = snapshot.get("probes", [])
    if not isinstance(probes, list) or any(not isinstance(x, dict) for x in probes):
        raise ValueError("probes must be observation objects")
    probe_views = []
    for p in probes:
        fresh = freshness(p, now, max_age)
        ip_version = p.get("ip_version")
        asn = p.get("source_asn")
        valid_scope = (type(asn) is int and 1 <= asn <= 4294967295
                       and type(ip_version) is int and ip_version in (4, 6)
                       and isinstance(p.get("target"), str) and bool(p["target"].strip()))
        stages = [p.get(k) for k in ("dns", "tcp", "tls")]
        status = p.get("http_status")
        if fresh != "FRESH" or not valid_scope:
            result = "UNKNOWN"
        elif "FAIL" in stages:
            result = "OBSERVED_STAGE_FAILURE"
        elif stages != ["PASS"] * 3 or type(status) is not int or not 100 <= status <= 599:
            result = "UNKNOWN"
        elif status == 200 and p.get("content_matches") is True:
            result = "EXPECTED_CONTENT_OBSERVED"
        else:
            result = "HTTP_RESPONSE_REQUIRES_REVIEW"
        probe_views.append({"id": p.get("id"), "source_asn": asn,
                            "ip_version": ip_version, "target": p.get("target"),
                            "measured_at": p.get("measured_at"), "result": result})
    return {"route": {"prefix": target[0], "origin_asn": target[1]},
            "validators": views, "validator_consensus": consensus,
            "all_expected_rtr_established": rtr_ready,
            "bgp_visibility": bgp, "probes": probe_views,
            "causal_attribution": "UNDETERMINED", "automatic_policy_change": False}


def compare(before, after):
    left, right = analyze(before), analyze(after)
    if route_key(before.get("route")) != route_key(after.get("route")):
        raise ValueError("comparison requires the same prefix and origin ASN")
    if moment(after.get("evaluated_at")) <= moment(before.get("evaluated_at")):
        raise ValueError("comparison requires a later observation")
    lv, rv = left["validator_consensus"], right["validator_consensus"]
    def cohort(snapshot, collection, fields):
        # JSON keys retain malformed values without mixed-type sort failures.
        return sorted(json.dumps([
            implementation_key(record.get(k)) if collection == "validators" and k == "implementation"
            else record.get(k) for k in fields
        ], sort_keys=True) for record in snapshot.get(collection, [])
                      if collection != "collectors" or same_route(record, route_key(snapshot["route"])))
    def context(snapshot):
        return (snapshot["max_age_seconds"], sorted(snapshot["expected_validator_ids"]),
                cohort(snapshot, "validators", ("id", "implementation", "version")),
                cohort(snapshot, "collectors", ("collector", "peer_asn")),
                cohort(snapshot, "probes", ("id", "source_asn", "ip_version", "target")))
    context_changed = context(before) != context(after)
    left_times = {v["id"]: v.get("measured_at") for v in left["validators"]}
    try:
        measurements_advanced = all(moment(v.get("measured_at")) > moment(left_times.get(v["id"]))
                                    for v in right["validators"])
    except (ValueError, TypeError):
        measurements_advanced = False
    if context_changed or lv not in STATES or rv not in STATES:
        transition = "UNVERIFIED_TRANSITION"
    elif lv == rv:
        transition = "UNCHANGED"
    elif not measurements_advanced:
        transition = "UNVERIFIED_TRANSITION"
    else:
        transition = lv + "_TO_" + rv
    return {"before": left, "after": right, "transition": transition,
            "context_changed": context_changed,
            "validator_measurements_advanced": measurements_advanced,
            "origin_authorization_change": "NOT_ESTABLISHED", "causal_attribution": "UNDETERMINED"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    try:
        current = json.loads(args.snapshot.read_text(encoding="utf-8"))
        result = compare(json.loads(args.previous.read_text(encoding="utf-8")), current) if args.previous else analyze(current)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (ValueError, TypeError, OSError) as exc:
        parser.exit(1, "Invalid observation: " + str(exc) + "\n")


if __name__ == "__main__":
    main()
