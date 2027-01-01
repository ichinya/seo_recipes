"""Year-boundary regression cases; source facts are editorial, not live checks."""
from copy import deepcopy
from datetime import timedelta, timezone
import json
from pathlib import Path
import subprocess
import sys
import unittest

import journal

HERE = Path(__file__).parent
REPO = HERE.parents[1]
GEO = 'geocables'
CF = 'cloudflare'
IONOS = 'ionos'
NET = 'netangels', 'local:tariff-adjustment:2026-12-21'
CLOUD = 'cloudru', 'local:evolution-free-tier:2026-12-31:expiry'
PG = IONOS, 'mhqy2qxhjvp9'
MARIA = IONOS, 'brxpsz9cgj32'
LAX = CF, '732ayrtvyk6x'
SEA = CF, 'h5bbyki98fpt'


def read(day):
    return json.loads((HERE / 'fixtures' / (day + '.json')).read_text(encoding='utf8'))


def daily(day):
    return GEO, 'local:ru:' + day + ':city-measurements'


class January01(unittest.TestCase):
    def setUp(self):
        self.current = read('2027-01-01')
        self.previous = read('2026-12-31')
        self.rows = {journal.key(row): row for row in journal.validate(self.current)}

    def test_calendar_rollover_preserves_source_identities(self):
        delta = journal.compare_snapshots(self.previous, self.current)
        fresh = {PG, MARIA, NET, CLOUD, LAX, SEA,
                 daily('2026-12-31'), daily('2027-01-01')}
        self.assertEqual(set(delta['new']), fresh)
        self.assertEqual(len(delta['updated']), 10)
        self.assertEqual(delta['unchanged'],
                         [daily('2026-12-19'), daily('2026-12-24'), daily('2026-12-27')])
        self.assertEqual(len(delta['not_reobserved']), 11)
        self.assertIn((CF, '0cff0oosv7m5'), delta['not_reobserved'])
        self.assertIn((GEO, '2026122801'), delta['not_reobserved'])
        self.assertEqual(journal.confirmed_impact_records(self.current), [])

    def test_january_partial_day_retains_unknown_metrics(self):
        row = self.rows[daily('2027-01-01')]
        self.assertEqual(row['metrics'], {'latency_city_count': None,
                                         'traceroute_city_count': 1,
                                         'unresponsive_city_count': None})
        self.assertEqual((row['kind'], row['status'], row['impact']),
                         ('observation', 'OBSERVED', 'unknown'))
        self.assertEqual(row['times'], {})
        self.assertIsNone(row['source_updated_at'])
        with self.assertRaisesRegex(ValueError, 'observations'):
            journal.validate_record(dict(row, impact='confirmed'))

    def test_revisions_update_existing_days_without_mutating_history(self):
        before = deepcopy(self.previous)
        rows_before = {journal.key(row): row for row in journal.validate(self.previous)}
        for day in range(18, 31):
            identity = daily(f'2026-12-{day}')
            row, old = self.rows[identity], rows_before[identity]
            self.assertEqual(row, dict(old, checked_at=row['checked_at'], metrics=row['metrics']))
        self.assertEqual(rows_before[daily('2026-12-18')]['metrics']['unresponsive_city_count'], 1)
        self.assertIsNone(self.rows[daily('2026-12-18')]['metrics']['unresponsive_city_count'])
        journal.compare_snapshots(self.previous, self.current)
        self.assertEqual(self.previous, before)

    def test_city_categories_are_not_summed_as_outages(self):
        row = self.rows[daily('2026-12-31')]
        self.assertEqual((row['metrics']['latency_city_count'], row['metrics']['traceroute_city_count']), (3, 3))
        self.assertIsNone(row['metrics']['unresponsive_city_count'])
        bad = deepcopy(row)
        bad['metrics']['total_outages'] = 6
        with self.assertRaisesRegex(ValueError, 'unsupported metrics'):
            journal.validate_record(bad)

    def test_ionos_closure_does_not_create_per_cluster_impact(self):
        for identity, end in [(PG, '07:01'), (MARIA, '07:00')]:
            row = self.rows[identity]
            self.assertEqual((row['kind'], row['status'], row['impact']),
                             ('maintenance', 'COMPLETED', 'possible'))
            self.assertEqual(row['times']['closed_at'], '2026-12-31T' + end + 'Z')
            self.assertEqual(row['times']['published_at'], '2026-12-08T07:33Z')
            self.assertFalse({'impact_started_at', 'impact_ended_at'} & row['times'].keys())
            bad = deepcopy(row)
            bad['times']['impact_started_at'] = '2026-12-31T06:00Z'
            bad['times']['impact_ended_at'] = row['times']['closed_at']
            bad['impact_start_precision'] = 'exact'
            with self.assertRaisesRegex(ValueError, 'unconfirmed impact'):
                journal.validate_record(bad)

    def test_maintenance_closure_requires_observation_not_elapsed_time(self):
        for identity, hours in [(LAX, 6), (SEA, 5)]:
            row = self.rows[identity]
            times = row['times']
            self.assertEqual((row['status'], row['impact']), ('COMPLETED', 'possible'))
            self.assertEqual(journal.moment(times['scheduled_end']) - journal.moment(times['scheduled_start']),
                             timedelta(hours=hours))
            self.assertEqual(times['closed_at'], row['source_updated_at'])
            bad = deepcopy(row)
            del bad['times']['closed_at']
            with self.assertRaisesRegex(ValueError, 'closure requires'):
                journal.validate_record(bad)
        self.assertIn('11:29 UTC', self.rows[SEA]['note'])
        self.assertEqual(self.rows[SEA]['times']['scheduled_start'], '2026-12-31T08:00Z')

    def test_tariff_effective_day_does_not_make_another_event(self):
        row = self.rows[NET]
        self.assertEqual((row['kind'], row['status'], row['effective_on']),
                         ('change', 'ANNOUNCED', '2027-01-01'))
        self.assertIsNone(row['source_timezone'])
        self.assertTrue(all(value is None for value in row['times'].values()))
        delta = journal.compare_snapshots(read('2026-12-22'), self.current)
        self.assertIn(NET, delta['updated'])
        self.assertNotIn(NET, delta['new'])
        self.assertNotIn('source_document', row)  # Today's check did not reacquire the PDF.
        duplicate = dict(row, provider_status='Effective')
        with self.assertRaisesRegex(ValueError, 'duplicate event'):
            journal.validate(dict(self.current, records=[row, duplicate]))

    def test_promotion_end_keeps_source_date_and_billing_unknown(self):
        row = self.rows[CLOUD]
        self.assertEqual((row['kind'], row['status'], row['impact']), ('change', 'ANNOUNCED', 'unknown'))
        self.assertEqual(row['effective_on'], '2026-12-31')
        self.assertNotIn('announced_on', row)  # Order edition is not a verified publication date.
        self.assertEqual(row['times'], {})
        local = journal.moment('2026-12-31T23:59+03:00').astimezone(timezone(timedelta(hours=5)))
        self.assertEqual(local.isoformat(), '2027-01-01T01:59:00+05:00')
        with self.assertRaisesRegex(ValueError, 'impact assessment'):
            journal.validate_record(dict(row, impact='confirmed'))

    def test_all_references_and_documents_are_traceable(self):
        self.assertEqual(len(self.rows), 21)
        for identity, row in self.rows.items():
            doc = (REPO / row['document']).read_text(encoding='utf8')
            for source in row['source_urls']:
                self.assertIn(source, doc)
            self.assertEqual(journal.moment(row['checked_at']).date().isoformat(), '2027-01-01')
            if identity[0] in {IONOS, CF}:
                self.assertTrue(row['source_urls'][0].endswith('/' + identity[1]))

    def test_cli_cross_year_comparison(self):
        result = subprocess.run([sys.executable, '-B', str(HERE / 'journal.py'),
                                 str(HERE / 'fixtures/2027-01-01.json'), '--previous',
                                 str(HERE / 'fixtures/2026-12-31.json')], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('new=8, updated=10, unchanged=3, not_reobserved=11', result.stdout)
        self.assertIn('0 provider-reported impact records', result.stdout)
        self.assertIn('Omitted events have unknown current state', result.stdout)


if __name__ == '__main__':
    unittest.main()
