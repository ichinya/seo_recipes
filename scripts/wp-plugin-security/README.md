# WordPress plugin security checks

Python 3.10+, standard library only. Run from the repository root:

```bash
python3 -B -m unittest discover -s scripts/wp-plugin-security -v
python3 -B scripts/wp-plugin-security/evidence.py scripts/wp-plugin-security/evidence.json
python3 -B scripts/wp-plugin-security/inventory.py scripts/wp-plugin-security/fixtures.json
```

The inventory example intentionally exits **1**. It contains affected and unknown versions and an incomplete site. Exit **0** requires complete inventory with no UPDATE/UNKNOWN; **2** is invalid input. Rules cover December 2026 and January 2027: 14 results per site, 13 distinct CVEs. Inclusive affected ranges and minimum documented fixes are separate; an unverified version between them remains UNKNOWN.

## What the checks cover

- `inventory.py` compares reported copies and versions. AT_OR_ABOVE is a version decision for one CVE, not proof of a patched runtime. Current deployment recommendations may exceed the minimum security fix.
- `evidence.py` validates supplied, redacted staging observations against the December contract. The bundled `evidence.json` is an example, not a measurement collected from a site.

Follow the [staging checklist](../../docs/cookbook/wordpress/plugin-security-2027-01.md) to check mail delivery, translation caches and log previews in the installed plugins.

## Source provenance

The [January article](../../docs/cookbook/wordpress/plugin-security-2027-01.md) links the Wordfence CNA records, official release notes, referenced changesets and exact SVN tags inspected. TranslatePress's affected maximum is 3.4.3, its security fix is 3.4.4, and the existing separate XSS rule still requires 3.4.5. Email Log's affected maximum is 2.64 and its security fix is 2.65; 2.66 restores preview output after the 2.65 rendering regression. The article preserves the Email Log CNA's conflicting description and raw CVSS vector instead of silently rewriting them.

Keep real inventory and staging observations outside the repository. Never commit mail bodies, reset links, credentials, cookies or customer data.
