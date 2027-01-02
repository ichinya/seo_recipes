# WordPress plugin security checks

Python 3.10+, standard library only. Run from the repository root:

```bash
python3 -B -m unittest discover -s scripts/wp-plugin-security -v
python3 -B scripts/wp-plugin-security/evidence.py scripts/wp-plugin-security/evidence.json
python3 -B scripts/wp-plugin-security/inventory.py scripts/wp-plugin-security/fixtures.json
```

The inventory example intentionally exits **1**. It contains affected and unknown versions and an incomplete site. Exit **0** requires complete inventory with no UPDATE/UNKNOWN; **2** is invalid input. Rules cover December 2026 and January 2027: 14 results per site, 13 distinct CVEs. Inclusive affected ranges and minimum documented fixes are separate; an unverified version between them remains UNKNOWN.

## Three different kinds of evidence

- `inventory.py` compares reported copies and versions. AT_OR_ABOVE is a version decision for one CVE, not proof of a patched runtime. Current deployment recommendations may exceed the minimum security fix.
- `evidence.py` validates supplied, redacted staging observations against the December contract. The bundled `evidence.json` is an example, not a measurement collected from a site.
- `mail_boundary.py` implements the January isolation model. `test_mail_boundary.py` executes delivery, public-copy publication, scoped translation lookup and log preview with `mail-fixtures.json`. It checks actual transformed output and includes deliberately broken output to prove the assertions catch missing protections.

To run only the executable mail fixtures:

```bash
python3 -B -m unittest discover -s scripts/wp-plugin-security -p 'test_mail_boundary.py' -v
```

Delivery stays in an in-memory list, and only synthetic `.invalid` recipients are accepted. Reset markers cannot authorize anything. The model stores no reset subject, body or recipient in its log; ordinary notifications remain private. Public output, dictionaries, caches and diagnostics are checked for canaries. Log responses are checked after a privileged view to catch accidental reuse for a guest. Entity-encoded content is decoded once upstream, then escaped for text and again for the enclosing `srcdoc` attribute. The tests inspect both document structures and an empty iframe sandbox. Mutations introduce only harmless markup or weaken declared controls; no script executes and no remote URL is fetched.

This is **not** a WordPress, PHP, SQL, Apache or browser test. The trusted category and capability values come from the harness. The model excludes all mail from public translation storage and renders text only; it is deliberately narrower than TranslatePress and Email Log's real HTML behavior. HTMLParser does not enforce browser CSP or sandbox semantics. Nothing here proves that a deployed plugin contains the vendor patch. Use the documented isolated-staging checks for that.

## Source provenance

The [January article](../../docs/cookbook/wordpress/plugin-security-2027-01.md) links the Wordfence CNA records, official release notes, referenced changesets and exact SVN tags inspected. TranslatePress's affected maximum is 3.4.3, its security fix is 3.4.4, and the existing separate XSS rule still requires 3.4.5. Email Log's affected maximum is 2.64 and its security fix is 2.65; 2.66 restores preview output after the 2.65 rendering regression. The article preserves the Email Log CNA's conflicting description and raw CVSS vector instead of silently rewriting them.

Fixtures verify model behavior and documentation consistency, not live advisory availability. Keep real inventory and staging observations outside the repository; never commit mail bodies, reset links, credentials, cookies or customer data.
