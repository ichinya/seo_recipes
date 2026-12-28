import copy
import unittest
from test_journal_december26 import HERE, load
import journal as j


class Journal27(unittest.TestCase):
    def setUp(self):
        self.bundle = load(27)
        self.rows = {r['id']: r for r in j.validate(self.bundle)}

    def test_revision_keys(self):
        delta = j.compare_snapshots(load(26), self.bundle)
        keys = [f'local:ru:2026-12-{day}:city-measurements' for day in (24, 25, 26)]
        self.assertEqual(delta['updated'], [('geocables', k) for k in keys[:2]])
        self.assertIn(('geocables', keys[2]), delta['new'])
        self.assertEqual(len(delta['new']), 5)
        self.assertEqual(len(delta['not_reobserved']), 4)
        for key, values in zip(keys, [(11, 6, None), (3, 4, 2), (3, 5, 1)]):
            metrics = self.rows[key]['metrics']
            self.assertEqual(tuple(metrics[f'{k}_city_count'] for k in
                                   ('latency', 'traceroute', 'unresponsive')), values)

    def test_city_windows(self):
        for city, start, end in [('yekaterinburg', '19:50', '20:50'),
                                 ('bryansk', '15:27', '16:27')]:
            row = self.rows[f'local:ru:2026-12-26:{city}:{start}']
            self.assertIn(f'{start}–{end} UTC', row['scope'])
            self.assertEqual(row['status'], 'OBSERVED')
            self.assertFalse(row['times'])
            self.assertNotIn('metrics', row)

    def test_provider_boundaries(self):
        s = self.rows['418911']
        self.assertEqual(s['status'], 'UNRESOLVED')
        self.assertIsNone(s['times']['closed_at'])
        self.assertEqual(j.moment(s['times']['published_at']).hour, 10)
        cf = self.rows['51k7cxbjprwx']
        self.assertEqual(cf['times']['closed_at'], '2026-12-26T22:28Z')
        self.assertEqual(j.confirmed_impact_records(self.bundle), [cf])
        for r in (cf, s):
            self.assertTrue(r['source_urls'][0].endswith('/' + r['id']))
        for r in self.rows.values():
            self.assertIn(r['source_urls'][0], (HERE.parents[1] / r['document']).read_text(encoding='utf8'))

    def test_identity_survives_reclassification(self):
        for row in self.rows.values():
            with self.subTest(key=row['id']):
                bundle = copy.deepcopy(self.bundle)
                bundle['records'].append(dict(row, scope='revised'))
                with self.assertRaisesRegex(ValueError, 'duplicate event'):
                    j.validate(bundle)
