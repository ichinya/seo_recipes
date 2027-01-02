"""Read-only inventory of php-http/message; no Composer, PHP or network execution."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import re

PACKAGE = "php-http/message"
BASELINE = (1, 17, 0)
NAME = re.compile(r"[a-z0-9][a-z0-9_.-]*/[a-z0-9][a-z0-9_.-]*")


def release(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"v?(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}", value
    ):
        return None
    return tuple(map(int, value.removeprefix("v").split(".")))


def version_status(value):
    parsed = release(value)
    if parsed is None:
        return "UNKNOWN_VERSION"
    if parsed < BASELINE:
        # CNA says <1.17.0; conflicting GHSA metadata is not proof of a 1.16.3 tag.
        return "BELOW_CONFIRMED_BASELINE"
    if parsed[0] != 1:
        return "OUTSIDE_MATRIX"
    return "BASELINE_IN_LOCK"


def text(value):
    return isinstance(value, str) and bool(value.strip())


def reference(package):
    values = []
    for kind in ("source", "dist"):
        source = package.get(kind)
        if isinstance(source, dict) and text(source.get("reference")):
            values.append(source["reference"])
    return values[0] if values and len(set(values)) == 1 else None


def inspect_lock(lock):
    """Both package lists must be present before NOT_LISTED_IN_LOCK is meaningful."""
    if not isinstance(lock, dict):
        raise ValueError("Lock must be an object")
    rows = []
    for section in ("packages", "packages-dev"):
        packages = lock.get(section)
        if not isinstance(packages, list):
            raise ValueError("Both Composer package lists are required")
        for package in packages:
            if not isinstance(package, dict) or not isinstance(package.get("name"), str):
                raise ValueError("Invalid package entry")
            if not NAME.fullmatch(package["name"]):
                raise ValueError("Invalid package name")
            for key in ("require", "replace", "provide"):
                if key in package and not isinstance(package[key], dict):
                    raise ValueError("Invalid dependency map")
            rows.append((section, package))
    names = [p["name"] for _, p in rows]
    if len(names) != len(set(names)):
        raise ValueError("Duplicate package entry")
    aliases = lock.get("aliases", [])
    if not isinstance(aliases, list) or not all(isinstance(a, dict) for a in aliases):
        raise ValueError("Invalid aliases")
    result = {
        "package": PACKAGE,
        "required_by": sorted(p["name"] for _, p in rows if PACKAGE in p.get("require", {})),
        "providers": sorted(p["name"] for _, p in rows if any(
            PACKAGE in p.get(key, {}) for key in ("replace", "provide")
        )),
    }
    matches = [(section, p) for section, p in rows if p["name"] == PACKAGE]
    if result["providers"]:
        return {**result, "status": "ALTERNATIVE_IMPLEMENTATION"}
    if not matches:
        status = "UNRESOLVED_REQUIREMENT" if result["required_by"] else "NOT_LISTED_IN_LOCK"
        return {**result, "status": status}
    section, package = matches[0]
    status = version_status(package.get("version"))
    if any(a.get("package") == PACKAGE for a in aliases):
        status = "UNKNOWN_VERSION"
    return {
        **result,
        "status": status,
        "section": section,
        "version": package.get("version"),
        "reference": reference(package),
    }


def assess(lock, observed=None):
    result = inspect_lock(lock)
    if result["status"] != "BASELINE_IN_LOCK" or observed is None:
        return result
    keys = ("package", "version", "reference", "workload_id", "artifact_id", "observed_at")
    if not isinstance(observed, dict) or any(not text(observed.get(key)) for key in keys):
        return {**result, "status": "OBSERVATION_INCOMPLETE"}
    try:
        stamp = datetime.fromisoformat(observed["observed_at"].replace("Z", "+00:00"))
    except ValueError:
        return {**result, "status": "OBSERVATION_INCOMPLETE"}
    if stamp.tzinfo is None or result["reference"] is None or release(observed["version"]) is None:
        return {**result, "status": "OBSERVATION_INCOMPLETE"}
    if (observed["package"] != PACKAGE
            or release(observed["version"]) != release(result["version"])
            or observed["reference"] != result["reference"]):
        return {**result, "status": "ARTIFACT_MISMATCH"}
    return {**result, "status": "BASELINE_AND_ARTIFACT_MATCH", "workload_id": observed["workload_id"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lock", type=Path)
    parser.add_argument("--observed", type=Path)
    args = parser.parse_args(argv)
    try:
        lock = json.loads(args.lock.read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(json.dumps({"package": PACKAGE, "status": "LOCKFILE_MISSING"}))
        return 1
    except (OSError, ValueError):
        print(json.dumps({"package": PACKAGE, "status": "INVALID_LOCKFILE"}))
        return 2
    try:
        observed = json.loads(args.observed.read_text(encoding="utf-8")) if args.observed else None
        result = assess(lock, observed)
    except (OSError, ValueError):
        print(json.dumps({"package": PACKAGE, "status": "INVALID_INPUT"}))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] == "BASELINE_AND_ARTIFACT_MATCH" else 1


if __name__ == "__main__":
    raise SystemExit(main())
