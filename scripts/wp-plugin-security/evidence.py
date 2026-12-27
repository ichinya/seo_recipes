"""Compare redacted staging observations against the agreed controls."""
import html
import json
import sys
from pathlib import Path


def failures(report):
    expected = {
        'smart-admin-assistant': {
            'missing_nonce': [403, 'unchanged'],
            'invalid_nonce': [403, 'unchanged'],
            'missing_capability': [403, 'unchanged'],
            'authorized': [200, 'changed'],
        },
        'wc-vendors': {
            'html_text': html.escape('Market & <sample>'),
            'visible_text': 'Market & <sample>',
            'extra_nodes': 0,
        },
        'wp-travel': {
            'guest': [403, 'redacted'],
            'other_user': [403, 'redacted'],
            'owner': [200, 'sample-booking'],
        },
    }
    for slug, controls in expected.items():
        for key, value in controls.items():
            actual = report.get(slug, {}).get(key)
            if type(actual) is not type(value) or actual != value:
                yield f'{slug}/{key}'
    for route in ('home', 'vendor', 'trip'):
        page = report.get(route, {})
        before, after = page.get('before'), page.get('after')
        if not isinstance(before, dict) or not isinstance(after, dict):
            yield route
            continue
        required = dict(status=200, robots='index,follow', sitemap=True,
                        canonical='https://shop.test/' + ('' if route == 'home' else route + '/'),
                        private_data=False)
        for key, value in required.items():
            if any(type(p.get(key)) is not type(value) or p[key] != value for p in (before, after)):
                yield f'{route}/{key}'
        for key in ('title', 'h1', 'links', 'schema'):
            if not before.get(key) or before[key] != after.get(key):
                yield f'{route}/{key}'


if __name__ == '__main__':
    try:
        problems = list(failures(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))))
    except (AttributeError, OSError, IndexError, ValueError, TypeError):
        sys.exit(2)
    print(json.dumps(problems))
    sys.exit(int(bool(problems)))
