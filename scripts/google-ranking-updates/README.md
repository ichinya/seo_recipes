# Google ranking chronology: offline regression fixtures

Run from the repository root with Python 3.9+ and the system IANA timezone data:

```bash
python3 -B -m unittest discover -s scripts/google-ranking-updates -p 'test_*.py' -v
```

`fixtures/2026-12-17.json` contains manually reviewed facts from these primary sources:

- [December 2026 Core](https://status.search.google.com/incidents/AXrqxXXdtSjj3672ux7X)
- [December 2026 Spam](https://status.search.google.com/incidents/heo3hA3QQ3rnMjqxFW5z)
- [January 2027 Core announcement](https://status.search.google.com/incidents/fU879N8NogSGvAqh2dqp)

`checked_on` is the editorial check date in `checked_date_timezone`; `checked_at`
is the precise retrieval time. Event calendar labels and the last observed day are
derived in `source_timezone`. Thus this 17 December Yekaterinburg check still has
a 16 December Pacific cutoff. Actual timestamps retain their UTC offsets; a
date-only start is not midnight. The last observed day is not automatically a
complete GSC reporting day.

`chronology.py` validates distinct incident IDs and compatible states, labels days
touched by observed rollouts, and checks a minimum wait after confirmed Core
completion. It preserves actual start separately from publication time and does not
use `dashboard_began_at`, scheduled month, or estimated duration as rollout bounds.
A completion post and the card's end remain separate even if their order differs.

Tests include invalid mutations: fabricated midnight, false completion, a rolling
state on an announcement, duplicate incidents, mismatched source identity, a naive
timestamp, and an out-of-snapshot day. Synthetic year-2020 cases test the seven-day
wait boundary without inventing a completion date for December 2026.

## Qualification boundary

These tests make no network calls and establish no site-level causality. They do not
prove the live cards still match this dated snapshot. Before updating the editorial
record, reread the linked cards, retain the previous observation, update the reviewed
fixture and its source facts, and run tests. After a Core completion, the
[official guidance](https://developers.google.com/search/docs/ranking/core-updates)
requires waiting at least a full week before analysis; data completeness, equal
comparison windows, seasonal effects, and overlapping updates still need a separate
check using the recipe in `docs/info/google/core-update-recovery.md`.
