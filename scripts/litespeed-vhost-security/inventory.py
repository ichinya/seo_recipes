"""Check supplied inventory consistency; never inspect or qualify a live server."""
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

CVE = "CVE-2026-163990"
MINIMUM = {"enterprise": (6, 3, 7), "openlitespeed": (1, 9, 3)}
RECORDED = {"UPSTREAM_BASELINE_RECORDED", "VENDOR_BACKPORT_RECORDED"}


def version_status(product, version):
    """Only canonical upstream versions; package revisions need vendor evidence."""
    if not isinstance(product, str) or product not in MINIMUM or not isinstance(version, str):
        return "UNKNOWN"
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", version):
        return "UNKNOWN"
    parsed = tuple(map(int, version.split(".")))
    if parsed == (0, 0, 0):
        return "UNKNOWN"
    return "UPSTREAM_BASELINE_RECORDED" if parsed >= MINIMUM[product] else "UPDATE_REQUIRED"


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def https_url(value):
    if not nonempty(value) or any(c.isspace() for c in value):
        return False
    try:
        url = urlsplit(value)
        return url.scheme == "https" and bool(url.hostname) and url.username is None and url.password is None
    except ValueError:
        return False


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo is not None else None
    except ValueError:
        return None


def digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def assess_node(node):
    if not isinstance(node, dict):
        return "UNKNOWN"
    installed = node.get("installed")
    running = node.get("running")
    if not isinstance(installed, dict) or not isinstance(running, dict):
        return "UNKNOWN"
    product = node.get("product")
    baseline = version_status(product, installed.get("version"))
    if baseline == "UNKNOWN":
        return baseline
    recorded_at = timestamp(installed.get("recorded_at"))
    observed_at = timestamp(running.get("observed_at"))
    if not (
        nonempty(node.get("id"))
        and nonempty(installed.get("package_revision"))
        and https_url(installed.get("source_url"))
        and installed.get("provenance_verified") is True
        and recorded_at is not None and observed_at is not None
        and observed_at >= recorded_at
        and running.get("processes_observed") is True
        and installed.get("helper_mode") in ("embedded", "separate")
        and all(digest(record.get(key)) for record in (installed, running)
                for key in ("server_sha256", "helper_sha256"))
    ):
        return "UNKNOWN"
    if installed["helper_mode"] == "embedded" and installed["server_sha256"] != installed["helper_sha256"]:
        return "UNKNOWN"
    if any(running.get(key) != installed[key] for key in
           ("package_revision", "helper_mode", "server_sha256", "helper_sha256")):
        return "RUNNING_BINARY_MISMATCH"
    if baseline != "UPDATE_REQUIRED":
        return baseline
    evidence = node.get("vendor_backport")
    # These are caller-verified attestations. No URL or binary is fetched here.
    if isinstance(evidence, dict) and (
        evidence.get("verified") is True
        and evidence.get("cve") == CVE
        and evidence.get("product") == product
        and evidence.get("version") == installed["version"]
        and evidence.get("package_revision") == installed["package_revision"]
        and evidence.get("server_sha256") == installed["server_sha256"]
        and evidence.get("helper_sha256") == installed["helper_sha256"]
        and evidence.get("covers_helper") is True
        and https_url(evidence.get("advisory_url"))
    ):
        return "VENDOR_BACKPORT_RECORDED"
    return "UPDATE_REQUIRED"


def assess_inventory(inventory):
    """Missing and duplicate nodes cannot be replaced by an unrelated observation."""
    if not isinstance(inventory, dict):
        raise ValueError("inventory must be an object")
    required = inventory.get("required_nodes")
    nodes = inventory.get("nodes")
    if not isinstance(required, list) or not required or not all(nonempty(n) for n in required):
        raise ValueError("required_nodes must be a nonempty list of IDs")
    if len(set(required)) != len(required) or not isinstance(nodes, list):
        raise ValueError("required IDs must be unique and nodes must be a list")
    result = {}
    for node_id in required:
        matches = [node for node in nodes if isinstance(node, dict) and node.get("id") == node_id]
        result[node_id] = assess_node(matches[0]) if len(matches) == 1 else "UNKNOWN"
    scope_matches = all(isinstance(node, dict) and node.get("id") in required for node in nodes)
    consistent = inventory.get("complete") is True and scope_matches and all(s in RECORDED for s in result.values())
    return {
        "scope": "offline inventory consistency only",
        "target_validation": "NOTRUN",
        "inventory_consistent": consistent,
        "nodes": result,
    }


def main(argv):
    if len(argv) != 2:
        print("usage: python3 -B inventory.py fixtures-or-inventory.json", file=sys.stderr)
        return 2
    try:
        data = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        report = assess_inventory(data.get("inventory", data))
    except (OSError, ValueError, AttributeError) as error:
        print(f"invalid inventory: {error}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0 if report["inventory_consistent"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
