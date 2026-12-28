import copy
import json
import unittest
from datetime import timedelta
from pathlib import Path

import journal as j


HERE = Path(__file__).parent
CITY = ('geocables', 'local:ru:2026-12-27:saint-petersburg:13:14')
ROUTE = ('geocables', 'local:ru:2026-12-27:reroute:hurricane-electric:11:07')
PANEL = ('cloudflare', 'v17wnpxzsg3p')
OLD_PANEL = ('cloudflare', '51k7cxbjprwx')


def daily(day):
    return 'geocables', f'local:ru:2026-12-{day}:city-measurements'


def load(day):
    path = HERE / f'fixtures/2026-12-{day}.json'
    return json.loads(path.read_text(encoding='utf8'))


def index(bundle):
    return {j.key(row): row for row in j.validate(bundle)}


class Journal28(unittest.TestCase):
    def setUp(self):
        self.bundle = load(28)
        self.rows = index(self.bundle)
        self.delta = j.compare_snapshots(load(27), self.bundle)

    def test_exact_delta(self):
        self.assertCountEqual(self.delta['new'], [PANEL, CITY, ROUTE, daily(27)])
        self.assertEqual(self.delta['updated'], [daily(24), daily(25), daily(26)])
        self.assertFalse(self.delta['unchanged'])
        self.assertEqual(len(self.delta['not_reobserved']), 4)
        self.assertIn(OLD_PANEL, self.delta['not_reobserved'])
        for day in (17, 19, 20, 21, 22, 23, 26, 27):
            self.assertTrue(set(self.delta['new']).isdisjoint(index(load(day))))

    def test_same_dashboard_title_different_incidents(self):
        before = index(load(27))[OLD_PANEL]
        after = self.rows[PANEL]
        self.assertEqual(before['scope'].split('.')[0], after['scope'].split('.')[0])
        for row, minutes in [(before, 34), (after, 73)]:
            self.assertEqual(row['identity_kind'], 'upstream')
            self.assertEqual(row['source_urls'], ['https://www.cloudflarestatus.com/incidents/' + row['id']])
            self.assertEqual(row['status'], 'RESOLVED')
            self.assertIn('data plane unaffected', row['scope'])
            times = row['times']
            self.assertEqual(j.moment(times['closed_at']) - j.moment(times['published_at']),
                             timedelta(minutes=minutes))
            self.assertFalse(any(k.startswith('impact_') for k in times))
        self.assertEqual(after['times']['published_at'], '2026-12-27T21:22Z')
        self.assertEqual(after['times']['closed_at'], '2026-12-27T22:35Z')
        self.assertEqual(j.confirmed_impact_records(self.bundle), [after])

    def test_city_and_route_are_distinct_observations(self):
        self.assertIn('13:14–14:14 UTC', self.rows[CITY]['scope'])
        self.assertIn('11:07–15:07', self.rows[ROUTE]['scope'])
        self.assertIn('13% → 2%', self.rows[ROUTE]['scope'])
        self.assertIsNone(self.rows[ROUTE]['source_timezone'])
        for key in (CITY, ROUTE):
            row = self.rows[key]
            self.assertEqual((row['status'], row['impact']), ('OBSERVED', 'unknown'))
            self.assertEqual(row['evidence'], 'measurement')
            self.assertFalse(row['times'])
            self.assertNotIn('metrics', row)
            with self.assertRaises(ValueError):
                j.validate_record(dict(row, impact='confirmed'))

    def test_daily_history_including_missing_values(self):
        fields = ('latency_city_count', 'traceroute_city_count', 'unresponsive_city_count')
        for date, expected in [
            (26, [(10, 6, None), (3, 4, 1)]),
            (27, [(11, 6, None), (3, 4, 2), (3, 5, 1)]),
            (28, [(11, 5, None), (3, 3, 1), (3, 4, None), (6, 6, 2)]),
        ]:
            rows = index(load(date))
            for day, counts in enumerate(expected, start=24):
                self.assertEqual(tuple(rows[daily(day)]['metrics'][k] for k in fields), counts)

    def test_correction_under_original_id(self):
        later = copy.deepcopy(self.bundle)
        later['checked_on'] = '2026-12-29'
        for row in later['records']:
            row['checked_at'] = '2026-12-29T04:00Z'
        self.assertEqual(len(j.compare_snapshots(self.bundle, later)['unchanged']), 7)
        route = index(later)[ROUTE]
        route['scope'] = route['scope'].replace('2%', '3%')
        self.assertEqual(j.compare_snapshots(self.bundle, later)['updated'], [ROUTE])
        later['records'].append(self.rows[ROUTE])
        with self.assertRaisesRegex(ValueError, 'duplicate event'):
            j.validate(later)

    def test_cited_sources(self):
        for row in self.rows.values():
            doc = (HERE.parents[1] / row['document']).read_text(encoding='utf8')
            for url in row['source_urls']:
                self.assertIn(url, doc)
