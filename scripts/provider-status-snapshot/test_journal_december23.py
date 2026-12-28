import copy
import json
import unittest
from pathlib import Path
import journal as j

HERE = Path(__file__).parent
def load(day):
    return json.loads((HERE / f'fixtures/2026-12-{day}.json').read_text())

class December23(unittest.TestCase):
    def setUp(self):
        self.current = load('23')
        self.rows = {r['id']: r for r in j.validate(self.current)}

    def test_dme_same_identity_completed(self):
        self.assertIn(('cloudflare', '5w6cvi8qzcbz'), j.compare_snapshots(load('22'), self.current)['updated'])
        self.assertEqual(self.rows['5w6cvi8qzcbz']['status'], 'COMPLETED')
        self.assertEqual(self.rows['5w6cvi8qzcbz']['impact'], 'possible')
        self.assertEqual(next(r for r in load('22')['records'] if r['id']=='5w6cvi8qzcbz')['status'], 'IN_PROGRESS')

    def test_firstvds_literal_clocks(self):
        rows = [r for r in self.rows.values() if r['provider']=='firstvds']
        self.assertEqual(len(rows), 2)
        for r in rows:
            self.assertIsNone(r['source_timezone'])
            self.assertEqual(r['times'], {})
            self.assertEqual(r['status'], 'RESOLVED')

    def test_london_monitoring_not_closed(self):
        r = self.rows['hbkppuwxmyjw']
        self.assertEqual(r['status'], 'MONITORING')
        self.assertIsNone(r['times']['closed_at'])

    def test_revisions_keep_daily_identity(self):
        for day, baseline, expected in [('17','21',(5,6,5)),('18','21',(7,3,None)),('19','21',(11,2,None)),('20','21',(7,2,2)),('21','22',(2,1,None))]:
            identifier = f'local:ru:2026-12-{day}:city-measurements'
            old = load(baseline)
            before = copy.deepcopy(old)
            delta = j.compare_snapshots(old,self.current)
            self.assertNotIn(('geocables',identifier),delta['new'])
            self.assertIn(("geocables",identifier),delta["unchanged" if day=="18" else "updated"])
            self.assertEqual(tuple(self.rows[identifier]['metrics'].values()),expected)
            self.assertEqual(old,before)

    def test_new_day_and_citylan_are_distinct_observations(self):
        self.assertEqual(len(self.rows),13)
        for identifier in ('local:ru:2026-12-22:citylan:06:30','local:ru:2026-12-22:city-measurements'):
            self.assertEqual(self.rows[identifier]['status'],'OBSERVED')
            self.assertEqual(self.rows[identifier]['impact'],'unknown')
            self.assertIn(('geocables',identifier),j.compare_snapshots(load('22'),self.current)['new'])

    def test_no_yesterday_duplicates(self):
        ids={r['id'] for r in load('22')['records']}
        self.assertEqual(ids & self.rows.keys(), {'5w6cvi8qzcbz','local:ru:2026-12-21:city-measurements'})
