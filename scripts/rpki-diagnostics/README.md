# RPKI and BGP operational evidence

Run with Python 3.9+ from the repository root:

```bash
python3 -B -m unittest discover -s scripts/rpki-diagnostics -v
python3 -B scripts/rpki-diagnostics/diagnose.py \
  scripts/rpki-diagnostics/fixtures/validator-failure.json \
  --previous scripts/rpki-diagnostics/fixtures/before.json
```

All checked-in observations are synthetic. Documentation prefixes and ASNs are
used only as identifiers; no routes are announced and no probes run. The live
qualification state is NOTRUN. `scenarios.json` separates the 17 December article
publication from the 18 November incident. It is not a capture of RIPE RIS data.

## Input contract

`diagnose.py` consumes a small normalized export, not any vendor's native JSON.
Create an explicit adapter before using real RP, router, collector or probe output.
Keep the original redacted data and field mapping beside each normalized export.
The recipe lists the evidence that a collector must establish.

- `evaluated_at` and every `measured_at` include a timezone. The latter is the
  underlying observation or last successful validated-data generation time, not
  the time an old file was downloaded again. `fetched_at` is never a freshness
  substitute. `max_age_seconds` is a declared operational budget, not an RPKI
  certificate lifetime or protocol timer.
- Timestamps use `YYYY-MM-DDTHH:MM:SS[.fraction]Z` or an explicit `±HH:MM`
  offset, with one to six fractional digits. Fractions are padded to six digits
  before parsing for Python 3.9/3.10 compatibility; higher precision is rejected
  without rounding. Tests ran on Python 3.12.16; older interpreters were not
  available for a runtime qualification.
- Validator IDs are explicit and unique. A missing or duplicate expected
  observation is UNKNOWN. Blank implementation/version labels are rejected;
  implementation labels are compared after trimming and case normalization.
  A second copy of the same implementation does not establish diversity.
- `health=OK`, `complete=true`, nonzero VRP count, matching route, named version
  and fresh data are needed to review `reported_state`. Raw `Valid`, `Invalid`
  and `NotFound` are preserved separately from the reviewed state. Empty, failed,
  stale or partial exports do not certify NotFound.
- An established RTR connection is reported separately. It does not prove that a
  router has applied the expected VRPs or policy. This script does not read a RIB.
- BGP observations are matched by exact prefix plus origin ASN. Duplicate
  `(collector, peer_asn)` observations for that target route, unstable sessions, unknown visibility and
  incomplete/stale windows are excluded. Peer observations and unique peer ASNs
  are separate counts; neither is global reachability. Records for other prefixes
  or origins are excluded without suppressing a valid target-route peer or
  changing its comparison cohort.
- Probe results retain target, source ASN, IP family and measurement time. DNS/TCP/TLS/HTTP and expected
  content are separate. A 403 is an HTTP response, and 200 with a challenge or wrong
  body does not meet the expected-content check.

`compare()` requires a later observation of the same prefix/origin. Changed
validator builds, expected inventory, collector/probe cohorts or freshness budgets
create a comparison boundary. A state transition also requires strictly newer
measurements from every expected validator; a later evaluation of conflicting
same-generation records is UNVERIFIED_TRANSITION. Even a healthy observed Invalid→NotFound transition does not establish
new origin authorization. No output changes routing policy; causality always
remains UNDETERMINED until independently investigated.

## Qualification

The tests cover loss of VRPs, valid/invalid to NotFound, differing implementations,
stale data over a healthy RTR session, session resets, duplicate collectors,
partial visibility, IPv6 identity and independent HTTP failure. The detailed
read-only collection plan and isolated lab matrix are in
`docs/hosting/testing/rpki-validator-failure-diagnostics.md`. Certificate
validation is left to maintained RPKI implementations; this helper does not
generate certificates, modify trust anchors or implement a relying party.
