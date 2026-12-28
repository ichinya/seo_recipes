from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys
import unittest

from evidence import load_json
import latency

HERE = Path(__file__).parent
BASE = load_json(HERE / 'fixtures' / 'latency.json')


class LatencyTests(unittest.TestCase):
    def setUp(self):
        self.bundle = deepcopy(BASE)
        self.before = self.bundle['captures'][0]
        self.after = self.bundle['captures'][1]

    def view(self, capture=None):
        return latency.capture_view(capture or self.before)

    def compare(self):
        return latency.compare(self.view(), self.view(self.after))

    def test_cumulative_values_are_subtracted_not_added(self):
        view = self.view()
        self.assertEqual(view['phase_state'], 'SINGLE_CONNECTION_DECOMPOSITION')
        phases = {key: Decimal(value) for key, value in view['phase_s'].items()}
        self.assertEqual(phases, {'dns_s': Decimal('.01'), 'connection_s': Decimal('.02'), 'secure_setup_s': Decimal('.03'), 'wait_after_connection_ready_s': Decimal('.36'), 'body_transfer_s': Decimal('.08')})
        self.assertEqual(sum(phases.values()), Decimal('.5'))
        self.assertIsNone(view['origin_cpu_s'])
        self.assertEqual(view['cold_start'], 'NOT_ESTABLISHED')

    def test_matching_measurements_produce_observation_delta(self):
        comparison = self.compare()
        self.assertEqual(comparison['state'], 'OBSERVATION_DELTA')
        self.assertEqual(Decimal(comparison['total_delta_s']), Decimal('-.1'))
        self.assertEqual(Decimal(comparison['total_change_percent']), Decimal('-20'))

    def test_miss_hit_are_different_contexts(self):
        self.after = deepcopy(self.bundle['captures'][2])
        comparison = self.compare()
        self.assertEqual(comparison['state'], 'NOT_COMPARABLE')
        self.assertIn('cache_status', comparison['changed_context'])
        self.assertIsNone(comparison['total_delta_s'])

    def test_unknown_cache_enum_is_preserved_but_not_qualified(self):
        self.before['response_headers']['x-vercel-cache'] = 'FUTURE_CACHE_STATE'
        self.after['response_headers']['x-vercel-cache'] = 'FUTURE_CACHE_STATE'
        view = self.view()
        self.assertEqual(view['cache_status'], {'state': 'UNKNOWN_VALUE', 'value': 'FUTURE_CACHE_STATE'})
        self.assertIn('cache_status_unknown_value', view['issues'])
        self.assertFalse(view['comparison_ready'])
        self.assertEqual(self.compare()['state'], 'NOT_COMPARABLE')

    def test_documented_cache_states_are_accepted_individually(self):
        for value in latency.CACHE_STATUSES:
            with self.subTest(value=value):
                self.before['response_headers']['x-vercel-cache'] = value
                self.assertEqual(self.view()['cache_status']['state'], 'KNOWN')

    def test_missing_and_conflicting_cache_headers_stay_unknown(self):
        self.before['response_headers'] = {}
        self.assertFalse(self.view()['comparison_ready'])
        self.before['response_headers'] = {'x-vercel-cache': 'MISS', 'X-Vercel-Cache': 'HIT'}
        self.assertEqual(self.view()['cache_status']['state'], 'MISSING')

    def test_timeout_keeps_elapsed_total_without_zero_phase_claim(self):
        view = self.view(self.bundle['captures'][3])
        self.assertEqual(view['transport_state'], 'TIMEOUT')
        self.assertEqual(view['phase_state'], 'INCOMPLETE_TRANSFER')
        self.assertEqual(Decimal(view['cumulative_s']['time_total']), 2)
        self.assertIsNone(view['phase_s'])
        self.assertFalse(view['comparison_ready'])

    def test_timeout_after_http_200_is_still_failed_transfer(self):
        self.before['command']['exit_code'] = 28
        self.before['metrics']['exitcode'] = 28
        view = self.view()
        self.assertEqual(view['http_state'], 'EXPECTED_STATUS')
        self.assertEqual(view['transport_state'], 'TIMEOUT')
        self.assertIsNone(view['phase_s'])

    def test_tls_failure_is_not_an_http_error(self):
        view = self.view(self.bundle['captures'][4])
        self.assertEqual(view['transport_state'], 'TLS_FAILURE')
        self.assertEqual(view['tls_state'], 'FAILED')
        self.assertIsNone(view['http_status'])
        self.assertEqual(view['http_state'], 'UNKNOWN')

    def test_http_error_can_have_successful_transport_and_tls(self):
        self.before['metrics']['response_code'] = 503
        view = self.view()
        self.assertEqual(view['transport_state'], 'TRANSFER_COMPLETED')
        self.assertEqual(view['tls_state'], 'VERIFIED_FINAL_CONNECTION')
        self.assertEqual(view['http_state'], 'HTTP_ERROR')
        self.assertFalse(view['comparison_ready'])

    def test_tls_verification_disabled_is_not_verified_by_zero_result(self):
        self.before['command']['tls_verify_enabled'] = False
        self.assertEqual(self.view()['tls_state'], 'VERIFICATION_DISABLED')
        self.assertFalse(self.view()['comparison_ready'])

    def test_plain_http_has_no_tls_duration(self):
        view = self.view(self.bundle['captures'][7])
        self.assertEqual(view['tls_state'], 'NOT_APPLICABLE')
        self.assertIsNone(view['phase_s']['secure_setup_s'])
        self.assertEqual(Decimal(view['phase_s']['wait_after_connection_ready_s']), Decimal('.02'))

    def test_plain_http_cannot_hide_nonzero_or_impossible_tls_timing(self):
        plain = deepcopy(self.bundle['captures'][7])
        for value in [5, 0.02]:
            with self.subTest(time_appconnect=value):
                plain['metrics']['time_appconnect'] = value
                view = self.view(plain)
                self.assertFalse(view['comparison_ready'])
                self.assertEqual(view['phase_state'], 'INCONSISTENT_CUMULATIVE_TIMINGS')
                self.assertIsNone(view['phase_s'])

    def test_redirect_totals_are_not_single_hop_phases(self):
        view = self.view(self.bundle['captures'][5])
        self.assertEqual(view['phase_state'], 'MULTI_HOP')
        self.assertIsNone(view['phase_s'])
        self.assertEqual(view['deployment_identity'], 'MISMATCH')

    def test_nonzero_redirect_time_prevents_false_no_redirect_flag(self):
        self.before['metrics']['time_redirect'] = 0.1
        self.assertEqual(self.view()['phase_state'], 'MULTI_HOP')

    def test_reused_connection_does_not_mean_free_new_tls_handshake(self):
        view = self.view(self.bundle['captures'][6])
        self.assertEqual(view['phase_state'], 'REUSED_CONNECTION')
        self.assertIsNone(view['phase_s'])
        self.assertFalse(view['comparison_ready'])

    def test_unknown_connection_or_redirect_count_prevents_decomposition(self):
        for key in ('num_connects', 'num_redirects'):
            with self.subTest(key=key):
                self.setUp()
                self.before['metrics'].pop(key)
                self.assertEqual(self.view()['phase_state'], 'UNKNOWN_REDIRECT_OR_CONNECTION_CONTEXT')

    def test_http3_is_not_interpreted_as_tcp_then_tls(self):
        self.before['metrics']['http_version'] = '3'
        self.assertEqual(self.view()['phase_state'], 'UNSUPPORTED_OR_UNKNOWN_PROTOCOL')
        self.assertIsNone(self.view()['phase_s'])

    def test_nonmonotonic_cumulative_times_are_not_clamped(self):
        self.before['metrics']['time_appconnect'] = 0.02
        self.assertEqual(self.view()['phase_state'], 'INCONSISTENT_CUMULATIVE_TIMINGS')
        self.assertIsNone(self.view()['phase_s'])

    def test_missing_invalid_or_excessive_timing_is_unknown_not_zero(self):
        for value in [None, -1, True, 'NaN', '1e1000000000', '1e-1000000000', '86401', '0.0000001']:
            with self.subTest(value=value):
                self.before['metrics']['time_total'] = value
                view = self.view()
                self.assertIsNone(view['cumulative_s']['time_total'])
                self.assertIsNone(view['phase_s'])
                self.assertFalse(view['comparison_ready'])

    def test_unknown_units_or_httpstat_visual_profile_are_not_assumed_seconds(self):
        self.before['time_unit'] = 'milliseconds'
        self.assertEqual(self.view()['phase_state'], 'UNKNOWN_TIMINGS')
        self.setUp()
        self.before['command']['instrument'] = 'httpstat-visual'
        self.assertEqual(self.view()['phase_state'], 'UNKNOWN_TIMINGS')

    def test_missing_process_exit_cannot_be_replaced_by_http_status(self):
        self.before['command'].pop('exit_code')
        self.assertEqual(self.view()['transport_state'], 'UNKNOWN_EXIT')
        self.assertFalse(self.view()['comparison_ready'])

    def test_raw_exitcode_must_match_process_exit_with_same_type(self):
        for value in [28, False, 0.0, '0']:
            with self.subTest(value=value):
                self.before['metrics']['exitcode'] = value
                self.assertIn('writeout_and_process_exit_conflict', self.view()['issues'])
                self.assertFalse(self.view()['comparison_ready'])

    def test_url_alone_does_not_establish_deployment_identity(self):
        self.before['deployment_resolution']['evidence'] = None
        self.assertEqual(self.view()['deployment_identity'], 'UNKNOWN')
        self.before['response_headers']['x-vercel-id'] = 'iad1::fixture-request'
        self.assertFalse(self.view()['comparison_ready'])

    def test_alias_is_not_a_pinned_logical_deployment(self):
        self.before['deployment_resolution']['mode'] = 'production_alias'
        self.assertEqual(self.view()['deployment_identity'], 'NOT_PINNED')
        self.assertEqual(self.compare()['state'], 'NOT_COMPARABLE')

    def test_wrong_deployment_or_changed_effective_url_is_mismatch(self):
        self.before['deployment_resolution']['deployment_id'] = 'dpl_other'
        self.assertEqual(self.view()['deployment_identity'], 'MISMATCH')
        self.setUp()
        self.before['metrics']['url_effective'] = 'https://other.example.test/health'
        self.assertEqual(self.view()['deployment_identity'], 'MISMATCH')

    def test_stale_and_future_resolution_evidence_are_rejected(self):
        for value in ['2026-12-22T11:58:00Z', '2026-12-22T12:00:01Z']:
            with self.subTest(value=value):
                self.before['deployment_resolution']['observed_at'] = value
                self.assertEqual(self.view()['deployment_identity'], 'STALE_OR_FUTURE_RESOLUTION')

    def test_equivalent_offsets_keep_timestamp_evidence(self):
        self.before['observed_at'] = '2026-12-22T17:00:00+05:00'
        self.assertEqual(self.view()['observed_at'], '2026-12-22T12:00:00.000000Z')
        self.assertTrue(self.view()['comparison_ready'])

    def test_network_proxy_protocol_and_request_profiles_partition_comparisons(self):
        for group, key, value in [('client', 'vantage_id', 'region-b'), ('client', 'proxy_profile', 'proxy-b'), ('client', 'address_family', 'IPv6'), ('request', 'profile', 'different-request'), ('command', 'version', 'different-tool')]:
            with self.subTest(group=group, key=key):
                self.setUp()
                self.after[group][key] = value
                self.assertEqual(self.compare()['state'], 'NOT_COMPARABLE')

    def test_same_url_but_different_deployment_ids_are_not_comparable(self):
        self.after['scope']['deployment_id'] = 'dpl_after'
        self.after['deployment_resolution']['deployment_id'] = 'dpl_after'
        self.assertTrue(self.view(self.after)['comparison_ready'])
        self.assertIn('deployment_id', self.compare()['changed_context'])

    def test_same_capture_or_older_sample_is_not_a_later_measurement(self):
        self.after['capture_id'] = self.before['capture_id']
        self.assertIn('same_capture', self.compare()['reasons'])
        self.setUp()
        self.after['observed_at'] = self.before['observed_at']
        self.assertIn('later_observation_not_confirmed', self.compare()['reasons'])

    def test_private_url_values_are_not_copied_into_output(self):
        self.before['metrics']['url_effective'] = 'https://user:PRIVATE_SECRET@example.test/health?token=PRIVATE_QUERY'
        view = self.view()
        self.assertIsNone(view['context']['url'])
        self.assertNotIn('PRIVATE_', json.dumps(view))
        self.assertFalse(view['comparison_ready'])

    def test_identical_capture_reread_not_counted_as_another_probe(self):
        self.bundle['captures'].append(deepcopy(self.before))
        report = latency.analyze(self.bundle)
        self.assertEqual(len(report['captures']), len(BASE['captures']))
        self.assertEqual(report['duplicate_captures_ignored'], ['miss-before'])

    def test_process_exit_boolean_vs_number_is_capture_conflict(self):
        other = deepcopy(self.before)
        other['command']['exit_code'] = False
        self.bundle['captures'].append(other)
        with self.assertRaises(ValueError):
            latency.analyze(self.bundle)

    def test_real_local_cli_reports_unqualified_captures_without_live_pass(self):
        result = subprocess.run([sys.executable, '-B', str(HERE / 'diagnose.py'), 'latency', str(HERE / 'fixtures' / 'latency.json')], capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['live_qualification'], 'NOT_RUN')
        self.assertEqual(report['captures'][3]['transport_state'], 'TIMEOUT')
        self.assertEqual(report['comparisons'][1]['state'], 'NOT_COMPARABLE')


if __name__ == '__main__':
    unittest.main()
