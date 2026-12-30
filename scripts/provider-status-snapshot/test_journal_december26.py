import copy
import json
import unittest
from pathlib import Path

import journal as j

HERE = Path(__file__).parent


def load(day):
    return json.loads((HERE / f'fixtures/2026-12-{day}.json').read_text(encoding='utf8'))


class Journal26(unittest.TestCase):
    def setUp(self):
        self.bundle = load(26)
        self.rows = {r['id']: r for r in j.validate(self.bundle)}
        self.next = copy.deepcopy(self.bundle)
        self.next['checked_on'] = '2026-12-27'
        for record in self.next['records']:
            record['checked_at'] = '2026-12-27T06:00Z'

    def test_selected_identities(self):
        self.assertEqual(len(self.rows), 6)
        for day in (17, 19, 20, 21, 22, 23):
            delta = j.compare_snapshots(load(day), self.bundle)
            self.assertEqual(len(delta['new']), 6)
            self.assertEqual(len(delta['not_reobserved']), len(load(day)['records']))

    def test_separate_timeweb_evidence(self):
        incident = self.rows['local:managed-actions:2026-12-24:21:18']
        self.assertEqual(incident['status'], 'UNRESOLVED')
        self.assertIsNone(incident['times']['closed_at'])
        self.assertEqual(j.moment(incident['times']['published_at']).hour, 18)
        panel = self.rows['local:component-snapshot:2026-12-26']
        self.assertEqual(panel['evidence'], 'provider_snapshot')
        self.assertNotIn(panel, j.confirmed_impact_records(self.bundle))

    def test_cloudflare_closures(self):
        for key, end in [('dhbos9v47xo3','10:04'), ('hv3mif375if3','02:36')]:
            row = self.rows[key]
            self.assertEqual(row['times']['closed_at'], f'2026-12-24T{end}Z')
            self.assertEqual(row['status'], 'RESOLVED')
            self.assertTrue(row['source_urls'][0].endswith('/' + key))

    def test_retrieval_only(self):
        self.assertEqual(len(j.compare_snapshots(self.bundle, self.next)['unchanged']), 6)

    def test_later_revision_retains_identity(self):
        for day, expected in [(24,(10,6,None)), (25,(3,4,1))]:
            key = f'local:ru:2026-12-{day}:city-measurements'
            fields = ('latency_city_count','traceroute_city_count','unresponsive_city_count')
            self.assertEqual(tuple(self.rows[key]['metrics'][k] for k in fields), expected)
            revised = copy.deepcopy(self.next)
            next(r for r in revised['records'] if r['id']==key)['metrics'][fields[0]] += 1
            delta = j.compare_snapshots(self.bundle, revised)
            self.assertEqual(delta['updated'], [('geocables',key)])
            self.assertFalse(delta['new'])

    def test_duplicate_even_after_scope_change(self):
        self.bundle['records'].append(dict(self.rows['dhbos9v47xo3'], scope='new wording'))
        with self.assertRaisesRegex(ValueError, 'duplicate event'):
            j.validate(self.bundle)

    def test_source_links(self):
        for r in self.rows.values():
            doc = (HERE.parents[1] / r['document']).read_text(encoding='utf8')
            for url in r['source_urls']:
                self.assertIn(url, doc)
