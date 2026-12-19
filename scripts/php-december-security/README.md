# PHP December security inventory contracts

Run from the repository root:

```bash
python3 -B -m unittest discover -s scripts/php-december-security -p 'test_*.py' -v
```

Only Python's standard library is needed. No PHP, remote requests, credentials,
or exploit payloads are used. `fixtures.json` contains synthetic observations,
including a fictional vendor advisory under `example.test`; it is not vendor
patch evidence. Live PHP qualification remains NOTRUN.

`patch_level` compares stable upstream releases within the verified 8.2–8.6
branches against the 17 December 2026 security releases. Prerelease/vendor
strings are UNKNOWN; EOL and future branches are OUTSIDE_BASELINE.
`assess_process` uses the observed running process, not the package merely
installed on disk. A manually verified backport is separately scoped to
CVE-2026-150728 and an exact loaded package revision. This tool cannot verify
the authenticity of a vendor advisory or discover runtime processes.

`assess_inventory` requires the caller's complete list of workload IDs. Missing
or duplicate observations are UNKNOWN. The result is a patch inventory,
not an application security attestation. See
`docs/hosting/testing/php-december-2026-security.md` for the live qualification plan.
