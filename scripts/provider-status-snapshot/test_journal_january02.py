"""January incident identities, observation limits and repeated tariff controls."""
from copy import deepcopy
from datetime import timedelta
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import unittest

import journal

HERE = Path(__file__).parent
REPO = HERE.parents[1]
FIRST = ('firstvds', 'local:2027-01-02:k124n:04:03')
R2 = ('cloudflare', 'j3evxpmhjttq')
SPB = ('geocables', 'local:ru:2027-01-01:saint-petersburg:05:04')
SAMARA = ('geocables', 'local:ru:2027-01-01:samara:16:45')
JAN1 = ('geocables', 'local:ru:2027-01-01:city-measurements')
JAN2 = ('geocables', 'local:ru:2027-01-02:city-measurements')
NET = ('netangels', 'local:tariff-adjustment:2026-12-21')
CLOUD = ('cloudru', 'local:evolution-free-tier:2026-12-31:expiry')
FIRST_PRICE = ('firstvds', 'local:tariff-adjustment:2026-11-23')
R2_PRICE = ('cloudflare', 'local:r2-standard-pricing:2026-12-08')


def read(day):
    return json.loads((HERE / 'fixtures' / (day + '.json')).read_text(encoding='utf8'))


class January02(unittest.TestCase):
    def setUp(self):
        self.previous = read('2027-01-01')
        self.current = read('2027-01-02')
        self.rows = {journal.key(row): row for row in journal.validate(self.current)}

    def test_selected_snapshot_does_not_close_omitted_events(self):
        delta = journal.compare_snapshots(self.previous, self.current)
        self.assertEqual(set(delta['new']), {FIRST, R2, SPB, SAMARA, JAN2, FIRST_PRICE, R2_PRICE})
        self.assertEqual(delta['updated'], [JAN1])
        self.assertEqual(set(delta['unchanged']), {NET, CLOUD})
        self.assertEqual(len(delta['not_reobserved']), 18)
        self.assertIn(('cloudflare', 'h5bbyki98fpt'), delta['not_reobserved'])
        self.assertIn(('ionos', 'mhqy2qxhjvp9'), delta['not_reobserved'])

    def test_firstvds_unknown_zone_cannot_acquire_utc_or_closure(self):
        row = self.rows[FIRST]
        self.assertEqual((row['kind'], row['status'], row['impact']),
                         ('incident', 'UNRESOLVED', 'confirmed'))
        self.assertIsNone(row['source_timezone'])
        self.assertEqual(row['source_clock'], {'opened': '2027-01-02T04:03'})
        self.assertEqual(row['times'], {})
        invented_utc = deepcopy(row)
        invented_utc['times']['published_at'] = '2027-01-02T04:03Z'
        with self.assertRaisesRegex(ValueError, 'unknown source time zone'):
            journal.validate_record(invented_utc)
        with self.assertRaisesRegex(ValueError, 'closure requires'):
            journal.validate_record(dict(row, status='RESOLVED'))

    def test_later_firstvds_resolution_updates_one_identity(self):
        next_day = deepcopy(self.current)
        next_day['checked_on'] = '2027-01-03'
        row = next(r for r in next_day['records'] if journal.key(r) == FIRST)
        row.update(status='RESOLVED', provider_status='Synthetic closure for identity test')
        row['source_clock']['closed'] = '2027-01-02T12:00'
        delta = journal.compare_snapshots(self.current, next_day)
        self.assertEqual(delta['updated'], [FIRST])
        self.assertEqual(delta['new'], [])
        self.assertNotIn('closed', self.rows[FIRST]['source_clock'])
        with self.assertRaisesRegex(ValueError, 'duplicate event'):
            journal.validate(dict(self.current, records=[self.rows[FIRST], row]))

    def test_r2_monitoring_and_resolution_share_upstream_id(self):
        row = self.rows[R2]
        self.assertEqual(row['times']['closed_at'], '2027-01-02T00:01Z')
        self.assertEqual(row['source_updated_at'], row['times']['closed_at'])
        self.assertFalse(any(k.startswith('impact_') for k in row['times']))
        before = deepcopy(row)
        before.update(status='MONITORING', provider_status='Monitoring',
                      checked_at='2027-01-01T22:00Z', source_updated_at='2027-01-01T20:36Z')
        before['times'].pop('closed_at')
        before['times']['last_update_at'] = '2027-01-01T20:36Z'
        earlier = dict(self.current, checked_on='2027-01-01', records=[before])
        later = dict(self.current, records=[row])
        self.assertEqual(journal.compare_snapshots(earlier, later)['updated'], [R2])
        self.assertEqual(journal.compare_snapshots(earlier, later)['new'], [])

    def test_r2_does_not_reclassify_historical_no_impact_event(self):
        historical = read('2026-12-17')
        old = next(r for r in historical['records'] if r['id'] == '6owxhywx68cl')
        self.assertEqual((old['status'], old['impact']), ('CANCELLED_NO_CUSTOMER_IMPACT', 'none'))
        pair = dict(self.current, records=[old, self.rows[R2]])
        self.assertEqual([journal.key(r) for r in journal.confirmed_impact_records(pair)], [R2])
        self.assertNotEqual(journal.key(old), R2)

    def test_city_windows_remain_measurements_despite_end_times(self):
        for identity in [SPB, SAMARA]:
            row = self.rows[identity]
            self.assertEqual((row['kind'], row['status'], row['impact']),
                             ('observation', 'OBSERVED', 'unknown'))
            self.assertEqual(row['times'], {})
            with self.assertRaisesRegex(ValueError, 'observations'):
                journal.validate_record(dict(row, impact='confirmed'))
            with self.assertRaisesRegex(ValueError, 'closure requires'):
                journal.validate_record(dict(row, times={'closed_at': '2027-01-01T18:13Z'}))
        self.assertIn('16:45–18:13 UTC', self.rows[SAMARA]['scope'])
        self.assertIn('displayed duration 1 h', self.rows[SAMARA]['note'])
        self.assertEqual(journal.moment('2027-01-01T18:13Z') - journal.moment('2027-01-01T16:45Z'),
                         timedelta(minutes=88))

    def test_partial_day_revision_does_not_mutate_old_snapshot(self):
        previous = deepcopy(self.previous)
        old = next(r for r in self.previous['records'] if journal.key(r) == JAN1)
        self.assertEqual(old['metrics'], {'latency_city_count': None,
                                         'traceroute_city_count': 1,
                                         'unresponsive_city_count': None})
        self.assertEqual(self.rows[JAN1]['metrics'], {'latency_city_count': 1,
                                                    'traceroute_city_count': 5,
                                                    'unresponsive_city_count': 3})
        self.assertIsNone(self.rows[JAN1]['source_updated_at'])
        journal.compare_snapshots(self.previous, self.current)
        self.assertEqual(self.previous, previous)
        self.assertEqual(hashlib.sha256((HERE / 'fixtures/2027-01-01.json').read_bytes()).hexdigest(),
                         '605953c7729b7c0230524560b1161a5a89e95ef238e41362886d377aff6bfc34')

    def test_new_partial_day_does_not_convert_missing_metrics_to_zero(self):
        row = self.rows[JAN2]
        self.assertEqual(row['metrics'], {'latency_city_count': 1,
                                         'traceroute_city_count': None,
                                         'unresponsive_city_count': None})
        bad = deepcopy(self.rows[JAN1])
        bad['metrics']['total_outages'] = 9
        with self.assertRaisesRegex(ValueError, 'unsupported metrics'):
            journal.validate_record(bad)

    def test_tariff_recheck_changes_only_observation_time(self):
        previous = {journal.key(r): r for r in self.previous['records']}
        for identity in [NET, CLOUD]:
            row = self.rows[identity]
            self.assertEqual(row, dict(previous[identity], checked_at=row['checked_at']))
            self.assertEqual((row['kind'], row['status'], row['impact']),
                             ('change', 'ANNOUNCED', 'unknown'))
        later = deepcopy(self.current)
        later['checked_on'] = '2027-01-03'
        for row in later['records']:
            row['checked_at'] = '2027-01-03T04:00Z'
        delta = journal.compare_snapshots(self.current, later)
        self.assertEqual(delta['new'], [])
        self.assertEqual(delta['updated'], [])
        self.assertEqual(len(delta['unchanged']), 10)

    def test_legacy_price_announcements_are_separate_from_incidents(self):
        for identity, announced in [(FIRST_PRICE, '2026-11-23'), (R2_PRICE, '2026-12-08')]:
            row = self.rows[identity]
            self.assertEqual((row['announced_on'], row['effective_on']), (announced, '2027-01-01'))
            self.assertEqual((row['kind'], row['status'], row['impact']),
                             ('change', 'ANNOUNCED', 'unknown'))
            with self.assertRaisesRegex(ValueError, 'impact assessment'):
                journal.validate_record(dict(row, impact='confirmed'))
        self.assertEqual({journal.key(r) for r in journal.confirmed_impact_records(self.current)}, {FIRST, R2})
        self.assertNotEqual(FIRST, FIRST_PRICE)
        self.assertNotEqual(R2, R2_PRICE)

    def test_all_sources_have_documents_and_known_read_date(self):
        self.assertEqual(len(self.rows), 10)
        for row in self.rows.values():
            doc = (REPO / row['document']).read_text(encoding='utf8')
            for source in row['source_urls']:
                self.assertIn(source, doc)
            self.assertEqual(journal.moment(row['checked_at']).date().isoformat(), '2027-01-02')
        self.assertTrue((REPO / 'docs/hosting/incidents/2027/README.md').exists())

    def test_cli_reports_selected_delta_without_downtime(self):
        result = subprocess.run([sys.executable, '-B', str(HERE / 'journal.py'),
                                 str(HERE / 'fixtures/2027-01-02.json'), '--previous',
                                 str(HERE / 'fixtures/2027-01-01.json')], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('new=7, updated=1, unchanged=2, not_reobserved=18', result.stdout)
        self.assertIn('2 provider-reported impact records', result.stdout)
        self.assertIn('No downtime or uptime computed', result.stdout)
        self.assertIn('Omitted events have unknown current state', result.stdout)


if __name__ == '__main__':
    unittest.main()
