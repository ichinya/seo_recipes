# Vercel request diagnostics: local evidence and subprocess fixtures

Checked **2026-12-22**. These helpers analyze saved evidence. The public CLI has no network mode, login, deployment, SDK call, policy mutation or credential generation.

- [BotID recipe](../../docs/hosting/testing/vercel-botid-classification.md): verdict/category, Priority eligibility and CDN observations.
- [HTTP timing recipe](../../docs/hosting/testing/vercel-http-latency-diagnostics.md): cumulative seconds, identity, cache and incomplete transfers.

## Run

```bash
python3 -B scripts/vercel-request-diagnostics/diagnose.py botid scripts/vercel-request-diagnostics/fixtures/botid.json --cdn-manifest scripts/vercel-request-diagnostics/fixtures/cdn-manifest.json
python3 -B scripts/vercel-request-diagnostics/diagnose.py latency scripts/vercel-request-diagnostics/fixtures/latency.json
python3 -B -m unittest discover -s scripts/vercel-request-diagnostics -p 'test_*.py' -v
```

**75 tests:** BotID 29, latency 35, transport 11. Exit 0 from `diagnose.py` means a local report was produced; inspect its states and issues. It is not a success verdict about every capture. Invalid evidence returns exit 1 with no partial output. Every report has `live_qualification: NOT_RUN`.

## Shared capture contract

`evidence.py` imports strict JSON/time normalization from the existing `scripts/vercel-log-export/log_export.py`. CDN input uses that existing parser, hashes, paging checks and observation references. The implementation is not copied into this folder. The previous Alerts/Billing, log export and RPKI suites remain separate.

The new bundle is a local schema with at most 256 captures and a 1 MiB JSON file budget. Repeated capture IDs require type-sensitive equality of canonical JSON facts: `true` differs from `1`. A duplicate of the same capture is ignored; different captures survive even with identical payloads. Missing context is not reconstructed from another observation. Only selected fields appear in reports; raw request headers, cookies, bodies, deprecated classificationReason and SDK responseHeaders are omitted.

### BotID

`fixtures/botid.json` contains five synthetic server-result observations. `sdk_result` uses published SDK field names. Scope, Priority evidence, execution mode and request association are local capture metadata. `application_branch` is a local boolean predicate, not an observed HTTP status or WAF action. `PROVIDER_VERIFIED_BOT` reports a provider claim, not an independent DNS/IP identity check.

Categories are case-sensitive strings. New values remain `UNKNOWN_VALUE` with the original value. Missing/null/invalid are distinct. Project Priority eligibility requires an explicit boolean and evidence; plan names and Observability Plus do not establish it. Development or unconfirmed client results get no qualified application branch or CDN join.

`cdn-manifest.json` plus the two JSONL files deliberately contains two request observations with the same request ID. Several BotID checks can refer to both. References are kept; unique HTTP operations and population completeness stay unknown. The CLI log-export schema does not invent BotID fields. SDK categories and CDN UI/export availability require their own live qualification.

### Latency

`fixtures/latency.json` contains eight synthetic captures: same-context MISS before/after, HIT, timeout, TLS failure, redirect, reuse and plain HTTP. `metrics` is the documented curl write-out JSON profile; all surrounding fields are local metadata. This is not Vercel httpstat JSON. The local profile accepts cumulative seconds with microsecond precision, bounded to 0..86400 seconds; unknown units or values outside the profile are unusable.

Single-connection phases require known redirect/connection counts, a supported protocol and monotonic milestones. HTTP with a nonzero TLS milestone needs a separate profile. A curl error can still emit write-out JSON. Process exit code and HTTP status are kept separate; incomplete transfers retain known elapsed values without a complete phase claim.

Comparison needs a pinned logical deployment plus fresh URL-resolution evidence, matching request/network/tool/cache conditions and a later independent capture. The resolution age limit is a local policy, not provider evidence. Unknown cache enum values are preserved but cannot qualify comparisons. Deltas are differences between two observations, not CPU time, cold starts or performance SLA.

### Fake subprocess dispatch

`transport.py` is an explicit test harness, not a Vercel CLI replacement. Tests create fake executables in temporary directories, supply an isolated environment, execute them without a shell and inspect the call trace. Missing `httpstat` permits curl only without forwarded flags and with a supported CLI contract baseline. A started failure, process timeout, launch error or oversized output does not retry through curl. The harness limits execution/output and never resolves deployments or creates bypass tokens. It has no public command-line entry point.

The fake curl result is fed to the real timing normalizer. This verifies executable dispatch/data flow while keeping actual network probes **NOT_RUN**.

## Primary-source verification

- [BotID announcement, 21 Dec](https://vercel.com/changelog/botid-checks-now-include-reason-categories) and [reason categories](https://vercel.com/docs/botid#reason-categories).
- [botid@1.5.17 package](https://registry.npmjs.org/botid/-/botid-1.5.17.tgz): npm shasum `d0db8c6182c7b88132b74e83ff9a2f275d0e8dff`; read `dist/server/index.d.ts` and `dist/server/index.mjs`, no SDK call. Category is `string | undefined`, independent of isBot.
- [httpstat announcement, 21 Dec](https://vercel.com/changelog/debug-request-latency-with-vercel-httpstat), [reference](https://vercel.com/docs/cli/httpstat), [release notes](https://vercel.com/docs/cli/release-notes): fallback baseline 69.5.0 released 18 Dec, not the command's first release.
- [CLI 69.6.0 package help](https://registry.npmjs.org/vercel/-/vercel-69.6.0.tgz) was inspected. The available GitHub default HTTPstat source lacked the newer fallback branch; release ref 7594d59 did not resolve during verification. We do not present that snapshot as implementation evidence for the new branch.
- [curl manual](https://curl.se/docs/manpage.html) for write-out metrics and errors; [Vercel response headers](https://vercel.com/docs/headers/response-headers#x-vercel-cache) for the cache-state registry.

Downloaded packages and extracted source/help stay outside the repository. SDK production checks, Priority-account eligibility, category export shape, authenticated Vercel CLI dispatch, automatic protection-token creation and actual endpoint timing are **NOT_RUN**.
