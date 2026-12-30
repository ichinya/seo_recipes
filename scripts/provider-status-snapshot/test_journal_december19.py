"""December18–19 regressions with historical snapshots retained unchanged."""
import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import journal as j

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


class December19Tests(unittest.TestCase):
    def setUp(self):
        self.old = json.loads((HERE / 'fixtures/2026-12-17.json').read_text())
        self.current = json.loads((HERE / 'fixtures/2026-12-19.json').read_text())

    def record(self, identifier):
        return next(r for r in self.current['records'] if r['id'] == identifier)

    def test_current_facts_validate_offline(self):
        with patch('socket.create_connection', side_effect=AssertionError('offline only')):
            self.assertEqual(len(j.validate(self.current)), 21)
            self.assertEqual(len(j.confirmed_impact_records(self.current)), 9)

    def test_txl_closure_updates_identity_without_rewriting_history(self):
        before = next(r for r in self.old['records'] if r['id'] == 'w32zmnpd5stp')
        after = self.record('w32zmnpd5stp')
        self.assertEqual(before['status'], 'UNRESOLVED')
        self.assertNotIn('closed_at', before['times'])
        self.assertEqual(after['status'], 'RESOLVED')
        self.assertEqual(after['times']['closed_at'], '2026-12-17T10:12Z')
        delta = j.compare_snapshots(self.old, self.current)
        self.assertEqual(delta['updated'], [('ionos', 'w32zmnpd5stp')])
        self.assertNotIn(j.key(after), delta['new'])
        self.assertEqual(len(delta['new']), 20)

    def test_omitted_dme_and_vpn_do_not_become_resolved(self):
        before = copy.deepcopy(self.old)
        delta = j.compare_snapshots(self.old, self.current)
        self.assertIn(('cloudflare', 'wrbc2p0sf9a0'), delta['not_reobserved'])
        self.assertIn(('ionos', '5wm6hxsyvsmf'), delta['not_reobserved'])
        self.assertEqual(self.old, before)

    def test_repeat_snapshot_has_no_new_events(self):
        later = copy.deepcopy(self.current)
        later['checked_on'] = '2026-12-20'
        delta = j.compare_snapshots(self.current, later)
        self.assertEqual(delta['new'], [])
        self.assertEqual(delta['updated'], [])
        self.assertEqual(len(delta['unchanged']), 21)

    def test_out_of_order_snapshots_rejected(self):
        with self.assertRaises(ValueError):
            j.compare_snapshots(self.current, self.old)
        with self.assertRaises(ValueError):
            j.compare_snapshots(self.current, self.current)

    def test_duplicate_current_id_is_rejected_before_comparison(self):
        self.current['records'].append(copy.deepcopy(self.record('kd9clyqk8rp5')))
        with self.assertRaises(ValueError):
            j.compare_snapshots(self.old, self.current)

    def test_ahost_two_episodes_keep_unknown_source_clock(self):
        episodes = [r for r in self.current['records']
                    if r['provider'] == 'firstvds' and 'ahost-' in r['id']]
        self.assertEqual(len(episodes), 2)
        self.assertEqual(len({j.key(r) for r in episodes}), 2)
        for r in episodes:
            self.assertIsNone(r['source_timezone'])
            self.assertEqual(r['times'], {})
        self.assertEqual({r['source_clock']['opened'] for r in episodes},
                         {'2026-12-18T03:12', '2026-12-18T05:06'})

    def test_passed_firstvds_and_selectel_windows_are_not_closed(self):
        for identifier in ('local:maintenance:virtualization:2026-12-18', '417713'):
            r = self.record(identifier)
            self.assertEqual(r['status'], 'SCHEDULED')
            self.assertNotIn('closed_at', r['times'])
            r['status'] = 'COMPLETED'
            with self.assertRaises(ValueError):
                j.validate_record(r)

    def test_vmware_window_crosses_midnight_and_is_not_observed_impact(self):
        r = self.record('418013')
        self.assertEqual(j.moment(r['times']['scheduled_start']).isoformat(), '2026-12-23T18:00:00+00:00')
        self.assertEqual(j.moment(r['times']['scheduled_end']).isoformat(), '2026-12-24T01:00:00+00:00')
        self.assertEqual(r['impact'], 'possible')
        self.assertNotIn(r, j.confirmed_impact_records(self.current))

    def test_bank_transfer_notice_is_not_pricing_or_outage(self):
        r = self.record('417825')
        self.assertEqual(r['kind'], 'change')
        self.assertEqual(r['announced_on'], '2026-12-17')
        self.assertEqual(r['effective_on'], '2026-12-30')
        self.assertNotEqual(r['id'], '416433')
        self.assertNotIn(r, j.confirmed_impact_records(self.current))

    def test_security_notice_identified_is_not_an_outage(self):
        r = self.record('5vzpcwpj8wcz')
        self.assertEqual(r['provider_status'], 'Identified')
        self.assertEqual(r['status'], 'ANNOUNCED')
        self.assertEqual(r['impact'], 'unknown')
        self.assertEqual(j.moment(r['times']['published_at']).isoformat(), '2026-12-17T16:10:00+00:00')
        self.assertNotIn(r, j.confirmed_impact_records(self.current))

    def test_ionos_maintenance_and_api_incident_do_not_gain_impact_intervals(self):
        for identifier in ('bbz9f4sxmfx2', '7sgnw6hgg9jh', '2vztkk5nmmc6'):
            r = self.record(identifier)
            self.assertNotIn('impact_started_at', r['times'])
            self.assertNotIn('impact_ended_at', r['times'])
        self.assertEqual(self.record('bbz9f4sxmfx2')['times']['closed_at'], '2026-12-19T05:00Z')

    def test_apac_bom_and_http_are_distinct_incidents(self):
        selected = [self.record(i) for i in ('kd9clyqk8rp5', 'yjleq6nkou95', '2m7q8p369qhi')]
        self.assertEqual(len({j.key(r) for r in selected}), 3)
        for r in selected:
            self.assertEqual(r['status'], 'RESOLVED')
            self.assertNotIn('impact_started_at', r['times'])

    def test_warp_dedicated_geolocation_still_open(self):
        r = self.record('qknwl1v68721')
        self.assertEqual(r['status'], 'INVESTIGATING')
        self.assertIn('dedicated egress', r['scope'])
        self.assertEqual(r['times']['published_at'], '2026-12-18T07:25Z')
        self.assertEqual(r['times']['last_update_at'], '2026-12-18T07:26Z')
        self.assertNotIn('closed_at', r['times'])
        r['status'] = 'RESOLVED'
        with self.assertRaises(ValueError):
            j.validate_record(r)

    def test_city_aggregates_do_not_invent_zero_or_promote_to_outage(self):
        r = self.record('local:ru:2026-12-18:city-measurements')
        self.assertEqual(r['metrics'], {'latency_city_count': 8, 'traceroute_city_count': 3,
                                       'unresponsive_city_count': None})
        self.assertEqual(r['evidence'], 'measurement')
        r.update(kind='incident', status='UNRESOLVED', impact='confirmed')
        with self.assertRaises(ValueError):
            j.validate_record(r)

    def test_beget_promises_have_no_invented_publication_or_closure(self):
        notices = [r for r in self.current['records'] if r['provider'] == 'beget']
        self.assertEqual(len(notices), 2)
        for r in notices:
            self.assertEqual(r['status'], 'ANNOUNCED')
            self.assertEqual(r['times'], {})
            self.assertNotIn('announced_on', r)
            self.assertNotIn(r, j.confirmed_impact_records(self.current))

    def test_sources_exist_in_corresponding_journals(self):
        for r in j.validate(self.current):
            text = (REPO / r['document']).read_text()
            for url in r['source_urls']:
                self.assertIn(url, text, (r['id'], url))

    def test_cli_comparison_is_usable_and_does_not_infer_completion(self):
        result = subprocess.run([sys.executable, '-B', str(HERE / 'journal.py'),
                                 str(HERE / 'fixtures/2026-12-19.json'), '--previous',
                                 str(HERE / 'fixtures/2026-12-17.json')],
                                capture_output=True, text=True, check=True)
        self.assertIn('new=20, updated=1', result.stdout)
        self.assertIn('no completion inferred', result.stdout)


if __name__ == '__main__':
    unittest.main()
