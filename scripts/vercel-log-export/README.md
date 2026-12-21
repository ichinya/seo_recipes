# Vercel CLI log export: local evidence checks

Checked 2026-12-21. This directory analyzes saved CLI output only; it performs no network requests, deployments, account queries or notifications. The manifest is a local SEO Recipes capture contract, not a Vercel API schema.

See [the recipe](../../docs/hosting/testing/vercel-log-export-diagnostics.md) for primary sources, CLI69.6.0 output flags, capture commands and qualification.

```bash
python3 -B scripts/vercel-log-export/log_export.py scripts/vercel-log-export/fixtures/manifest.json
python3 -B -m unittest discover -s scripts/vercel-log-export -p 'test_*.py' -v
```

## Evidence contract

- `fixtures/manifest.json` describes five synthetic captures: typed runtime, two typed request pages, projected records-only invocations and projected records-only runtime. IDs, retention evidence and cursors are illustrative.
- Store both stdout and stderr. With `--records-only`, summary and warnings are on stderr. Without it, typed records, warnings and summary use stdout; a command failure may write a JSON error on stderr.
- The typed-line profile is verified against the linked official `json-output.ts` snapshot; the 69.6.0 flags and channel switch are verified against that release's packaged help. Confirm the actual account output before live use. Unknown envelopes or non-JSON stderr fail explicitly.
- Set scope, exact `[start,end)` window, filter, CLI version, captured time, exit code and source-specific output fields. Use explicit `timestamp_encoding` (`iso8601` with timezone or integer `epoch_ms`), never infer its unit. Supply available retention interval and evidence from the selected account/plan. The helper accepts one confirmed project/environment per capture, not unrestricted team-wide output.
- Each relative artifact path has a SHA-256 digest. The local reader rejects path traversal, escaping symlinks, invalid UTF-8/JSONL, duplicate JSON keys, non-finite numbers and conflicting captures. It never silently skips malformed records.
- Pagination metadata is checked against local page sequence, original query context and opaque cursor chain. Repeat `--fields` and `--records-only` with `--next`; changed output profiles are visible.
- Limits are 32 captures, 4 MiB/file, 16 MiB total and 20000 observations. Inputs beyond these limits fail. Raw log messages and arbitrary record payloads are not repeated in the normalized report.

## Interpretation

Exit `0` means the saved capture set and metadata are internally consistent (`CAPTURED_QUERIES`). Exit `2` reports incomplete evidence; exit `1` rejects invalid input without a partial report. None means live qualification passed.

The fixture produces runtime=3, requests=3 and function-invocations=5 **observations**. A request at a page boundary is deliberately repeated. Only an identical reread of the same local `capture_id` is ignored. Every `(capture_id, ordinal)` remains a separate observation; requestId, invocationId, timestamp or content are never used as an event deduplication key.

Correlation is scoped by team/project/environment/deployment and window. It records shared IDs, not causal proof. Missing or excluded fields stay unknown; background without an HTTP request is valid. An invocation's `errorCode: timeout` survives HTTP200, `-1` measures remain unrecorded, and zero stays zero.

Population completeness is always `NOT_ESTABLISHED` and billing events remain null. CLI paging is best-effort: equal timestamps may repeat or be skipped, and runtime caps are independent of terminal cursors. Retention and excluded intervals impose further limits. Do not feed observed log counts into the billing calculator as complete usage.

The 56 tests include real subprocess runs of this local CLI and comparison with `alerts.deduplicate_attempts`: identical capture rereads may collapse, separate receiver attempts or log observations must remain. Baseline Vercel Alerts/Billing and RPKI fixtures are separate suites. Authenticated exports, actual retention, deployed ISR/Fluid correlation and invoice reconciliation are **NOTRUN**.
