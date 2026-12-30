import json
import unittest
from hashlib import sha256
from pathlib import Path

from availability import evaluate


def sample():
    return json.loads(Path(__file__).with_name('synthetic.json').read_text(encoding='utf-8'))


class DomainAvailability(unittest.TestCase):
    def test_paused_recovery_with_same_object(self):
        report = sample()
        body = b'body{color:navy}'
        self.assertEqual(report['target']['sha256'], sha256(body).hexdigest())
        self.assertEqual(report['target']['bytes'], len(body))
        verdict = evaluate(report)
        self.assertEqual(verdict['zone'], 'PAUSED')
        self.assertEqual(verdict['delivery'], 'RECOVERED')
        self.assertTrue(verdict['passed'])

    def test_api_alone_does_not_confirm_delivery(self):
        for paused in (False, True):
            for count in (0, 1, 2, 3):
                with self.subTest(paused=paused, count=count):
                    report = sample()
                    report['zone']['paused'] = paused
                    report['probes'] = report['probes'][:count]
                    verdict = evaluate(report)
                    self.assertEqual(verdict['api'], 'READY')
                    self.assertEqual(verdict['probes'][:2], ['HTTP_522', 'HTTP_502'][:count])
                    self.assertFalse(verdict['passed'])

    def test_unpaused_baseline_without_prior_failure(self):
        report = sample()
        report['zone']['paused'] = False
        report['probes'] = report['probes'][2:]
        verdict = evaluate(report)
        self.assertEqual(verdict['zone'], 'UNPAUSED')
        self.assertEqual(verdict['delivery'], 'AVAILABLE')
        self.assertTrue(verdict['passed'])

    def test_health_does_not_override_identity_or_config(self):
        for section, key, value in [
            ('binding', 'bucket', 'wrong'), ('binding', 'zoneId', 'wrong'),
            ('binding', 'domain', 'wrong.example.com'), ('binding', 'account', 'another'),
            ('zone', 'account', {'id': 'wrong'}), ('zone', 'id', 'wrong'),
            ('zone', 'success', False), ('zone', 'status', 'pending'), ('zone', 'paused', None),
            ('binding', 'enabled', False), ('binding', 'success', False),
            ('binding', 'status', {'ownership': 'pending', 'ssl': 'active'}),
            ('binding', 'status', {'ownership': 'active', 'ssl': 'pending'}),
        ]:
            with self.subTest(section=section, key=key, value=value):
                report = sample()
                report[section][key] = value
                verdict = evaluate(report)
                self.assertEqual(verdict['delivery'], 'RECOVERED')
                self.assertFalse(verdict['passed'])

    def test_wrong_content_transport_or_probe_not_accepted(self):
        for key, value in [('head', 403), ('get', 404), ('get', 502), ('redirected', True),
                           ('url', 'https://other.example.com/site-v2.css'), ('dns', False),
                           ('tls', False), ('mime', 'text/html'), ('bytes', 0), ('sha256', '0' * 64)]:
            with self.subTest(key=key):
                report = sample()
                report['probes'][-1][key] = value
                self.assertFalse(evaluate(report)['passed'])

    def test_distinct_networks_current_after_last_failure(self):
        for key, value in [('network', 'NET-A '), ('utc', '2026-12-30T03:08:00Z')]:
            report = sample()
            report['probes'][-1][key] = value
            report['observed_at'] = '2026-12-30T03:08:00Z' if key == 'utc' else report['observed_at']
            self.assertFalse(evaluate(report)['passed'])
        report = sample()
        report['probes'].append(dict(report['probes'][0], utc=report['observed_at']))
        self.assertFalse(evaluate(report)['passed'])

    def test_replay_rejected(self):
        report = sample()
        report['probes'].append(report['probes'][-1])
        with self.assertRaises(ValueError):
            evaluate(report)

    def test_seo_controls(self):
        for key, value in [('canonical', '/'), ('asset', '/old.css'), ('status', 503),
                           ('indexable', False), ('rendered', False)]:
            with self.subTest(key=key):
                report = sample()
                report['page'][key] = value
                verdict = evaluate(report)
                self.assertEqual(verdict['delivery'], 'RECOVERED')
                self.assertFalse(verdict['seo'])
                self.assertFalse(verdict['passed'])

    def test_correct_canonical_cannot_replace_observed_page_url(self):
        for url in (None, 'https://www.example.com/other/', 'https://www.example.com/shop/?sort=price'):
            with self.subTest(url=url):
                report = sample()
                if url is None:
                    report['page'].pop('url', None)
                else:
                    report['page']['url'] = url
                self.assertEqual(report['page']['canonical'], report['target']['page'])
                verdict = evaluate(report)
                self.assertEqual(verdict['delivery'], 'RECOVERED')
                self.assertFalse(verdict['seo'])
                self.assertFalse(verdict['passed'])

    def test_equivalent_mime(self):
        report = sample()
        report['probes'][-1]['mime'] = 'Text/CSS'
        self.assertTrue(evaluate(report)['passed'])

    def test_fresh_page_after_error(self):
        for timestamp in (None, '2026-12-30T03:00:30Z', '2026-12-30T03:01:00Z',
                          '2026-12-30T03:04:01Z', '2026-12-30T03:03:30'):
            report = sample()
            report['page']['utc'] = timestamp
            verdict = evaluate(report)
            self.assertEqual(verdict['delivery'], 'RECOVERED')
            self.assertFalse(verdict['passed'])
        report = sample()
        report['probes'] = report['probes'][2:]
        report['page']['utc'] = '2026-12-30T02:58:59Z'
        self.assertFalse(evaluate(report)['seo'])
        del report['page']['utc']
        self.assertFalse(evaluate(report)['seo'])
