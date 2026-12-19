# Google ranking chronology: offline regression fixtures

Run from the repository root with Python 3.9+ and the system IANA timezone data:

```bash
python3 -B -m unittest discover -s scripts/google-ranking-updates -p 'test_*.py' -v
```

`fixtures/2026-12-17.json` preserves the earlier, open Core observation.
`fixtures/2026-12-19.json` is the current default and adds the official completion
on 18 December without rewriting the earlier snapshot. Both contain manually
reviewed facts from these primary sources:

- [December 2026 Core](https://status.search.google.com/incidents/AXrqxXXdtSjj3672ux7X)
- [December 2026 Spam](https://status.search.google.com/incidents/heo3hA3QQ3rnMjqxFW5z)
- [January 2027 Core announcement](https://status.search.google.com/incidents/fU879N8NogSGvAqh2dqp)

`checked_on` is the editorial check date in `checked_date_timezone`; `checked_at`
is the precise retrieval time. Event calendar labels and the last observed day are
derived in `source_timezone`. Thus the historical 17 December Yekaterinburg check
still has a 16 December Pacific cutoff. The new check is 19 December 13:02:48 UTC,
05:02:48 PST. Actual timestamps retain their UTC offsets; a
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
wait boundary independently of source facts. The new completion tests preserve
the 02:09 PST post and the 02:10 PST card end as distinct timestamps.

## Planning and the report completeness gate

`daily_comparison_plan(event, source_timezone)` returns the candidate baseline
25 November–1 December, post window 19–25 December, seven-day minimum
25 December 02:10 PST, and the earliest complete daily window boundary
26 December 00:00 PST. These are plans, not observations about future data.
Elapsed time across daylight saving changes is also tested.

`assess_daily_comparison(snapshot, core_id, evaluated_at, report_days,
report_timezone)` accepts explicit per-day coverage records, for example
`{"date": "2026-12-19", "status": "COMPLETE", "clicks": 0}`. The caller must
establish that status from its actual export; this module does not infer it from
HTTP success or zero/nonzero metrics. It checks all seven pre and seven post days,
the end of the entire post window, a source reread after that boundary, and any
known overlapping rollout in the fixture. Missing, partial, errored, unavailable
and unknown days prevent eligibility. Duplicate days and a mismatched report
timezone raise errors; days must be normalized before calling the gate.

`ELIGIBLE_FOR_REVIEW` is deliberately limited to manual review. It does not certify
that the small incident list is exhaustive, adjust Black Friday/Christmas demand,
compare matching segments, or determine causality. `causal_attribution` remains
`UNDETERMINED`. The later reviews, zero-click reports and additional rollout in
`test_completion.py` are explicitly synthetic test inputs, not future source facts.

## Qualification boundary

These tests make no network calls and establish no site-level causality. They do not
prove the live cards still match this dated snapshot. Before updating the editorial
record, reread the linked cards, retain the previous observation, add a dated reviewed
fixture and its source facts, and run tests. After a Core completion, the
[official guidance](https://developers.google.com/search/docs/ranking/core-updates)
requires waiting at least a full week before analysis; data completeness, equal
comparison windows, seasonal effects, and overlapping updates still need a separate
check using the recipe in `docs/info/google/core-update-recovery.md`.
