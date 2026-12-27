"""Offline triage of one complete or partial plugin list per site."""
import json
import re
import sys
from pathlib import Path

RULES = {
    'smart-admin-assistant': ('CVE-2026-159325', '2.4.6'),
    'wc-vendors': ('CVE-2026-159307', '2.7.4.2'),
    'wp-travel': ('CVE-2026-159303', '12.2.3'),
}


def version(value):
    if isinstance(value, str) and re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,6}){1,3}', value):
        parts = tuple(map(int, value.split('.')))
        return parts + (0,) * (4 - len(parts))
    return None


def audit(data):
    sites = data['sites']
    if not isinstance(sites, list) or not sites:
        raise ValueError
    seen = set()
    for site in sites:
        name, plugins = site['site'], site['plugins']
        if not isinstance(name, str) or not name.strip() or name in seen:
            raise ValueError
        seen.add(name)
        if not isinstance(plugins, list) or any(
                not isinstance(p, dict) or not isinstance(p.get('name'), str)
                or not re.fullmatch(r'[a-z0-9_-]+', p['name']) for p in plugins):
            raise ValueError
        identified = []
        unresolved = False
        for plugin in plugins:
            name = plugin['name']
            original = plugin.get('original_slug', name if name in RULES else None)
            if (not isinstance(original, str) or not re.fullmatch(r'[a-z0-9_-]+', original)
                    or (name in RULES and name != original)):
                unresolved = True
                continue
            identified.append((original, plugin))
        for slug, (cve, floor) in RULES.items():
            matches = [p for original, p in identified if original == slug]
            result = 'UNKNOWN'
            if not matches and not unresolved and site.get('complete') is True:
                result = 'ABSENT'
            if len(matches) == 1:
                installed = version(matches[0].get('version'))
                if installed is not None and (not unresolved or installed < version(floor)):
                    result = 'UPDATE' if installed < version(floor) else 'AT_OR_ABOVE'
            yield dict(site=name, plugin=slug, cve=cve, minimum=floor,
                       result=result, copies=[{k: p.get(k) for k in ('name', 'status', 'version')}
                                              for p in matches])


def main(path):
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        rows = list(audit(data))
    except (OSError, KeyError, TypeError, ValueError):
        print('Invalid inventory', file=sys.stderr)
        return 2
    print(json.dumps(rows, indent=2))
    return int(any(r['result'] in ('UNKNOWN', 'UPDATE') for r in rows)
               or any(s.get('complete') is not True for s in data['sites']))


if __name__ == '__main__':
    sys.exit(main(sys.argv[1]) if len(sys.argv) == 2 else 2)
