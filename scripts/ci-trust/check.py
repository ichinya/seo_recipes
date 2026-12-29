"""Synthetic trust decisions only. No shell, network, secrets or real publisher."""

import json
from pathlib import Path


def decide(request):
    event = request.get("event")
    required = {}
    if event == "pull_request":
        required.update(job="test", access="read", inputs="isolated")
    elif event == "pull_request_target":
        required.update(job="metadata", access="labels", inputs="metadata-only")
    elif event == "preview":
        required.update(job="build", access="read", inputs="isolated",
                        authorization="approved", env="empty")
    elif event in ("workflow_run", "push", "workflow_dispatch"):
        required.update(repo="origin", ref="refs/heads/main", actor="approved",
                        job="publish", access="scoped", inputs="approved", cache="trusted")
        if event == "workflow_run":
            required.update(parent_event="push", parent_workflow="build", result="success")
    else:
        return "UNKNOWN", ["event"]

    missing, rejected = [], []
    if required["job"] in ("build", "publish"):
        # reviewed comes from a separate approval record in this model.
        revision = request.get("reviewed")
        if not isinstance(revision, str) or not revision.strip():
            missing.append("reviewed")
        else:
            required["commit"] = revision
            if required["job"] == "publish":
                required["artifact"] = revision
    for field, expected in required.items():
        if request.get(field) is None:
            missing.append(field)
        elif request[field] != expected:
            rejected.append(field)
    if rejected:
        return "DENY", rejected + missing
    if missing:
        return "UNKNOWN", missing
    return "ALLOW", []


def run(scenarios):
    published, report = [], []
    for name, profile, changes, expected in scenarios["cases"]:
        request = scenarios["profiles"][profile] | changes
        outcome, reasons = decide(request)
        if request.get("job") == "publish" and outcome == "ALLOW":
            published.append(name)  # in-memory stand-in, no external side effects
        report.append({"case": name, "expected": expected, "observed": outcome, "fields": reasons})
    return report, published


if __name__ == "__main__":
    data = json.loads(Path(__file__).with_name("scenarios.json").read_text(encoding="utf-8"))
    rows, sent = run(data)
    print(json.dumps({"scope": "DATA_ONLY", "cases": rows, "fake_publisher": sent}, indent=2))
    ok = (len({row["case"] for row in rows}) == len(rows) == 24
          and all(row["expected"] == row["observed"] for row in rows)
          and sent == ["approved-release", "dispatch-approved"])
    raise SystemExit(0 if ok else 1)
