# LiteSpeed vhost security regression fixtures

Companion to [the hosting security recipe](../../docs/hosting/testing/litespeed-vhost-security.md), checked 2027-01-02 for CVE-2026-163990.

## Run

From the repository root, as an unprivileged POSIX user with Python 3:

```bash
python3 -B -m unittest discover -s scripts/litespeed-vhost-security -p 'test_*.py' -v
python3 -B scripts/litespeed-vhost-security/inventory.py scripts/litespeed-vhost-security/fixtures.json
```

The filesystem lab requires `O_NOFOLLOW`, `O_DIRECTORY`, `O_NONBLOCK` and directory descriptors. It refuses to run as root. No network, server, CGI, shell commands, package changes, environment exports or privilege switching are used. The lab owns a private temporary directory and removes it on exit.

## What is checked

- `inventory.py` interprets supplied observations. Enterprise and OpenLiteSpeed have separate minimum versions, 6.3.7 and 1.9.3. Canonical upstream versions are required; unknown suffixes, prereleases and missing evidence cannot pass. It checks full package revision, source attestation, timestamps, every required instance and both server/helper digests. Embedded and separate helpers are represented explicitly.
- `isolation.py` validates a normalized host policy and operates on two synthetic vhosts. It checks distinct tenant identities, nonoverlapping roots and host control of internal environment. Tenant values use an exact app allowlist and reject every C0 character (U+0000–U+001F) and DEL (U+007F). It appends only a fixed harmless marker after checking vhost identity, canonical relative paths, private directory/file modes, regular file type and link count. Component opens use directory descriptors and no-follow flags.
- `fixtures.json` records primary source URLs, dated version cases, one synthetic build inventory and two synthetic vhost policies. Its package revision, repeated-letter digests and `vendor.example.test` URL are intentionally fictional.
- `test_inventory.py` and `test_isolation.py` contain 70 tests. Every rejected filesystem operation compares A, B and the host sentinel with their previous contents, including B-to-A attempts. A safe mutant test replaces the handler with one that writes a harmless marker before rejecting; the preservation check must detect the write for each of those three temporary files.

## Inventory result contract

| Result | Meaning |
| --- | --- |
| `UPSTREAM_BASELINE_RECORDED` | Supplied build/process evidence is consistent with the named upstream CVE baseline |
| `VENDOR_BACKPORT_RECORDED` | Caller-verified evidence matches the exact product, CVE, version, revision and both binaries, including helper coverage |
| `UPDATE_REQUIRED` | Version is below that product's baseline without matching backport evidence |
| `RUNNING_BINARY_MISMATCH` | Observed server/helper or revision differs from the declared installation |
| `UNKNOWN` | Missing, ambiguous or invalid evidence |

CLI exit code 0 means the supplied inventory is complete and consistent; 1 means it does not meet that contract; 2 means invalid input. `target_validation` is always `NOTRUN`. Source URLs are syntactically checked but never fetched. `provenance_verified` and `vendor_backport.verified` are supplied attestations, not verification performed by this script. The application must establish the trust and provenance of its inventory input.

For a real private inventory, replace synthetic observations outside the repository. Record the canonical upstream version separately from the package revision. Include an `installed` manifest and a `running` observation for each required node, as in the fixture. The running observation must follow the installed evidence and identify both processes/binaries; an HTTP version banner cannot substitute for it. For an embedded helper the two manifest digests are the same. A separate helper has its own manifest entry. A backport record must bind both digests to the exact package revision and vendor advisory for this CVE.

## Limits

This is an independent policy model, not LiteSpeed configuration syntax and not a reproduction of the vendor patch. Tenant UID/GID values are logical labels; all temporary files belong to the current unprivileged runner. Tests do not establish actual cross-UID isolation, ACL correctness, mount namespace behavior, concurrent filesystem race resistance, CGI parsing or a patched `lscgid`. Unique socket names are checked in the policy; no socket is created and its OS permissions are not tested. File mode 0700/0600 requirements are deliberately strict fixture rules, not a bulk permission-change prescription for a real deployment.

Real server qualification and vendor integration tests remain `NOTRUN`. Follow the recipe's separate deployment and live acceptance steps on an already patched authorized staging system.
