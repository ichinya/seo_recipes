# PHP HTTP cookie security checks

`smoke.php` loads the real `Http\Message\Cookie` class and reads synthetic domain cases from `fixtures.json`. Run the following commands from the repository root.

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
