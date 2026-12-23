# Vercel Observability / Alerts offline contracts

Run from the repository root with Python 3.9+ and the standard library:

```bash
python3 -B -m unittest discover -s scripts/vercel-observability-regression -p 'test_*.py' -v
```

The host needs IANA timezone data for `zoneinfo` (normally included with the OS).
No Vercel account, credentials, subscription changes, deployments or outgoing
notifications are used. Live qualification remains **NOTRUN**.

Timestamp inputs use `YYYY-MM-DDTHH:MM:SS[.fraction]` with an explicit `Z` or
`+/-HH:MM` offset. Fractions contain one to six digits and are padded to six
before `fromisoformat`, preserving the instant and numeric offset. This fits
the [Python 3.10 parser contract](https://docs.python.org/3.10/library/datetime.html#datetime.datetime.fromisoformat).
More than six fractional digits are rejected rather than silently truncated;
this helper does not claim nanosecond precision. The compatibility tests exercise
that legacy precision constraint on Python 3.12.16; native Python 3.9/3.10 runs
were unavailable in the qualification environment.

## Billing model

`billing.estimate(window, context, rate, credit)` accepts one project interval
`[start, end)` with explicit timestamp offsets and a stable plan/configuration.
It is a local normalization schema, **not** a Vercel API request/response format.
All four event counts are required; missing, additional unknown categories,
bytes, 8KB ISR units and old combined CDN counts cannot silently become a
billable-events subtotal. Image cache writes are excluded from Plus only.
Infrastructure cost is never estimated by this function.

The announced change has a calendar effective date of 20 January 2027, but the
source does not supply a cutover hour/timezone. The fixture's UTC midnight and
Yekaterinburg midnight are **hypothetical boundaries for algorithm tests**, not
verified Vercel billing facts. A real Flat Rate ISR estimate must supply a
confirmed boundary with its IANA timezone and evidence reference. A spanning
window requires separate actual counts, not time-weighted allocation.

Rate and credit records also need caller-verified evidence. `confirmed` or
`allocated` is an input contract and does not make this script an independent
source verifier. Rate and money values are exact decimal strings, counts are
nonnegative integers; the local numeric guard is 2^63-1 per category. This is
not a provider usage limit. Unknown rate keeps the gross total unknown.
Unknown credit leaves `net_usd` null. Only credit explicitly allocated to this
line is subtracted; the full monthly team allowance is not repeated per project.

## Alert evidence model

`timeline_durations` compares offset-aware local observations of UI timeline
stages. Missing endpoints yield null durations. Contradictions raise ValueError.
`audit_coverage` checks an explicitly complete export interval against 90 days;
its COVERED_INTERVAL result does **not** claim all incident stages exist in CSV.
Access denied, incomplete export and missing timestamps remain distinct.

`delivery_state` operates on a normalized receiver record, not raw webhook JSON.
Use the real `alerts.triggered` envelope and actual captured IDs to construct
that record in your trusted adapter. `signature_verified` means verification
already happened there; this tool does not verify a signature. Store team,
project, destination and group scope with each record. If the raw optional
groupId is absent, do not invent it for a group-specific delivery claim.

The capture `attempt_id`, `event_facts`, storage timestamps and consumer result
are local fields. The webhook `id` is the documented delivery identifier, not
proof of a documented stable retry identifier. `deduplicate_attempts` removes
only identical repeated captures. Distinct attempts and delivery IDs survive,
even inside one group; inconsistent event facts for the same delivery ID raise
an error. A producer/consumer idempotency implementation must be tested separately.

A timely 2xx without storage is HTTP_ACK_ONLY. Storage despite a timeout/5xx is
STORED_ACK_MISSING and may be followed by retry. PROCESSED confirms the recorded
consumer step, not that a person read a Slack message/email or that the original
incident was resolved. Timing at exactly 30 seconds is treated conservatively.

Current monitor destinations and historical audit targets stay separate from
receiver evidence in `destination_report`. Neither configuration nor publication
audit alone produces a delivery success state. Each entry in `receipts` retains
team/project/destination/group scope, delivery and capture IDs, `attempted_at`,
the recorded `event_facts`, and its individual `state`. The compatibility
`delivery_states` list is only a summary; use receipt identities to distinguish
an initial publication from a later escalation. Audit targeting is not joined
to a particular receipt automatically. Conflicting known `group_id` and payload
`event_facts.groupId` are INCONSISTENT (or ValueError during deduplication).
An absent optional payload group is preserved as absent, not reconstructed.
The report applies the same capture-identity/equality checks as
`deduplicate_attempts`: identical captures appear once, distinct retry attempts
remain separate. Conflicting capture versions or delivery facts remain visible
as INCONSISTENT with the original normalized record and an error. Missing
identities/scope stay UNKNOWN; missing event facts are UNKNOWN_EVENT_FACTS and
are not promoted to confirmed processing. Unknown destination scope is retained
for review, while explicitly different destinations belong in their own report.

Primary sources and live qualification plans are in:

- `docs/hosting/testing/vercel-observability-billing.md`
- `docs/hosting/testing/vercel-alerts-evidence.md`

Fixture counts, destinations, IDs, credits, receipts and confirmations are all
synthetic. No recorded private account usage or audit export is included.
