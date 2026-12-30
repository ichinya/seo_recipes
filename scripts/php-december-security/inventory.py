"""Offline inventory interpretation; no server or security scan is performed."""
import re

MINIMUM = {(8, 2): 37, (8, 3): 38, (8, 4): 29, (8, 5): 14, (8, 6): 1}
CVE = "CVE-2026-150728"


def patch_level(version):
    if not isinstance(version, str):
        return "UNKNOWN"
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", version)
    if not match:
        return "UNKNOWN"
    major, minor, patch = map(int, match.groups())
    branch = (major, minor)
    if branch not in MINIMUM:
        return "OUTSIDE_BASELINE"
    return "PATCH_LEVEL_MET" if patch >= MINIMUM[branch] else "UPDATE_REQUIRED"


def assess_process(process):
    if process.get("running_observed") is not True:
        return "UNKNOWN"
    if not process.get("sapi") or not process.get("observed_at"):
        return "UNKNOWN"
    loaded = process.get("loaded_version")
    if not isinstance(loaded, str) or not loaded.strip():
        return "UNKNOWN"
    status = patch_level(loaded)
    if status == "PATCH_LEVEL_MET":
        return status
    vendor = process.get("vendor_evidence", {})
    revision = process.get("loaded_package_revision")
    # Caller must verify the vendor advisory. A plain bool or unrelated revision is insufficient.
    if (
        isinstance(vendor, dict)
        and vendor.get("verified") is True
        and vendor.get("cve") == CVE
        and isinstance(vendor.get("advisory_url"), str)
        and re.fullmatch(r"https://[^/\s?#]+(?:[/?#]\S*)?", vendor["advisory_url"])
        and isinstance(revision, str) and revision.strip()
        and vendor.get("fixed_package_revision") == revision
        and vendor.get("loaded_version") == loaded
    ):
        return "VENDOR_FIX_CONFIRMED"
    return status


def assess_inventory(required_ids, processes):
    """Result keyed by the expected workload ID; extra observations cannot replace it."""
    if not required_ids or len(required_ids) != len(set(required_ids)):
        raise ValueError("a nonempty list of unique required workload IDs is required")
    result = {}
    for workload_id in required_ids:
        matches = [p for p in processes if p.get("id") == workload_id]
        result[workload_id] = assess_process(matches[0]) if len(matches) == 1 else "UNKNOWN"
    return result
