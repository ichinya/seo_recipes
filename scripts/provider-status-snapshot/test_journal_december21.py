"""December21 source closures, revised aggregates and verified offer provenance."""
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


class December21Tests(unittest.TestCase):
    def setUp(self):
        self.previous = load('20')
        self.current = load('21')

    def record(self, identifier):
        return next(r for r in self.current['records'] if r['id'] == identifier)

    def test_seven_records_validate_offline_with_two_provider_impact_records(self):
        with patch('socket.create_connection', side_effect=AssertionError('offline only')):
            self.assertEqual(len(j.validate(self.current)), 7)
            self.assertEqual({j.key(r) for r in j.confirmed_impact_records(self.current)},
                             {('selectel', '418300'), ('cloudflare', '1se6byabmz0c')})

    def test_closures_update_existing_ids_and_new_records_are_not_incidents(self):
        delta = j.compare_snapshots(self.previous, self.current)
        self.assertEqual(set(delta['new']), {
            ('geocables', 'local:ru:2026-12-20:city-measurements'),
            ('netangels', 'local:general-offer:2026-12-09'),
        })
        self.assertEqual(len(delta['updated']), 5)
        self.assertIn(('selectel', '418300'), delta['updated'])
        self.assertIn(('cloudflare', '1se6byabmz0c'), delta['updated'])
        self.assertEqual(delta['unchanged'], [])
        self.assertEqual(delta['not_reobserved'], [('cloudflare', 't5adk43k0vij')])
        self.assertTrue(all(r['kind'] != 'incident' for r in self.current['records']
                            if j.key(r) in delta['new']))

    def test_previous_unresolved_snapshot_is_not_rewritten_by_comparison(self):
        original = copy.deepcopy(self.previous)
        j.compare_snapshots(self.previous, self.current)
        self.assertEqual(self.previous, original)
        states = {r['id']: r['status'] for r in self.previous['records']}
        self.assertEqual(states['418300'], 'UNRESOLVED')
        self.assertEqual(states['1se6byabmz0c'], 'IDENTIFIED')
        self.assertTrue(all('closed_at' not in r['times'] for r in self.previous['records']
                            if r['id'] in ('418300', '1se6byabmz0c')))

    def test_retrieval_only_change_is_unchanged_but_source_update_is_significant(self):
        recheck = copy.deepcopy(self.current)
        recheck['checked_on'] = '2026-12-22'
        for record in recheck['records']:
            record['checked_at'] = '2026-12-22T07:04:32Z'
        delta = j.compare_snapshots(self.current, recheck)
        self.assertEqual(len(delta['unchanged']), 7)
        self.assertEqual(delta['updated'], [])
        changed = next(r for r in recheck['records'] if r['id'] == 'local:ru:2026-12-20:city-measurements')
        changed['source_updated_at'] = '2026-12-21T23:59Z'
        self.assertEqual(j.compare_snapshots(self.current, recheck)['updated'],
                         [('geocables', 'local:ru:2026-12-20:city-measurements')])

    def test_selectel_keeps_conflicting_label_and_explicit_recovery_time(self):
        record = self.record('418300')
        self.assertEqual(record['provider_status'], 'Minor incident / Investigating')
        self.assertEqual(record['status'], 'RESOLVED')
        self.assertEqual(j.moment(record['times']['closed_at']), j.moment('2026-12-20T04:53Z'))
        local = j.moment(record['times']['closed_at']).astimezone(timezone(timedelta(hours=5)))
        self.assertEqual(local.isoformat(), '2026-12-20T09:53:00+05:00')
        self.assertIsNone(record['times']['impact_started_at'])
        self.assertIsNone(record['times']['impact_ended_at'])

    def test_source_recovery_cannot_be_closed_without_explicit_time(self):
        record = copy.deepcopy(self.record('418300'))
        record['times']['closed_at'] = None
        with self.assertRaisesRegex(ValueError, 'closure requires'):
            j.validate_record(record)

    def test_gru_resolution_is_later_than_monitoring_and_not_client_downtime(self):
        record = self.record('1se6byabmz0c')
        self.assertEqual(j.moment(record['times']['closed_at']), j.moment('2026-12-20T15:53Z'))
        self.assertGreater(j.moment(record['times']['closed_at']), j.moment('2026-12-20T07:36Z'))
        self.assertIsNone(record['times']['impact_started_at'])
        self.assertIsNone(record['times']['impact_ended_at'])
        record = copy.deepcopy(record)
        record['status'] = 'MONITORING'
        with self.assertRaisesRegex(ValueError, 'closure requires'):
            j.validate_record(record)

    def test_new_geocables_day_is_observation_not_eight_disconnected_cities(self):
        record = self.record('local:ru:2026-12-20:city-measurements')
        self.assertEqual(record['metrics'], {'latency_city_count': 5,
                                            'traceroute_city_count': 1,
                                            'unresponsive_city_count': 2})
        self.assertEqual((record['kind'], record['status'], record['impact']),
                         ('observation', 'OBSERVED', 'unknown'))
        invalid = copy.deepcopy(record)
        invalid['metrics']['total_outage_cities'] = 8
        with self.assertRaises(ValueError):
            j.validate_record(invalid)

    def test_primary_trace_count_does_not_adopt_unconfirmed_brief_revision(self):
        record = self.record('local:ru:2026-12-17:city-measurements')
        old = next(r for r in self.previous['records'] if r['id'] == record['id'])
        self.assertEqual(old['metrics']['latency_city_count'], 6)
        self.assertEqual(record['metrics']['latency_city_count'], 4)
        self.assertEqual(old['metrics']['traceroute_city_count'], 5)
        self.assertEqual(record['metrics']['traceroute_city_count'], 5)

    def test_other_revisions_keep_missing_counts_unknown(self):
        for day, latency, traceroute in (('18', 7, 3), ('19', 10, 2)):
            with self.subTest(day=day):
                record = self.record(f'local:ru:2026-12-{day}:city-measurements')
                self.assertEqual(record['metrics']['latency_city_count'], latency)
                self.assertEqual(record['metrics']['traceroute_city_count'], traceroute)
                self.assertIsNone(record['metrics']['unresponsive_city_count'])

    def test_page_country_check_is_not_the_daily_aggregate_update_time(self):
        for record in self.current['records']:
            if record['provider'] != 'geocables':
                continue
            self.assertEqual(record['checked_at'], '2026-12-21T07:04:32Z')
            self.assertIsNone(record['source_updated_at'])
            self.assertEqual(record['times'], {})

    def test_source_clock_provenance_rejects_naive_future_or_unanchored_times(self):
        for changes in ({'checked_at': '2026-12-21T07:04:32'},
                        {'source_updated_at': '2026-12-22T00:00Z'},
                        {'checked_at': None}):
            with self.subTest(changes=changes):
                record = {**copy.deepcopy(self.record('418300')), **changes}
                with self.assertRaises(ValueError):
                    j.validate_record(record)

    def test_general_offer_and_ai_studio_have_separate_ids_and_dates(self):
        offer = self.record('local:general-offer:2026-12-09')
        ai = next(r for r in load('17')['records'] if r['provider'] == 'netangels')
        self.assertNotEqual(j.key(offer), j.key(ai))
        self.assertEqual((offer['announced_on'], offer['effective_on']), ('2026-12-09', '2026-12-19'))
        self.assertEqual((ai['announced_on'], ai['effective_on']), ('2026-12-11', '2026-12-21'))
        self.assertEqual((offer['kind'], offer['status'], offer['impact']), ('change', 'ANNOUNCED', 'unknown'))
        self.assertIsNone(offer['source_timezone'])
        self.assertTrue(all(value is None for value in offer['times'].values()))
        self.assertIsNone(offer['source_updated_at'])

    def test_verified_current_pdf_does_not_create_an_independent_contract_diff(self):
        offer = self.record('local:general-offer:2026-12-09')
        document = offer['source_document']
        self.assertTrue(document['body_verified'])
        self.assertEqual(document['edition_on'], '2026-12-09')
        self.assertEqual(document['sha256'], '0995e54e0bce1066d4dd64d6b3396cde01bbbee97373485f5f00ca9cf60a435f')
        self.assertIsNone(document['previous_sha256'])
        self.assertIsNone(document['independent_diff_verified'])
        invalid = copy.deepcopy(offer)
        invalid['source_document']['independent_diff_verified'] = True
        with self.assertRaisesRegex(ValueError, 'both verified editions'):
            j.validate_record(invalid)

    def test_document_provenance_requires_cited_url_and_real_fingerprint_shape(self):
        for changes in ({'url': 'https://example.test/other.pdf'}, {'sha256': 'unknown'}, {'sha256': None}):
            with self.subTest(changes=changes):
                record = copy.deepcopy(self.record('local:general-offer:2026-12-09'))
                record['source_document'].update(changes)
                with self.assertRaises(ValueError):
                    j.validate_record(record)

    def test_sources_exist_in_referenced_journals_without_repeating_old_maintenance(self):
        providers = {r['provider'] for r in self.current['records']}
        self.assertNotIn('firstvds', providers)
        self.assertNotIn('ionos', providers)
        for record in j.validate(self.current):
            text = (REPO / record['document']).read_text(encoding='utf-8')
            for url in record['source_urls']:
                self.assertIn(url, text, (record['id'], url))

    def test_cli_classifies_closures_revisions_and_new_nonincident_records(self):
        result = subprocess.run([sys.executable, '-B', str(HERE / 'journal.py'),
                                 str(HERE / 'fixtures/2026-12-21.json'), '--previous',
                                 str(HERE / 'fixtures/2026-12-20.json')],
                                capture_output=True, text=True, check=True)
        self.assertIn('Validated 7 editorial records; 2 provider-reported impact records', result.stdout)
        self.assertIn('new=2, updated=5, unchanged=0, not_reobserved=1', result.stdout)
        self.assertIn('no completion inferred', result.stdout)


if __name__ == '__main__':
    unittest.main()
