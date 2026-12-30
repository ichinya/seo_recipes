import json
import unittest
from pathlib import Path

from inventory import RULES, SLUGS, audit
from evidence import PUBLIC_ROUTES, failures


def load(name):
    return json.loads(Path(__file__).with_name(name + '.json').read_text(encoding='utf8'))


class Regression(unittest.TestCase):
    def test_scopes(self):
        rows = list(audit(load('fixtures')))
        self.assertEqual(len(rows), 18)
        self.assertEqual(len({(r['site'], r['plugin'], r['cve']) for r in rows}), 18)
        for site, results in (
            ('shop.test', ['UPDATE', 'AT_OR_ABOVE', 'UNKNOWN', 'UPDATE', 'UPDATE',
                           'AT_OR_ABOVE', 'UPDATE', 'UPDATE', 'AT_OR_ABOVE']),
            ('travel.test', ['UNKNOWN', 'UNKNOWN'] + ['AT_OR_ABOVE'] * 6 + ['UNKNOWN']),
        ):
            self.assertEqual([r['result'] for r in rows if r['site'] == site], results)

    def test_versions(self):
        for slug, number, old, fixed, later in (
            ('privatecontent-free', '84255', '1.5.9', '1.6.0', '1.6.1'),
            ('privatecontent-pro', '84255', '9.10.9', '9.11.0', '9.12.0'),
            ('smart-admin-assistant', '159325', '2.4.5', '2.4.6', '2.4.10'),
            ('wc-vendors', '159307', '2.7.4.1', '2.7.4.2', '2.7.4.10'),
            ('wp-travel', '159303', '12.2.2', '12.2.3', '12.2.10'),
            ('asgaros-forum', '159679', '3.6.2', '3.6.3', '3.6.10'),
            ('defender-security', '159672', '6.5.0', '6.5.0.1', '6.5.0.10'),
            ('translatepress-multilingual', '158525', '3.4.3', '3.4.4', '3.4.10'),
            ('translatepress-multilingual', '158768', '3.4.4', '3.4.5', '3.4.10'),
        ):
            cve = 'CVE-2026-' + number
            self.assertIn((slug, cve, fixed), RULES)
            for value, expected in [(old, 'UPDATE'), (fixed, 'AT_OR_ABOVE'),
                                    (later, 'AT_OR_ABOVE'), (None, 'UNKNOWN'),
                                    (fixed + '-rc1', 'UNKNOWN'), ('2.x', 'UNKNOWN')]:
                with self.subTest(cve=cve, value=value):
                    site = dict(site='test', plugins=[dict(name=slug, version=value)])
                    row = next(r for r in audit(dict(sites=[site])) if r['cve'] == cve and r['plugin'] == slug)
                    self.assertEqual(row['result'], expected)

    def test_translatepress_same_version_two_decisions(self):
        rows = [r for r in audit(load('fixtures')) if r['site'] == 'shop.test'
                and r['plugin'] == 'translatepress-multilingual']
        self.assertEqual({r['cve']: r['result'] for r in rows},
                         {'CVE-2026-158525': 'AT_OR_ABOVE', 'CVE-2026-158768': 'UPDATE'})

    def test_absence_and_duplicates(self):
        site = load('fixtures')['sites'][0]
        site['plugins'] = [site['plugins'][1]] * 2
        self.assertEqual([r['result'] for r in audit(dict(sites=[site]))],
                         ['ABSENT', 'UNKNOWN'] + ['ABSENT'] * (len(RULES) - 2))
        with self.assertRaises(ValueError):
            list(audit(dict(sites=[site, site])))

    def test_controls(self):
        self.assertEqual(list(failures(load('evidence'))), [])
        for slug in SLUGS:
            for key in load('evidence')[slug]:
                with self.subTest(slug=slug, key=key):
                    report = load('evidence')
                    del report[slug][key]
                    self.assertEqual(list(failures(report)), [slug + '/' + key])

    def test_security_regressions(self):
        for slug, key, value in [('wp-travel', 'other_user', [403, 'sample-booking']),
                                 ('wc-vendors', 'html_text', 'Market & <sample>'),
                                 ('smart-admin-assistant', 'missing_nonce', [403, 'changed']),
                                 ('asgaros-forum', 'invalid_nonce', [403, 'changed']),
                                 ('defender-security', 'other_profile_2fa', [200, 'changed']),
                                 ('defender-security', 'verified_login', 'denied'),
                                 ('translatepress-multilingual', 'missing_nonce', [200, 'changed']),
                                 ('translatepress-multilingual', 'saved_html_text', 'Trip & <sample>')]:
            report = load('evidence')
            report[slug][key] = value
            self.assertEqual(list(failures(report)), [slug + '/' + key])

    def test_seo_regressions(self):
        for route in PUBLIC_ROUTES:
            for key, value in dict(status=500, robots='noindex', sitemap=False,
                                   canonical='/', private_data=True, h1='', title='Other',
                                   links=[], schema=[]).items():
                with self.subTest(route=route, key=key):
                    report = load('evidence')
                    report[route]['after'][key] = value
                    self.assertEqual(list(failures(report)), [route + '/' + key])

    def test_hreflang_and_language(self):
        for route in ('trip', 'en/trip'):
            for phase in ('before', 'after'):
                for key, value in [('lang', 'de'), ('hreflang', {'en': 'https://shop.test/trip/'})]:
                    report = load('evidence')
                    report[route][phase][key] = value
                    self.assertEqual(list(failures(report)), [route + '/' + key])

    def test_private_routes(self):
        for route in ('login', 'forum/private'):
            for key, value in dict(status=500, robots='index,follow', sitemap=True, private_data=True).items():
                report = load('evidence')
                report[route]['after'][key] = value
                self.assertEqual(list(failures(report)), [route + '/' + key])
            report = load('evidence')
            del report[route]['after']
            self.assertEqual(list(failures(report)), [route])

    def test_inventory_exit_codes(self):
        import contextlib
        import io
        import tempfile
        from inventory import main

        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            path = Path(folder) / 'inventory.json'
            self.assertEqual(main(path), 2)
            self.assertEqual(main(Path(__file__).with_name('fixtures.json')), 1)
            versions = {slug: floor for slug, _, floor in RULES}
            site = dict(site='sample', plugins=[dict(name=k, version=v) for k, v in versions.items()])
            for complete, code in [(True, 0), (False, 1)]:
                path.write_text(json.dumps(dict(sites=[dict(site, complete=complete)])))
                self.assertEqual(main(path), code)

    def test_documented_floors(self):
        doc = Path(__file__).resolve().parents[2] / 'docs/cookbook/wordpress/plugin-security-2026-12.md'
        lines = doc.read_text(encoding='utf8').splitlines()
        for slug, cve, floor in RULES:
            matching = [line for line in lines if (f'/plugins/{slug}/' in line or f'`{slug}`' in line) and cve in line]
            self.assertEqual(len(matching), 1)
            self.assertIn(cve, matching[0])
            self.assertIn(f'| {floor} ', matching[0])

    def test_renamed_plugin(self):
        item = dict(name='shop-tools', version='2.7.4.1', status='inactive')
        site = dict(site='test', complete=True, plugins=[item])

        def results():
            return [r['result'] for r in audit(dict(sites=[site]))]

        self.assertEqual(results(), ['UNKNOWN'] * len(RULES))
        item['original_slug'] = 'wc-vendors'
        self.assertEqual(results(), ['ABSENT', 'UPDATE'] + ['ABSENT'] * (len(RULES) - 2))
        site['plugins'].append(dict(name='wc-vendors', version='2.7.4.2'))
        self.assertEqual(results()[1], 'UNKNOWN')
        item['original_slug'] = 'another-plugin'
        self.assertEqual(results()[1], 'AT_OR_ABOVE')
        item['original_slug'] = None
        self.assertEqual(results()[1], 'UNKNOWN')

    def test_commercial_range_and_unknown_edition(self):
        for name, value, expected in [('privatecontent-pro', '6.9.9', 'UNKNOWN'),
                                      ('privatecontent-pro', '7.0', 'UPDATE'),
                                      ('privatecontent', '9.11.0', 'UNKNOWN')]:
            site = dict(site='sample', complete=True, plugins=[dict(name=name, version=value)])
            row = next(r for r in audit(dict(sites=[site])) if r['plugin'] == 'privatecontent-pro')
            self.assertEqual(row['result'], expected)

    def test_session_binding_and_guest_cache(self):
        for slug in ('privatecontent-free', 'privatecontent-pro'):
            for key, value in [('wrong_subject', [403, 'member-b']),
                               ('valid_member', [200, 'member-b']),
                               ('owner_page', [403, 'redacted']),
                               ('revoked_session', [200, 'member-a']),
                               ('guest_after_member', [403, 'private-content'])]:
                report = load('evidence')
                report[slug][key] = value
                self.assertEqual(list(failures(report)), [slug + '/' + key])

    def test_guest_baseline_requires_complete_typed_observations(self):
        for edition in ('privatecontent-free', 'privatecontent-pro'):
            route = edition + '/members/account'
            report = load('evidence')
            before = report[route]['before']
            report[route]['before'] = {}
            self.assertEqual(set(failures(report)), {f'{route}/before/{key}' for key in before})
            for key in before:
                with self.subTest(edition=edition, key=key):
                    partial = before.copy()
                    del partial[key]
                    report[route]['before'] = partial
                    self.assertEqual(list(failures(report)), [f'{route}/before/{key}'])
                    partial[key] = None
                    self.assertEqual(list(failures(report)), [f'{route}/before/{key}'])

    def test_guest_observations_per_edition(self):
        for edition in ('privatecontent-free', 'privatecontent-pro'):
            route = edition + '/members/account'
            report = load('evidence')
            del report[route]
            self.assertEqual(list(failures(report)), [route])
            for key, value in dict(status=200, robots='index', sitemap=True, private_data=True,
                                   cache_control='public', set_auth_cookie=True).items():
                report = load('evidence')
                report[route]['before'][key] = value
                self.assertEqual(list(failures(report)), [])
                report[route]['after'][key] = value
                self.assertEqual(list(failures(report)), [route + '/' + key])
