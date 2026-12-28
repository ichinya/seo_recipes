"""December 22: effective dates, planned impact and returning incident identities."""
import copy
import json
import subprocess
import sys
import unittest
from datetime import date, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import journal as j

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def load(day):
    return json.loads((HERE / f'fixtures/2026-12-{day}.json').read_text(encoding='utf-8'))


class December22Tests(unittest.TestCase):
    def setUp(self):
        self.current = load('22')

    def record(self, identifier):
        return next(r for r in self.current['records'] if r['id'] == identifier)

    def test_nine_records_validate_offline_with_three_provider_impact_records(self):
        with patch('socket.create_connection', side_effect=AssertionError('offline only')):
            self.assertEqual(len(j.validate(self.current)), 9)
            self.assertEqual({j.key(r) for r in j.confirmed_impact_records(self.current)}, {
                ('ionos', '5wm6hxsyvsmf'), ('ionos', '2l8p37hbws1d'),
                ('cloudflare', 'qknwl1v68721'),
            })

    def test_previous_day_comparison_is_selection_membership_not_nine_new_outages(self):
        previous = load('21')
        delta = j.compare_snapshots(previous, self.current)
        self.assertEqual(set(delta['new']), {j.key(r) for r in self.current['records']})
        self.assertEqual(delta['updated'], [])
        self.assertEqual(delta['unchanged'], [])
        self.assertEqual(set(delta['not_reobserved']), {j.key(r) for r in previous['records']})
        self.assertEqual(sum(r['kind'] == 'incident' for r in self.current['records']), 3)

    def test_warp_updates_the_december19_identity_instead_of_creating_a_new_incident(self):
        delta = j.compare_snapshots(load('19'), self.current)
        self.assertEqual(delta['updated'], [('cloudflare', 'qknwl1v68721')])
        self.assertNotIn(('cloudflare', 'qknwl1v68721'), delta['new'])
        self.assertEqual(len(delta['new']), 8)
        self.assertEqual(len(delta['not_reobserved']), 20)

    def test_vpn_closes_the_december17_identity_instead_of_creating_a_new_incident(self):
        delta = j.compare_snapshots(load('17'), self.current)
        self.assertEqual(delta['updated'], [('ionos', '5wm6hxsyvsmf')])
        self.assertNotIn(('ionos', '5wm6hxsyvsmf'), delta['new'])
        self.assertEqual(len(delta['new']), 8)
        self.assertEqual(len(delta['not_reobserved']), 28)

    def test_history_and_omitted_old_events_are_not_rewritten_or_auto_closed(self):
        for day in ('17', '19', '20', '21'):
            previous = load(day)
            original = copy.deepcopy(previous)
            j.compare_snapshots(previous, self.current)
            self.assertEqual(previous, original)
        vpn = next(r for r in load('17')['records'] if r['id'] == '5wm6hxsyvsmf')
        warp = next(r for r in load('19')['records'] if r['id'] == 'qknwl1v68721')
        self.assertEqual(vpn['status'], 'MONITORING')
        self.assertEqual(warp['times']['last_update_at'], '2026-12-18T07:26Z')
        self.assertNotIn('closed_at', vpn['times'])
        self.assertNotIn('closed_at', warp['times'])
        omitted = j.compare_snapshots(load('21'), self.current)['not_reobserved']
        self.assertIn(('selectel', '418300'), omitted)
        self.assertIn(('cloudflare', '1se6byabmz0c'), omitted)

    def test_changing_kind_does_not_make_a_duplicate_warp_identity_unique(self):
        invalid = copy.deepcopy(self.current)
        duplicate = copy.deepcopy(self.record('qknwl1v68721'))
        duplicate.update(kind='observation', status='OBSERVED',
                         evidence='measurement', impact='unknown')
        invalid['records'].append(duplicate)
        with self.assertRaisesRegex(ValueError, 'duplicate event'):
            j.validate(invalid)

    def test_new_dme_window_keeps_a_distinct_id_from_previous_dme_maintenance(self):
        old_ids = {r['id'] for r in load('17')['records'] if r['provider'] == 'cloudflare'}
        self.assertIn('wrbc2p0sf9a0', old_ids)
        self.assertIn('2hl14p91ajik', old_ids)
        record = self.record('5w6cvi8qzcbz')
        self.assertNotIn(record['id'], old_ids)
        self.assertEqual((record['kind'], record['status'], record['impact']),
                         ('maintenance', 'IN_PROGRESS', 'possible'))

    def test_elapsed_dme_plan_and_new_retrieval_do_not_create_completion(self):
        later = copy.deepcopy(self.current)
        later['checked_on'] = '2026-12-23'
        for record in later['records']:
            record['checked_at'] = '2026-12-23T12:00Z'
        record = next(r for r in later['records'] if r['id'] == '5w6cvi8qzcbz')
        self.assertGreater(j.moment(record['checked_at']), j.moment(record['times']['scheduled_end']))
        delta = j.compare_snapshots(self.current, later)
        self.assertEqual(len(delta['unchanged']), 9)
        self.assertEqual(delta['updated'], [])
        self.assertEqual(record['status'], 'IN_PROGRESS')
        self.assertIsNone(record['times']['closed_at'])
        record['status'] = 'COMPLETED'
        with self.assertRaisesRegex(ValueError, 'closure requires'):
            j.validate_record(record)

    def test_clickhouse_midnight_crossing_is_preserved_in_source_and_reader_timezones(self):
        record = self.record('418679')
        self.assertEqual((record['kind'], record['status']), ('maintenance', 'SCHEDULED'))
        start, end = (j.moment(record['times'][field]) for field in ('scheduled_start', 'scheduled_end'))
        self.assertEqual(start.isoformat(), '2026-12-24T17:00:00+00:00')
        self.assertEqual(end.isoformat(), '2026-12-24T23:00:00+00:00')
        self.assertEqual(end.astimezone(timezone(timedelta(hours=5))).isoformat(),
                         '2026-12-25T04:00:00+05:00')
        self.assertGreater(start, j.moment(record['checked_at']))

    def test_expected_maintenance_interruptions_cannot_acquire_measured_impact_times(self):
        for identifier in ('418679', '5w6cvi8qzcbz'):
            with self.subTest(identifier=identifier):
                record = copy.deepcopy(self.record(identifier))
                self.assertEqual(record['impact'], 'possible')
                self.assertIsNone(record['times']['impact_started_at'])
                self.assertIsNone(record['times']['impact_ended_at'])
                record['times']['impact_started_at'] = record['times']['scheduled_start']
                record['impact_start_precision'] = 'exact'
                with self.assertRaisesRegex(ValueError, 'unconfirmed impact'):
                    j.validate_record(record)

    def test_vpn_closure_uses_its_own_source_message_and_keeps_unknown_customer_interval(self):
        record = self.record('5wm6hxsyvsmf')
        self.assertEqual((record['status'], record['provider_status']), ('RESOLVED', 'Resolved'))
        self.assertEqual(j.moment(record['times']['closed_at']), j.moment('2026-12-21T16:53Z'))
        self.assertEqual(record['source_updated_at'], record['times']['closed_at'])
        self.assertIsNone(record['times']['impact_started_at'])
        self.assertIsNone(record['times']['impact_ended_at'])
        self.assertNotIn(('ionos', 'bbz9f4sxmfx2'), {j.key(r) for r in self.current['records']})

    def test_provider_closure_cannot_survive_removing_its_explicit_time(self):
        for identifier in ('5wm6hxsyvsmf', '2l8p37hbws1d'):
            with self.subTest(identifier=identifier):
                invalid = copy.deepcopy(self.record(identifier))
                invalid['times']['closed_at'] = None
                with self.assertRaisesRegex(ValueError, 'closure requires'):
                    j.validate_record(invalid)

    def test_new_provisioning_event_has_distinct_scope_and_no_vm_downtime(self):
        record = self.record('2l8p37hbws1d')
        self.assertEqual(record['times']['published_at'], '2026-12-21T15:29Z')
        self.assertEqual(record['times']['closed_at'], '2026-12-21T17:03Z')
        self.assertNotEqual(j.key(record), j.key(self.record('5wm6hxsyvsmf')))
        self.assertIn('Existing VDC resources unaffected', record['scope'])
        self.assertIsNone(record['times']['impact_started_at'])
        self.assertIsNone(record['times']['impact_ended_at'])
        invalid = {**copy.deepcopy(record), 'downtime_minutes': 94}
        with self.assertRaisesRegex(ValueError, 'downtime'):
            j.validate_record(invalid)

    def test_warp_new_detail_keeps_investigation_and_separate_source_retrieval_clocks(self):
        record = self.record('qknwl1v68721')
        self.assertEqual((record['status'], record['provider_status']),
                         ('INVESTIGATING', 'Investigating / Updated'))
        self.assertIn('Microsoft 365', record['scope'])
        self.assertEqual(record['times']['published_at'], '2026-12-18T07:25Z')
        self.assertEqual(record['source_updated_at'], '2026-12-21T15:35Z')
        self.assertGreater(j.moment(record['checked_at']), j.moment(record['source_updated_at']))
        self.assertIsNone(record['times']['closed_at'])
        invalid = copy.deepcopy(record)
        invalid['status'] = 'RESOLVED'
        with self.assertRaisesRegex(ValueError, 'closure requires'):
            j.validate_record(invalid)

    def test_three_change_notices_keep_independent_effective_dates_and_no_utc_midnight(self):
        expected = {'local:tariff-adjustment:2026-12-21': '2027-01-01',
                    'local:archive-pricing:2026-12-21': '2026-12-21',
                    'local:traffic-limits:2027-01-19': '2027-01-19'}
        changes = [r for r in self.current['records'] if r['kind'] == 'change']
        self.assertEqual({r['id']: r['effective_on'] for r in changes}, expected)
        for record in changes:
            self.assertEqual((record['status'], record['impact']), ('ANNOUNCED', 'unknown'))
            self.assertIsNone(record['source_timezone'])
            self.assertTrue(all(value is None for value in record['times'].values()))
        checked = date.fromisoformat(self.current['checked_on'])
        self.assertLess(date.fromisoformat(expected['local:archive-pricing:2026-12-21']), checked)
        self.assertGreater(date.fromisoformat(expected['local:tariff-adjustment:2026-12-21']), checked)
        self.assertGreater(date.fromisoformat(expected['local:traffic-limits:2027-01-19']), checked)

    def test_netangels_prices_do_not_duplicate_offer_or_ai_studio_and_keep_renewal_rule(self):
        price = self.record('local:tariff-adjustment:2026-12-21')
        previous_netangels = [r for day in ('17', '21') for r in load(day)['records']
                             if r['provider'] == 'netangels']
        self.assertEqual(len(previous_netangels), 2)
        self.assertNotIn(j.key(price), {j.key(r) for r in previous_netangels})
        self.assertEqual(price['announced_on'], '2026-12-21')
        self.assertIn('subscriptions repriced on renewal', price['scope'])

    def test_verified_new_price_pdf_is_not_an_independently_verified_price_diff(self):
        price = self.record('local:tariff-adjustment:2026-12-21')
        document = price['source_document']
        self.assertTrue(document['body_verified'])
        self.assertEqual(document['edition_on'], '2026-12-21')
        self.assertEqual(document['sha256'], '0322337aebd016cf0a8a9f7f557c3b22c8560cf02d9ec980d9999c16f32002f8')
        self.assertIsNone(document['previous_sha256'])
        self.assertIsNone(document['independent_diff_verified'])
        invalid = copy.deepcopy(price)
        invalid['source_document']['independent_diff_verified'] = True
        with self.assertRaisesRegex(ValueError, 'both verified editions'):
            j.validate_record(invalid)

    def test_timeweb_same_source_does_not_merge_prices_with_future_shared_traffic_limits(self):
        price = self.record('local:archive-pricing:2026-12-21')
        traffic = self.record('local:traffic-limits:2027-01-19')
        self.assertNotEqual(j.key(price), j.key(traffic))
        self.assertEqual(price['source_urls'], traffic['source_urls'])
        self.assertIn('one account in each location', traffic['scope'])
        self.assertIn('Kazakhstan 5 TB', traffic['scope'])
        self.assertIn('every other location 32 TB', traffic['scope'])
        for record in (price, traffic):
            self.assertIsNone(record.get('announced_on'))
            self.assertIsNone(record['times']['published_at'])
            self.assertIsNone(record['source_updated_at'])
            self.assertNotIn('source_document', record)  # No invented edition date.

    def test_geocables_only_adds_day21_and_preserves_absent_count_without_outage_promotion(self):
        records = [r for r in self.current['records'] if r['provider'] == 'geocables']
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record['id'], 'local:ru:2026-12-21:city-measurements')
        self.assertEqual(record['metrics'], {'latency_city_count': 3,
                                            'traceroute_city_count': 1,
                                            'unresponsive_city_count': None})
        self.assertEqual((record['kind'], record['status'], record['impact']),
                         ('observation', 'OBSERVED', 'unknown'))
        invalid = copy.deepcopy(record)
        invalid.update(kind='incident', status='INVESTIGATING', impact='confirmed')
        with self.assertRaisesRegex(ValueError, 'cannot be promoted'):
            j.validate_record(invalid)

    def test_geocables_country_check_does_not_fill_unknown_daily_revision_time(self):
        record = self.record('local:ru:2026-12-21:city-measurements')
        self.assertEqual(record['checked_at'], '2026-12-22T05:23:47Z')
        self.assertIsNone(record['source_updated_at'])
        self.assertEqual(record['times'], {})
        invalid = copy.deepcopy(record)
        invalid['metrics']['total_outage_cities'] = 4
        with self.assertRaisesRegex(ValueError, 'cannot be summed'):
            j.validate_record(invalid)

    def test_every_source_is_linked_from_a_real_journal_without_repeating_excluded_events(self):
        self.assertNotIn('firstvds', {r['provider'] for r in self.current['records']})
        self.assertFalse({'418300', '1se6byabmz0c', 'bbz9f4sxmfx2'} &
                         {r['id'] for r in self.current['records']})
        for record in j.validate(self.current):
            text = (REPO / record['document']).read_text(encoding='utf-8')
            for url in record['source_urls']:
                self.assertIn(url, text, (record['id'], url))

    def test_cli_reports_selection_delta_and_separate_historical_identity_updates(self):
        for day, expected in (('21', 'new=9, updated=0, unchanged=0, not_reobserved=7'),
                              ('19', 'new=8, updated=1, unchanged=0, not_reobserved=20'),
                              ('17', 'new=8, updated=1, unchanged=0, not_reobserved=28')):
            with self.subTest(previous=day):
                result = subprocess.run([sys.executable, '-B', str(HERE / 'journal.py'),
                                         str(HERE / 'fixtures/2026-12-22.json'), '--previous',
                                         str(HERE / f'fixtures/2026-12-{day}.json')],
                                        capture_output=True, text=True, check=True)
                self.assertIn('Validated 9 editorial records; 3 provider-reported impact records', result.stdout)
                self.assertIn(expected, result.stdout)
                self.assertIn('no completion inferred', result.stdout)


if __name__ == '__main__':
    unittest.main()
