"""December20 deltas: provider incident identity and revised measurements."""
import copy
import json
import subprocess
import sys
import unittest
from datetime import timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import journal as j

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def load(day):
    return json.loads((HERE / f'fixtures/2026-12-{day}.json').read_text(encoding='utf-8'))


class December20Tests(unittest.TestCase):
    def setUp(self):
        self.previous = load('19')
        self.current = load('20')

    def record(self, identifier):
        return next(r for r in self.current['records'] if r['id'] == identifier)

    def test_six_reviewed_records_validate_without_network(self):
        with patch('socket.create_connection', side_effect=AssertionError('offline only')):
            self.assertEqual(len(j.validate(self.current)), 6)
            self.assertEqual(len(j.confirmed_impact_records(self.current)), 3)

    def test_new_ids_do_not_repeat_prior_provider_events(self):
        delta = j.compare_snapshots(self.previous, self.current)
        self.assertEqual(set(delta['new']), {
            ('selectel', '418300'), ('cloudflare', '1se6byabmz0c'),
            ('cloudflare', 't5adk43k0vij'),
            ('geocables', 'local:ru:2026-12-19:city-measurements'),
        })
        providers = {r['provider'] for r in self.current['records']}
        self.assertNotIn('firstvds', providers)
        self.assertNotIn('ionos', providers)

    def test_s3_issue_has_no_invented_start_or_closure(self):
        r = self.record('418300')
        self.assertEqual(r['provider_status'], 'Minor incident / Issue')
        self.assertEqual(r['status'], 'UNRESOLVED')
        self.assertEqual(j.moment(r['times']['published_at']).isoformat(),
                         '2026-12-20T00:51:00+00:00')
        self.assertNotIn('impact_started_at', r['times'])
        self.assertNotIn('closed_at', r['times'])
        r['status'] = 'RESOLVED'
        with self.assertRaises(ValueError):
            j.validate_record(r)

    def test_s3_bucket_incident_is_distinct_from_earlier_dns_incident(self):
        earlier = next(r for r in load('17')['records'] if r['id'] == '416363')
        current = self.record('418300')
        self.assertNotEqual(j.key(earlier), j.key(current))
        self.assertEqual(earlier['status'], 'RESOLVED')
        self.assertEqual(current['status'], 'UNRESOLVED')
        self.assertIn('RU-3', current['scope'])

    def test_gru_new_id_is_not_magic_transit_event(self):
        earlier = next(r for r in load('17')['records'] if r['id'] == '228mnyxy3xlo')
        current = self.record('1se6byabmz0c')
        self.assertNotEqual(j.key(earlier), j.key(current))
        self.assertEqual(earlier['status'], 'RESOLVED')
        self.assertEqual(current['status'], 'IDENTIFIED')
        self.assertNotIn('impact_started_at', current['times'])
        self.assertNotIn('closed_at', current['times'])
        current['status'] = 'RESOLVED'
        with self.assertRaises(ValueError):
            j.validate_record(current)

    def test_gru_utc_dates_cross_yekaterinburg_midnight(self):
        r = self.record('1se6byabmz0c')
        zone = timezone(timedelta(hours=5))
        self.assertEqual(j.moment(r['times']['published_at']).astimezone(zone).isoformat(),
                         '2026-12-20T00:35:20.034000+05:00')
        self.assertEqual(j.moment(r['times']['last_update_at']).astimezone(zone).isoformat(),
                         '2026-12-20T02:21:01.361000+05:00')

    def test_pagerduty_notification_scope_does_not_gain_website_downtime(self):
        r = self.record('t5adk43k0vij')
        self.assertIn('Notifications', r['scope'])
        self.assertEqual(r['status'], 'RESOLVED')
        self.assertEqual(r['times']['closed_at'], '2026-12-19T15:48Z')
        self.assertNotIn('impact_started_at', r['times'])
        self.assertNotIn('impact_ended_at', r['times'])
        r['downtime_seconds'] = 30 * 60  # Synthetic misuse of the delivery-delay notice.
        with self.assertRaises(ValueError):
            j.validate_record(r)

    def test_revised_december17_is_updated_not_a_new_incident(self):
        previous = copy.deepcopy(self.previous)
        identifier = 'local:ru:2026-12-17:city-measurements'
        old = next(r for r in self.previous['records'] if r['id'] == identifier)
        current = self.record(identifier)
        self.assertEqual(old['metrics']['latency_city_count'], 5)
        self.assertEqual(current['metrics']['latency_city_count'], 6)
        delta = j.compare_snapshots(self.previous, self.current)
        self.assertEqual(delta['updated'], [('geocables', identifier)])
        self.assertNotIn(('geocables', identifier), delta['new'])
        self.assertEqual(self.previous, previous)

    def test_december18_recheck_has_no_supported_revision(self):
        identifier = 'local:ru:2026-12-18:city-measurements'
        old = next(r for r in self.previous['records'] if r['id'] == identifier)
        self.assertEqual(self.record(identifier), old)
        delta = j.compare_snapshots(self.previous, self.current)
        self.assertEqual(delta['unchanged'], [('geocables', identifier)])

    def test_new_day_keeps_absent_metric_unknown_and_separate_sets(self):
        r = self.record('local:ru:2026-12-19:city-measurements')
        self.assertEqual(r['metrics'], {'latency_city_count': 11,
                                       'traceroute_city_count': 2,
                                       'unresponsive_city_count': None})
        self.assertNotIn(r, j.confirmed_impact_records(self.current))
        r['metrics']['affected_city_total'] = 13  # Synthetic invalid aggregation.
        with self.assertRaises(ValueError):
            j.validate_record(r)

    def test_observation_cannot_be_promoted_to_confirmed_provider_incident(self):
        r = self.record('local:ru:2026-12-19:city-measurements')
        r.update(kind='incident', status='UNRESOLVED', impact='confirmed')
        with self.assertRaises(ValueError):
            j.validate_record(r)

    def test_warp_missing_from_delta_is_not_a_resolution(self):
        delta = j.compare_snapshots(self.previous, self.current)
        self.assertIn(('cloudflare', 'qknwl1v68721'), delta['not_reobserved'])
        warp = next(r for r in self.previous['records'] if r['id'] == 'qknwl1v68721')
        self.assertEqual(warp['status'], 'INVESTIGATING')
        self.assertNotIn('closed_at', warp['times'])

    def test_duplicate_revision_in_one_snapshot_is_rejected(self):
        self.current['records'].append(copy.deepcopy(
            self.record('local:ru:2026-12-17:city-measurements')))
        with self.assertRaises(ValueError):
            j.compare_snapshots(self.previous, self.current)

    def test_all_current_sources_are_in_their_journals(self):
        for r in j.validate(self.current):
            text = (REPO / r['document']).read_text(encoding='utf-8')
            for source in r['source_urls']:
                self.assertIn(source, text, (r['id'], source))

    def test_cli_reports_revision_recheck_and_new_ids_separately(self):
        result = subprocess.run([sys.executable, '-B', str(HERE / 'journal.py'),
                                 str(HERE / 'fixtures/2026-12-20.json'), '--previous',
                                 str(HERE / 'fixtures/2026-12-19.json')],
                                capture_output=True, text=True, check=True)
        self.assertIn('new=4, updated=1, unchanged=1, not_reobserved=19', result.stdout)
        self.assertIn('no completion inferred', result.stdout)


if __name__ == '__main__':
    unittest.main()
