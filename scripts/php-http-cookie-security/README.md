# PHP HTTP cookie security checks

Run from the repository root with Python 3.10+:

```bash
python3 -B -m unittest discover -s scripts/php-http-cookie-security -v
python3 -B scripts/php-http-cookie-security/inventory.py scripts/php-http-cookie-security/composer.fixture.json --observed scripts/php-http-cookie-security/observed.fixture.json
```

The tests use only the standard library, synthetic cookie values and `.test`
names. They do not execute Composer, PHP, an HTTP transport or external requests.
The supplied observation and lock-shaped fixture are not evidence of an installed
application. The lock fixture references the real 1.17.0 commit to demonstrate
the format; it does not fetch or install that package.

## Inventory

`inventory.py composer.lock [--observed observed.json]` reads both `packages` and
`packages-dev`. It reports transitive dependents, replacements/providers, aliases,
stable release levels and an optional version/reference match with one supplied
observation. Source/dist reference conflicts require review. The GHSA's 1.16.3
field conflicts with the CNA and published 1.17.0 release; 1.16.3 does not receive
an automatic fixed classification.

Missing lock returns `LOCKFILE_MISSING`; a complete lock without the package
returns `NOT_LISTED_IN_LOCK`. Neither is success or proof of absence across
deployed copies. A missing package list, duplicate package, malformed JSON or
unreadable input is an error. Observations must contain `package`, `version`,
`reference`, `workload_id`, `artifact_id`, and a timezone-bearing `observed_at`.
The tool cannot verify those claims, their freshness, code provenance, OPcache or
workload coverage. Inventory all expected workloads outside this single-file check.

Exit 0 means only `BASELINE_AND_ARTIFACT_MATCH`, exit 1 means incomplete or
non-matching evidence, and exit 2 means invalid input. A lock with an adequate
version but no observed artifact returns `BASELINE_IN_LOCK` and exit 1.

## Scope policy contract

`scope.py` models a narrow application policy: canonical ASCII DNS labels, exact
host or dot-delimited child, an explicit allowlist of accepted Domain scopes,
origin validation on intake, and a separately retained host-only flag. It rejects
single-label Domain scopes, IP, ambiguous numeric host forms, IDN (including
`xn--` A-labels), ports, URLs, wildcard, whitespace, trailing dots and malformed
labels. Numeric/hex-numeric final labels are rejected rather than interpreted as
legacy IPv4. It does not implement a public suffix list, full RFC
cookie parsing, Path/Secure/expiry or a production jar. Call `accept_scope` before
`eligible`; constructing `CookieScope` directly bypasses intake validation.

This is not a port or test of `Http\Message\Cookie`. In 1.17.0 that class still
returns true for an unset domain, and `isValid()` is not domain-scope validation.
Host-only and PSL expectations belong to the separate jar/integration policy.

## Real PHP class smoke

With a trusted local package and PHP 7.3+ (use a maintained PHP version):

```bash
php -l scripts/php-http-cookie-security/smoke.php
php -d allow_url_fopen=0 scripts/php-http-cookie-security/smoke.php --autoload /path/to/vendor/autoload.php
```

Or provide the standalone upstream `src/Cookie.php` from tag 1.17.0, commit
`580b25e3f0f5485960264d903a2b850e7808b2b2`, and preserve its MIT `LICENSE` beside it:

```bash
php -d allow_url_fopen=0 scripts/php-http-cookie-security/smoke.php --source /path/to/Cookie.php
```

The source mode verifies SHA-256
`d19cc21bdf5cb92edf312b0a3d7505576ceaf8040d76dad2aafe69615bd82640` before loading
the class. No Composer dependencies are needed for this mode. Its upstream Git
blob is `ffd16fd733ccd1075f1fca267d859bad694fdcd8`. The autoload mode checks
Composer version/reference metadata and permits only stable 1.x >=1.17.0; it
cannot authenticate arbitrary vendor contents. Never use an untrusted autoloader.

The 17 PHP checks cover the real class's domain comparisons, leading-dot/case
normalization and final-newline rejection. Diagnostic expectations document the
class's unset-domain and missing PSL/host-only policy. No real cookies are read
or sent. A successful class smoke is not CookiePlugin/jar or deployed-workload
qualification; that integration remains `NOTRUN` until tested separately.

Observed for the 2 January 2027 recipe: PHP 8.4.29 CLI ran the pinned standalone
class with `-n -d allow_url_fopen=0`; all 17 checks passed. PHP lint also passed,
and a nonmatching local JSON fixture was rejected before `require` with exit 1
and no stdout. Provenance and the actual smoke result are in
[standalone-smoke-2027-01-02.json](./standalone-smoke-2027-01-02.json).
Composer-autoloader, CookiePlugin/jar and deployed-workload integration remain
`NOTRUN`. This result is not a running application's inventory observation.

See `docs/hosting/testing/php-http-cookie-security.md` for the source matrix,
release procedure, integration acceptance criteria and SEO rollback checks.
