"""Offline inspection of an already staged synthetic directory; never executes its content."""
import hashlib
import os
import re
from pathlib import Path
MAX_FILES = 256
MAX_BYTES = 2_000_000


def entries(root):
    """Propagate directory read errors so a partial inventory cannot qualify."""
    pending = [root]
    while pending:
        with os.scandir(pending.pop()) as directory:
            for entry in directory:
                path = Path(entry.path)
                if entry.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
                    raise ValueError("directory or file link not accepted")
                if entry.is_dir(follow_symlinks=False):
                    pending.append(path)
                yield path


def inventory(root):
    root = Path(root)
    if root.is_symlink() or (hasattr(root, "is_junction") and root.is_junction()) or not root.is_dir():
        raise ValueError("invalid root")
    records = {}
    total = 0
    for count,p in enumerate(entries(root),1):
        if count>MAX_FILES:
            raise ValueError("entry bound exceeded")
        if p.is_dir():
            continue
        if not p.is_file() or p.stat().st_nlink != 1:
            raise ValueError("special file")
        if len(records)>=MAX_FILES or p.stat().st_size>MAX_BYTES-total:
            raise ValueError("inventory bound exceeded")
        with p.open("rb") as f:
            data=f.read(MAX_BYTES-total+1)
        total+=len(data)
        if total>MAX_BYTES:
            raise ValueError("inventory bound exceeded")
        records[p.relative_to(root).as_posix()]=hashlib.sha256(data).hexdigest()
    if "SKILL.md" not in records:
        raise ValueError("missing SKILL.md")
    return records

def assess(root, release):
    """Release metadata must come from an independent review, not the skill itself."""
    try:
        actual=inventory(root)
    except (ValueError,OSError):
        return "QUARANTINE"
    if not isinstance(release,dict):
        return "REVIEW_REQUIRED"
    if not isinstance(release.get("revision"),str) or not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}",release["revision"]):
        return "REVIEW_REQUIRED"
    if release.get("files")!=actual:
        return "QUARANTINE"
    if release.get("signer_trusted") is not True or release.get("publisher_verified") is not True:
        return "REVIEW_REQUIRED"
    if release.get("dependencies_resolved") is not True or release.get("remote_instructions") is not False:
        return "REVIEW_REQUIRED"
    if release.get("static_review")!="APPROVED" or release.get("advisory_current") is not True:
        return "REVIEW_REQUIRED"
    return "ELIGIBLE_FOR_SEPARATE_RUNTIME_REVIEW"
