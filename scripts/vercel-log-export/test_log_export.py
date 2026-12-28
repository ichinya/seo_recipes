import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import log_export as logs

HERE = Path(__file__).parent
FIXTURES = HERE / 'fixtures'
MANIFEST = json.loads((FIXTURES / 'manifest.json').read_text())
sys.path.insert(0, str(HERE.parent / 'vercel-observability-regression'))
from alerts import deduplicate_attempts
ALERT = json.loads((HERE.parent / 'vercel-observability-regression' / 'fixtures.json').read_text())['alerts']['receipt']


class LogExportTests(unittest.TestCase):
    def setUp(self):
        self.manifest = copy.deepcopy(MANIFEST)
        self.files = {p.name: p.read_bytes() for p in FIXTURES.glob('*.jsonl')}

    def capture(self, name):
        return next(c for c in self.manifest['captures'] if c['capture_id'] == name)

    def report(self):
        return logs.analyze(self.manifest, self.files.__getitem__)

    def page(self, name):
        return next(c for c in self.report()['captures'] if c['capture_id'] == name)

    def query(self, name):
        return next(q for q in self.report()['queries'] if q['query_id'] == name)

    def read_rows(self, name, stream='stdout'):
        return logs.json_lines(self.files[self.capture(name)[stream]['path']])

    def write(self, name, rows, stream='stdout', body=None):
        descriptor = self.capture(name)[stream]
        body = body if body is not None else b''.join((json.dumps(row, ensure_ascii=False) + '\n').encode() for row in rows)
        self.files[descriptor['path']] = body
        descriptor['sha256'] = hashlib.sha256(body).hexdigest()

    def summary(self, name, mutate):
        stream = 'stderr' if self.capture(name)['records_only'] else 'stdout'
        rows = self.read_rows(name, stream)
        mutate(next(row for row in rows if row.get('type') == 'summary'))
        self.write(name, rows, stream)

    def records(self, name, mutate):
        rows = self.read_rows(name)
        for row in rows:
            if self.capture(name)['records_only']:
                mutate(row)
            elif row.get('type') in logs.SOURCE_TYPES.values():
                mutate(row['data'])
        self.write(name, rows)

    def cli(self, manifest=None, extra=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, body in self.files.items():
                (root / name).write_bytes(body)
            (root / 'manifest.json').write_text(json.dumps(manifest or self.manifest))
            if extra:
                extra(root)
            return subprocess.run([sys.executable, '-B', str(HERE / 'log_export.py'), str(root / 'manifest.json')], capture_output=True, timeout=10)

    def test_synthetic_profile_reads_all_three_sources(self):
        report = self.report()
        self.assertEqual(report['capture_state'], 'CAPTURED_QUERIES')
        self.assertEqual(report['observed_records'], {'runtime': 3, 'requests': 3, 'function-invocations': 5})
        self.assertEqual(report['live_qualification'], 'NOTRUN')

    def test_terminal_cursor_never_proves_population_or_billing(self):
        report = self.report()
        self.assertIsNone(report['billing_events'])
        for query in report['queries']:
            self.assertEqual(query['pagination_state'], 'EXHAUSTED')
            self.assertEqual(query['population_completeness'], 'NOT_ESTABLISHED')
            self.assertIsNone(query['population_count'])

    def test_empty_capture_counts_observations_only(self):
        rows = self.read_rows('runtime')
        self.write('runtime', [rows[-1]])
        self.summary('runtime', lambda s: s.update(recordsReturned=0))
        query = self.query('runtime')
        self.assertEqual(query['observed_records'], 0)
        self.assertEqual(query['capture_state'], 'CAPTURED_QUERY')
        self.assertIsNone(query['population_count'])

    def test_equal_timestamp_boundary_repeat_is_retained(self):
        groups = self.report()['correlation']['request_groups']
        request = next(g for g in groups if g['request_id'] == 'request-a')
        self.assertEqual(len(request['requests']), 2)
        self.assertNotEqual(request['requests'][0], request['requests'][1])

    def test_identical_runtime_lines_are_two_observations(self):
        records = self.page('runtime')['records']
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]['fields'], records[1]['fields'])
        self.assertNotEqual(records[0]['observation'], records[1]['observation'])

    def test_one_request_can_have_several_invocations(self):
        request = next(g for g in self.report()['correlation']['request_groups'] if g['request_id'] == 'request-a')
        self.assertEqual(len(request['function-invocations']), 2)
        self.assertEqual(request['relation'], 'SHARED_REQUEST_ID_ONLY')

    def test_fluid_can_share_invocation_between_requests(self):
        invocation = next(g for g in self.report()['correlation']['invocation_groups'] if g['invocation_id'] == 'fluid-shared')
        self.assertEqual(invocation['request_ids'], ['request-a', 'request-b'])
        self.assertEqual(len(invocation['records']), 2)
        self.assertEqual(self.report()['correlation']['causality'], 'NOT_ESTABLISHED')

    def test_background_without_http_request_is_valid_observation(self):
        report = self.report()
        row = self.page('invocations')['records'][3]
        self.assertEqual(row['fields']['httpStatus']['state'], 'MISSING')
        self.assertEqual(row['issues'], [])
        self.assertIn('BACKGROUND_WITHOUT_REQUEST_ID', [u['reason'] for u in report['correlation']['unlinked']])

    def test_http_200_does_not_override_invocation_timeout(self):
        row = self.page('invocations')['records'][4]
        self.assertEqual(row['fields']['httpStatus']['value'], 200)
        self.assertEqual(row['invocation_outcome'], 'REPORTED_ERROR')

    def test_negative_one_measure_is_unknown_but_zero_is_real(self):
        row = self.page('invocations')['records'][0]
        self.assertEqual(row['fields']['peakMemoryMb'], {'state': 'NOT_RECORDED', 'value': None})
        self.assertEqual(row['fields']['functionCpuTimeMs'], {'state': 'PRESENT', 'value': 0})
        self.records('invocations', lambda r: r.update(functionDurationMs=-0.5))
        self.assertEqual(self.page('invocations')['records'][0]['fields']['functionDurationMs']['state'], 'INVALID')

    def test_missing_error_code_does_not_mean_success(self):
        self.records('invocations', lambda r: r.pop('errorCode', None))
        self.assertEqual(self.page('invocations')['records'][0]['invocation_outcome'], 'UNKNOWN')

    def test_null_missing_and_excluded_remain_distinct(self):
        self.assertEqual(logs.field({'x': None}, 'x', None)['state'], 'NULL')
        self.assertEqual(logs.field({}, 'x', None)['state'], 'MISSING')
        self.assertEqual(logs.field({}, 'x', ['y'])['state'], 'EXCLUDED')

    def test_projection_does_not_restore_ids_from_manifest(self):
        row = self.page('projected-runtime')['records'][0]
        self.assertEqual(row['fields']['projectId']['state'], 'EXCLUDED')
        self.assertEqual(row['fields']['requestId']['state'], 'EXCLUDED')
        self.assertIn({'capture_id': 'projected-runtime', 'ordinal': 0, 'reason': 'UNKNOWN_SCOPE_TIME_OR_REQUEST_ID'}, self.report()['correlation']['unlinked'])

    def test_unknown_selected_scope_prevents_join(self):
        self.capture('runtime')['scope']['project_id'] = None
        self.assertIn('scope_unknown', self.page('runtime')['issues'])
        self.assertEqual(len([r for r in self.report()['correlation']['unlinked'] if r['capture_id'] == 'runtime']), 2)

    def test_project_environment_and_deployment_boundaries_do_not_join(self):
        for local, api in [('project_id', 'projectId'), ('environment', 'environment'), ('deployment_id', 'deploymentId')]:
            with self.subTest(field=api):
                self.setUp()
                self.capture('invocations')['scope'][local] = 'other'
                self.records('invocations', lambda r: r.update({api: 'other'}))
                groups = [g for g in self.report()['correlation']['request_groups'] if g['request_id'] == 'request-a']
                self.assertEqual(len(groups), 2)

    def test_record_scope_conflict_is_incomplete_and_unlinked(self):
        self.records('runtime', lambda r: r.update(environment='preview'))
        self.assertIn('record_scope_mismatch', self.page('runtime')['issues'])
        self.assertEqual(self.query('runtime')['capture_state'], 'INCOMPLETE_EVIDENCE')
        self.assertFalse(any(g['runtime'] for g in self.report()['correlation']['request_groups']))

    def test_duplicate_local_capture_is_read_once(self):
        self.manifest['captures'].append(copy.deepcopy(self.capture('runtime')))
        report = self.report()
        self.assertEqual(report['duplicate_captures_ignored'], ['runtime'])
        self.assertEqual(report['observed_records']['runtime'], 3)

    def test_conflicting_local_capture_identity_fails(self):
        other = copy.deepcopy(self.capture('runtime'))
        other['filter'] = 'level:error'
        self.manifest['captures'].append(other)
        with self.assertRaises(ValueError):
            self.report()

    def test_distinct_captures_with_same_data_are_not_event_deduplicated(self):
        other = copy.deepcopy(self.capture('runtime'))
        other.update(capture_id='runtime-repeated-read', query_id='another-query')
        self.manifest['captures'].append(other)
        report = self.report()
        self.assertEqual(report['observed_records']['runtime'], 5)
        self.assertEqual(report['correlation']['event_deduplication'], 'NOT_PERFORMED')

    def test_alert_helper_also_deduplicates_capture_not_delivery_retry(self):
        retry = {**copy.deepcopy(ALERT), 'attempt_id': 'receiver-capture-2'}
        attempts = deduplicate_attempts([ALERT, copy.deepcopy(ALERT), retry])
        self.assertEqual(len(attempts), 2)
        self.assertEqual(attempts[0]['delivery_id'], attempts[1]['delivery_id'])
        self.assertNotEqual(attempts[0]['attempt_id'], attempts[1]['attempt_id'])

    def test_invalid_utf8_after_valid_line_fails_whole_capture(self):
        body = self.files[self.capture('runtime')['stdout']['path']] + b'\xff\n'
        self.write('runtime', None, body=body)
        with self.assertRaises(ValueError):
            self.report()

    def test_invalid_ndjson_does_not_silently_drop_lines(self):
        for body in [b'{}\n{', b'{}\n\n', b'{"x":1,"x":2}\n', b'{"x":NaN}\n', b'{"x":1e999}\n', b'[]\n']:
            with self.subTest(body=body), self.assertRaises(ValueError):
                logs.json_lines(body)

    def test_crlf_and_unicode_inside_json_are_supported(self):
        self.assertEqual(logs.json_lines('{"text":"тест\u2028строки"}\r\n'.encode()), [{'text': 'тест\u2028строки'}])

    def test_digest_conflict_fails_before_interpretation(self):
        self.files[self.capture('runtime')['stdout']['path']] += b' '
        with self.assertRaises(ValueError):
            self.report()

    def test_absolute_and_parent_artifact_paths_are_rejected(self):
        for name in ['/tmp/private', '../private', 'dir\\private', 'C:/private', 'C:private', '//host/share']:
            with self.subTest(name=name):
                self.capture('runtime')['stdout']['path'] = name
                with self.assertRaises(ValueError):
                    self.report()

    def test_local_size_record_and_capture_budgets_are_enforced(self):
        for constant, budget in [('MAX_FILE_BYTES', 8), ('MAX_TOTAL_BYTES', 8), ('MAX_RECORDS', 1), ('MAX_CAPTURES', 1)]:
            with self.subTest(constant=constant), patch.object(logs, constant, budget), self.assertRaises(ValueError):
                self.report()

    def test_flags_need_confirmed_supported_cli_version(self):
        for version, issue in [('69.5.0', 'output_modifiers_before_69_6_0'), (None, 'cli_version_unknown')]:
            with self.subTest(version=version):
                self.capture('invocations')['cli_version'] = version
                self.assertIn(issue, self.page('invocations')['issues'])

    def test_equivalent_offsets_normalize_to_same_instant(self):
        self.assertEqual(logs.timestamp('2026-12-20T17:00:00+05:00'), logs.timestamp('2026-12-20T12:00:00Z'))
        self.assertEqual(logs.utc(logs.timestamp('2026-12-20T12:00:00.1Z')), '2026-12-20T12:00:00.100000Z')

    def test_naive_unknown_or_invalid_offset_is_rejected(self):
        for value in ['2026-12-20T12:00:00', '2026-12-20T12:00:00-00:00', '2026-12-20T12:00:00+01:60', '2026-12-20T12:00:00Z\n']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                logs.timestamp(value)

    def test_timestamp_unit_must_be_explicit(self):
        epoch_ms = int(logs.timestamp('2026-12-20T12:30:00Z').timestamp() * 1000)
        self.records('runtime', lambda r: r.update(timestamp=epoch_ms))
        self.assertIn('record_timestamp_invalid', self.page('runtime')['issues'])
        self.capture('runtime')['timestamp_encoding'] = 'epoch_ms'
        self.assertEqual(self.page('runtime')['records'][0]['fields']['timestamp']['value'], '2026-12-20T12:30:00.000000Z')

    def test_window_start_is_inclusive_and_end_exclusive(self):
        self.records('runtime', lambda r: r.update(timestamp='2026-12-20T12:00:00Z'))
        self.assertNotIn('record_outside_requested_window', self.page('runtime')['issues'])
        self.records('runtime', lambda r: r.update(timestamp='2026-12-20T13:00:00Z'))
        self.assertIn('record_outside_requested_window', self.page('runtime')['issues'])

    def test_capture_before_query_end_is_not_complete(self):
        self.capture('runtime')['captured_at'] = '2026-12-20T12:30:00Z'
        self.assertIn('window_or_capture_time_unknown', self.page('runtime')['issues'])

    def test_missing_stderr_loses_records_only_metadata(self):
        self.capture('invocations')['stderr'] = None
        page = self.page('invocations')
        self.assertIn('stderr_not_captured', page['issues'])
        self.assertIn('summary_missing_or_ambiguous', page['issues'])
        self.assertEqual(page['observed_records'], 5)
        self.assertEqual(self.query('invocations')['pagination_state'], 'UNKNOWN')

    def test_summary_record_count_must_match_raw_capture(self):
        self.summary('invocations', lambda s: s.update(recordsReturned=4))
        self.assertIn('summary_record_count_mismatch', self.page('invocations')['issues'])

    def test_no_summary_is_unknown_even_for_empty_stdout(self):
        self.write('runtime', [])
        self.assertIn('summary_missing_or_ambiguous', self.page('runtime')['issues'])
        self.assertEqual(self.query('runtime')['capture_state'], 'INCOMPLETE_EVIDENCE')

    def test_unknown_envelope_is_not_treated_as_an_empty_capture(self):
        self.write('runtime', [{'data': {'requestId': 'request-a'}}])
        with self.assertRaises(ValueError):
            self.report()

    def test_records_only_reads_summary_and_warnings_from_stderr(self):
        rows = self.read_rows('invocations', 'stderr')
        self.write('invocations', [{'type': 'warning', 'reason': 'limit_clamped', 'message': 'Synthetic warning'}] + rows, 'stderr')
        self.assertEqual(self.page('invocations')['warnings'], ['limit_clamped'])
        self.assertEqual(self.query('invocations')['capture_state'], 'CAPTURED_QUERY')

    def test_records_only_does_not_accept_typed_event_envelope(self):
        self.write('invocations', [{'type': 'invocation', 'data': self.read_rows('invocations')[0]}])
        with self.assertRaises(ValueError):
            self.report()

    def test_typed_source_mismatch_fails(self):
        rows = self.read_rows('runtime')
        rows[0]['type'] = 'request'
        self.write('runtime', rows)
        with self.assertRaises(ValueError):
            self.report()

    def test_summary_mismatch_or_duplicate_is_incomplete(self):
        self.summary('runtime', lambda s: s['timeRange'].update(end='2026-12-20T14:00:00Z'))
        self.assertIn('summary_window_mismatch', self.page('runtime')['issues'])
        rows = self.read_rows('runtime')
        self.write('runtime', rows + [copy.deepcopy(rows[-1])])
        self.assertIn('summary_missing_or_ambiguous', self.page('runtime')['issues'])

    def test_missing_pagination_is_unknown(self):
        self.summary('runtime', lambda s: s.pop('pagination'))
        self.assertIn('pagination_unknown', self.page('runtime')['issues'])
        self.assertEqual(self.query('runtime')['pagination_state'], 'UNKNOWN')

    def test_terminal_cursor_with_next_is_inconsistent(self):
        self.summary('runtime', lambda s: s['pagination'].update(next='unexpected'))
        self.assertIn('pagination_inconsistent', self.page('runtime')['issues'])

    def test_has_more_requires_continuation_evidence(self):
        self.manifest['captures'].remove(self.capture('requests-1'))
        self.assertIn('more_pages_available', self.query('requests-window')['issues'])
        self.assertEqual(self.query('requests-window')['pagination_state'], 'MORE_AVAILABLE')

    def test_missing_prefix_or_wrong_cursor_cannot_exhaust_query(self):
        self.capture('requests-0')['cursor_in'] = 'unseen-prefix'
        self.capture('requests-1')['cursor_in'] = 'wrong-next'
        query = self.query('requests-window')
        self.assertIn('cursor_chain_mismatch', query['issues'])
        self.assertEqual(query['pagination_state'], 'UNKNOWN')

    def test_page_gap_is_incomplete(self):
        self.capture('requests-1')['page_index'] = 2
        self.assertIn('page_sequence_incomplete_or_duplicated', self.query('requests-window')['issues'])

    def test_cursor_loop_is_detected(self):
        self.summary('requests-1', lambda s: s['pagination'].update(hasMore=True, next='synthetic-opaque-next'))
        self.assertIn('cursor_loop', self.query('requests-window')['issues'])

    def test_changed_query_context_cannot_claim_exhaustion(self):
        self.capture('requests-1')['filter'] = 'httpStatus >= 500'
        query = self.query('requests-window')
        self.assertIn('query_context_changed', query['issues'])
        self.assertEqual(query['pagination_state'], 'UNKNOWN')

    def test_projection_change_between_pages_is_visible(self):
        self.capture('requests-1')['fields'] = ['timestamp', 'projectId']
        query = self.query('requests-window')
        self.assertIn('output_profile_changed_between_pages', query['issues'])
        self.assertIn('projection_manifest_mismatch', query['issues'])

    def test_excluded_interval_and_stream_gap_keep_evidence_partial(self):
        self.summary('invocations', lambda s: s.update(excludedIntervals=[{'start': '2026-12-20T12:00:00Z', 'end': '2026-12-20T12:05:00Z'}]))
        rows = self.read_rows('invocations', 'stderr')
        self.write('invocations', [{'type': 'warning', 'reason': 'stream_gap'}] + rows, 'stderr')
        issues = self.page('invocations')['issues']
        self.assertIn('excluded_intervals_present', issues)
        self.assertIn('stream_gap_warning', issues)

    def test_retention_missing_and_outside_window_are_not_zero(self):
        self.capture('runtime')['retention'] = None
        self.assertEqual(self.page('runtime')['retention_state'], 'UNKNOWN')
        self.capture('runtime')['retention'] = {'available_since': '2026-12-20T12:30:00Z', 'evidence': 'Synthetic shorter window'}
        self.assertEqual(self.page('runtime')['retention_state'], 'OUTSIDE_AVAILABLE_WINDOW')
        self.assertEqual(self.page('runtime')['observed_records'], 2)

    def test_runtime_truncation_is_incomplete_despite_terminal_cursor(self):
        self.records('runtime', lambda r: r.update(truncated=True))
        self.assertIn('runtime_record_truncated', self.page('runtime')['issues'])
        self.assertEqual(self.query('runtime')['capture_state'], 'INCOMPLETE_EVIDENCE')

    def test_cli_error_after_partial_stdout_preserves_partial_state(self):
        self.capture('runtime')['stderr'] = {'path': 'failure.stderr.jsonl'}
        self.write('runtime', [{'status': 'error', 'reason': 'query_failed'}], 'stderr')
        self.capture('runtime')['exit_code'] = 1
        page = self.page('runtime')
        self.assertEqual(page['observed_records'], 2)
        self.assertIn('command_did_not_confirm_success', page['issues'])
        self.assertIn('cli_error_document', page['issues'])

    def test_cli_success_is_local_capture_result_not_live_pass(self):
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['live_qualification'], 'NOTRUN')
        self.assertEqual(report['population_completeness'], 'NOT_ESTABLISHED')

    def test_cli_partial_result_exits_two_with_unknowns(self):
        self.capture('invocations')['stderr'] = None
        result = self.cli()
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)['capture_state'], 'INCOMPLETE_EVIDENCE')

    def test_cli_invalid_input_exits_one_without_partial_or_private_payload(self):
        self.write('runtime', None, body=b'{"private":"do-not-echo"}\n\xff')
        result = self.cli()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b'')
        self.assertNotIn(b'do-not-echo', result.stderr)

    def test_cli_rejects_artifact_symlink_escaping_manifest_directory(self):
        descriptor = self.capture('runtime')['stdout']
        with tempfile.TemporaryDirectory() as directory:
            outside = Path(directory) / 'capture.jsonl'
            outside.write_bytes(self.files[descriptor['path']])
            def replace(root):
                target = root / descriptor['path']
                target.unlink()
                target.symlink_to(outside)
            result = self.cli(extra=replace)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b'')


if __name__ == '__main__':
    unittest.main()
