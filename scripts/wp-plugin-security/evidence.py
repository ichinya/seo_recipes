"""Compare redacted staging observations against the agreed controls."""
import html
import json
import sys
from pathlib import Path

PUBLIC_ROUTES = ('home', 'vendor', 'trip', 'forum', 'en/trip')
LANGUAGES = {'ru': 'https://shop.test/trip/', 'en': 'https://shop.test/en/trip/'}


def verify_page(report, route, required, stable=(), *, after_only=False):
    page = report.get(route)
    if not isinstance(page, dict) or not all(isinstance(page.get(k), dict) for k in ('before', 'after')):
        yield route
        return
    before, after = page['before'], page['after']
    observations = (after,) if after_only else (before, after)
    for key, value in required.items():
        if after_only and type(before.get(key)) is not type(value):
            yield f'{route}/before/{key}'
        if any(type(p.get(key)) is not type(value) or p[key] != value for p in observations):
            yield f'{route}/{key}'
    for key in stable:
        if not before.get(key) or before[key] != after.get(key):
            yield f'{route}/{key}'


def failures(report):
    protected_change = {
        'missing_nonce': [403, 'unchanged'],
        'invalid_nonce': [403, 'unchanged'],
        'missing_capability': [403, 'unchanged'],
        'authorized': [200, 'changed'],
    }
    membership = {
        'missing_proof': [403, 'no-session'],
        'invalid_proof': [403, 'no-session'],
        'expired_proof': [403, 'no-session'],
        'wrong_subject': [403, 'no-session'],
        'valid_member': [200, 'member-a'],
        'owner_page': [200, 'member-a-content'],
        'revoked_session': [403, 'no-session'],
        'guest_after_member': [403, 'redacted'],
        'other_member': [403, 'redacted'],
    }
    expected = {
        'privatecontent-free': membership,
        'privatecontent-pro': membership,
        'smart-admin-assistant': protected_change,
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
        'asgaros-forum': protected_change,
        'defender-security': {
            'guest_2fa': [403, 'unchanged'],
            'other_profile_2fa': [403, 'unchanged'],
            'own_profile_2fa': [200, 'changed'],
            'rejected_login': 'denied',
            'verified_login': 'allowed',
        },
        'translatepress-multilingual': {
            **protected_change,
            'saved_html_text': html.escape('Trip & <sample>'),
            'visible_text': 'Trip & <sample>',
            'extra_nodes': 0,
        },
    }
    for slug, controls in expected.items():
        for key, value in controls.items():
            actual = report.get(slug, {}).get(key)
            if type(actual) is not type(value) or actual != value:
                yield f'{slug}/{key}'
    for route in PUBLIC_ROUTES:
        required = dict(status=200, robots='index,follow', sitemap=True,
                        canonical='https://shop.test/' + ('' if route == 'home' else route + '/'),
                        private_data=False)
        if route in ('trip', 'en/trip'):
            required.update(lang='ru' if route == 'trip' else 'en', hreflang=LANGUAGES)
        yield from verify_page(report, route, required, ('title', 'h1', 'links', 'schema'))
    for edition in ('privatecontent-free', 'privatecontent-pro'):
        yield from verify_page(report, edition + '/members/account', dict(
            status=403, robots='noindex', sitemap=False, private_data=False,
            cache_control='private, no-store', set_auth_cookie=False), after_only=True)
    for route, status in (('forum/private', 403), ('login', 200)):
        yield from verify_page(report, route, dict(status=status, robots='noindex',
                                                   sitemap=False, private_data=False))


if __name__ == '__main__':
    try:
        problems = list(failures(json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))))
    except (AttributeError, OSError, IndexError, ValueError, TypeError):
        sys.exit(2)
    print(json.dumps(problems))
    sys.exit(int(bool(problems)))
