import json
import unittest
from pathlib import Path

from inventory import RULES, audit
from evidence import failures


def load(name):
    return json.loads(Path(__file__).with_name(name + '.json').read_text(encoding='utf8'))


class Regression(unittest.TestCase):
    def test_scopes(self):
        self.assertEqual([r['result'] for r in audit(load('fixtures'))],
                         ['UPDATE', 'AT_OR_ABOVE', 'UNKNOWN', 'UNKNOWN', 'UNKNOWN', 'AT_OR_ABOVE'])

    def test_versions(self):
        for slug, old, fixed, later in (
            ('smart-admin-assistant', '2.4.5', '2.4.6', '2.4.10'),
            ('wc-vendors', '2.7.4.1', '2.7.4.2', '2.7.4.10'),
            ('wp-travel', '12.2.2', '12.2.3', '12.2.10'),
        ):
            self.assertEqual(RULES[slug][1], fixed)
            for value, expected in [(old, 'UPDATE'), (fixed, 'AT_OR_ABOVE'),
                                    (later, 'AT_OR_ABOVE'), (None, 'UNKNOWN'),
                                    (fixed + '-rc1', 'UNKNOWN'), ('2.x', 'UNKNOWN')]:
                with self.subTest(slug=slug, value=value):
                    site = dict(site='test', plugins=[dict(name=slug, version=value)])
                    row = next(r for r in audit(dict(sites=[site])) if r['plugin'] == slug)
                    self.assertEqual(row['result'], expected)

    def test_absence_and_duplicates(self):
        site = load('fixtures')['sites'][0]
        site['plugins'] = [site['plugins'][1]] * 2
        self.assertEqual([r['result'] for r in audit(dict(sites=[site]))],
                         ['ABSENT', 'UNKNOWN', 'ABSENT'])
        with self.assertRaises(ValueError):
            list(audit(dict(sites=[site, site])))

    def test_controls(self):
        self.assertEqual(list(failures(load('evidence'))), [])
        for slug in RULES:
            for key in load('evidence')[slug]:
                with self.subTest(slug=slug, key=key):
                    report = load('evidence')
                    del report[slug][key]
                    self.assertEqual(list(failures(report)), [slug + '/' + key])

    def test_security_regressions(self):
        for slug, key, value in [('wp-travel', 'other_user', [403, 'sample-booking']),
                                 ('wc-vendors', 'html_text', 'Market & <sample>'),
                                 ('smart-admin-assistant', 'missing_nonce', [403, 'changed'])]:
            report = load('evidence')
            report[slug][key] = value
            self.assertEqual(list(failures(report)), [slug + '/' + key])

    def test_seo_regressions(self):
        for route in ('home', 'vendor', 'trip'):
            for key, value in dict(status=500, robots='noindex', sitemap=False,
                                   canonical='/', private_data=True, h1='', title='Other',
                                   links=[], schema=[]).items():
                with self.subTest(route=route, key=key):
                    report = load('evidence')
                    report[route]['after'][key] = value
                    self.assertEqual(list(failures(report)), [route + '/' + key])

    def test_inventory_exit_codes(self):
        import contextlib
        import io
        import tempfile
        from inventory import main

        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            path = Path(folder) / 'inventory.json'
            self.assertEqual(main(path), 2)
            self.assertEqual(main(Path(__file__).with_name('fixtures.json')), 1)
            site = dict(site='sample', plugins=[dict(name=k, version=v[1]) for k, v in RULES.items()])
            for complete, code in [(True, 0), (False, 1)]:
                path.write_text(json.dumps(dict(sites=[dict(site, complete=complete)])))
                self.assertEqual(main(path), code)

    def test_documented_floors(self):
        doc = Path(__file__).resolve().parents[2] / 'docs/cookbook/wordpress/plugin-security-2026-12.md'
        lines = doc.read_text(encoding='utf8').splitlines()
        for slug, (cve, floor) in RULES.items():
            matching = [line for line in lines if f'/plugins/{slug}/' in line]
            self.assertEqual(len(matching), 1)
            self.assertIn(cve, matching[0])
            self.assertIn(f'| {floor} ', matching[0])

    def test_renamed_plugin(self):
        item = dict(name='shop-tools', version='2.7.4.1', status='inactive')
        site = dict(site='test', complete=True, plugins=[item])

        def results():
            return [r['result'] for r in audit(dict(sites=[site]))]

        self.assertEqual(results(), ['UNKNOWN'] * 3)
        item['original_slug'] = 'wc-vendors'
        self.assertEqual(results(), ['ABSENT', 'UPDATE', 'ABSENT'])
        site['plugins'].append(dict(name='wc-vendors', version='2.7.4.2'))
        self.assertEqual(results()[1], 'UNKNOWN')
        item['original_slug'] = 'another-plugin'
        self.assertEqual(results()[1], 'AT_OR_ABOVE')
        item['original_slug'] = None
        self.assertEqual(results()[1], 'UNKNOWN')
