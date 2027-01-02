"""Offline triage of one complete or partial plugin list per site."""
import json
import re
import sys
from pathlib import Path

# One result per site, edition and CVE. A plugin may have several distinct fixed versions.
DECEMBER_RULES = (
    ('smart-admin-assistant', 'CVE-2026-159325', '2.4.6'),
    ('wc-vendors', 'CVE-2026-159307', '2.7.4.2'),
    ('wp-travel', 'CVE-2026-159303', '12.2.3'),
    ('asgaros-forum', 'CVE-2026-159679', '3.6.3'),
    ('defender-security', 'CVE-2026-159672', '6.5.0.1'),
    ('translatepress-multilingual', 'CVE-2026-158525', '3.4.4'),
    ('translatepress-multilingual', 'CVE-2026-158768', '3.4.5'),
    ('privatecontent-free', 'CVE-2026-84255', '1.6.0'),
    ('privatecontent-pro', 'CVE-2026-84255', '9.11.0'),
    ('update-urls', 'CVE-2026-157155', '1.5.6'),
    ('pepro-ultimate-invoice', 'CVE-2026-158502', '3.2.57'),
    ('hungarian-pickup-points-for-woocommerce', 'CVE-2026-159722', '4.3.7'),
)
JANUARY_RULES = (
    ('translatepress-multilingual', 'CVE-2026-156503', '3.4.4'),
    ('email-log', 'CVE-2026-147263', '2.65'),
)
RULES = DECEMBER_RULES + JANUARY_RULES
SLUGS = {slug for slug, _, _ in RULES}
# An inclusive CNA range can end before the first documented fix.
AFFECTED_THROUGH = {
    'CVE-2026-158502': '3.2.56',
    'CVE-2026-159722': '4.3.5',
    'CVE-2026-156503': '3.4.3',
    'CVE-2026-147263': '2.64',
}


def version(value):
    if isinstance(value, str) and re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,6}){1,3}', value):
        parts = tuple(map(int, value.split('.')))
        return parts + (0,) * (4 - len(parts))
    return None


def assess_copy(slug, cve, floor, plugin):
    installed = version(plugin.get('version'))
    if installed is None or (slug == 'privatecontent-pro' and installed < version('7.0')):
        return 'UNKNOWN'
    if installed >= version(floor):
        return 'AT_OR_ABOVE'
    if cve in AFFECTED_THROUGH and installed > version(AFFECTED_THROUGH[cve]):
        return 'UNKNOWN'
    return 'UPDATE'


def audit(data):
    sites = data['sites']
    if not isinstance(sites, list) or not sites:
        raise ValueError
    seen = set()
    for site in sites:
        site_id, plugins = site['site'], site['plugins']
        if not isinstance(site_id, str) or not site_id.strip() or site_id in seen:
            raise ValueError
        seen.add(site_id)
        if not isinstance(plugins, list) or any(
                not isinstance(p, dict) or not isinstance(p.get('name'), str)
                or not re.fullmatch(r'[a-z0-9_-]+', p['name']) for p in plugins):
            raise ValueError
        identified = []
        unresolved = False
        for plugin in plugins:
            name = plugin['name']
            original = plugin.get('original_slug', name if name in SLUGS else None)
            if (not isinstance(original, str) or not re.fullmatch(r'[a-z0-9_-]+', original)
                    or (name in SLUGS and name != original)):
                unresolved = True
                continue
            identified.append((original, plugin))
        for slug, cve, floor in RULES:
            copies = [
                dict(name=p['name'], status=p.get('status'), version=p.get('version'),
                     result=assess_copy(slug, cve, floor, p))
                for original, p in identified if original == slug
            ]
            result = 'UNKNOWN'
            if any(p['result'] == 'UPDATE' for p in copies):
                result = 'UPDATE'
            elif len(copies) == 1 and not unresolved:
                result = copies[0]['result']
            elif not copies and not unresolved and site.get('complete') is True:
                result = 'ABSENT'
            yield dict(site=site_id, plugin=slug, cve=cve, minimum=floor,
                       result=result, copies=copies)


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
