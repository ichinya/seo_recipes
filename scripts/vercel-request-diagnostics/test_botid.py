from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import botid
from evidence import load_cdn, load_json

HERE = Path(__file__).parent
BASE = load_json(HERE / 'fixtures' / 'botid.json')
CDN = load_cdn(HERE / 'fixtures' / 'cdn-manifest.json')


class BotIDTests(unittest.TestCase):
    def setUp(self):
        self.bundle = deepcopy(BASE)
        self.first = self.bundle['captures'][0]

    def report(self, cdn=CDN):
        return botid.analyze(self.bundle, cdn)

    def view(self):
        return self.report()['checks'][0]

    def test_is_bot_controls_branch_for_every_category(self):
        for category in sorted(botid.KNOWN_CATEGORIES) + ['FutureEnum', '', 'passed']:
            for value, branch in [(True, 'BOT_BRANCH'), (False, 'NON_BOT_BRANCH')]:
                with self.subTest(category=category, is_bot=value):
                    self.first['sdk_result'].update(isBot=value, classificationCategory=category)
                    self.assertEqual(self.view()['application_branch'], branch)

    def test_future_category_preserves_original_value(self):
        self.first['sdk_result']['classificationCategory'] = 'Future Provider Category'
        self.assertEqual(self.view()['category'], {'state': 'UNKNOWN_VALUE', 'value': 'Future Provider Category'})

    def test_non_priority_missing_category_is_unavailable_not_passed(self):
        view = next(row for row in self.report()['checks'] if row['observation']['capture_id'] == 'botid-non-priority')
        self.assertEqual(view['category']['state'], 'MISSING')
        self.assertEqual(view['priority_eligibility'], 'NOT_ELIGIBLE')
        self.assertEqual(view['category_availability'], 'UNAVAILABLE_FOR_PROJECT')
        self.assertEqual(view['application_branch'], 'NON_BOT_BRANCH')

    def test_priority_does_not_invent_missing_category(self):
        self.first['sdk_result'].pop('classificationCategory')
        self.assertEqual(self.view()['priority_eligibility'], 'ELIGIBLE')
        self.assertEqual(self.view()['category_availability'], 'UNKNOWN')
        self.assertEqual(self.view()['application_branch'], 'BOT_BRANCH')

    def test_priority_needs_explicit_bool_and_evidence(self):
        for key, value in [('priority_project', None), ('priority_project', 1), ('priority_evidence', None)]:
            with self.subTest(key=key, value=value):
                self.setUp()
                self.first[key] = value
                self.assertEqual(self.view()['priority_eligibility'], 'UNKNOWN')

    def test_plan_name_is_not_priority_eligibility(self):
        self.first.pop('priority_project')
        self.first['plan'] = 'Enterprise'
        self.first['observability_plus'] = True
        self.assertEqual(self.view()['priority_eligibility'], 'UNKNOWN')

    def test_category_on_non_priority_is_retained_and_flagged(self):
        self.first['priority_project'] = False
        view = self.view()
        self.assertEqual(view['category']['value'], 'AutomationDetected')
        self.assertIn('category_present_on_reported_non_priority_project', view['issues'])

    def test_old_or_unknown_sdk_does_not_qualify_new_field(self):
        for value, issue in [('1.5.16', 'category_sdk_older_than_1_5_17'), ('1.5.17-beta.1', 'sdk_version_unknown')]:
            with self.subTest(version=value):
                self.first['sdk_version'] = value
                self.assertIn(issue, self.view()['issues'])

    def test_null_and_nonstring_category_are_distinct(self):
        for value, expected in [(None, 'NULL'), (7, 'INVALID'), ({'value': 'Passed'}, 'INVALID')]:
            with self.subTest(value=value):
                self.first['sdk_result']['classificationCategory'] = value
                self.assertEqual(self.view()['category']['state'], expected)
                self.assertEqual(self.view()['application_branch'], 'BOT_BRANCH')

    def test_is_bot_requires_boolean_without_category_fallback(self):
        for value in [1, 0, 'true', 'false', None]:
            with self.subTest(value=value):
                self.first['sdk_result']['isBot'] = value
                self.assertIsNone(self.view()['returned_is_bot'])
                self.assertEqual(self.view()['application_branch'], 'UNKNOWN')

    def test_category_verified_bot_is_not_identity_evidence(self):
        self.first['sdk_result']['classificationCategory'] = 'VerifiedBot'
        self.first['user_agent'] = 'Googlebot'
        view = self.view()
        self.assertEqual(view['verified_identity']['state'], 'UNKNOWN')
        self.assertIsNone(view['verified_identity']['name'])

    def test_verified_identity_fields_are_separate_from_check_category(self):
        self.first['sdk_result'].update(isVerifiedBot=True, verifiedBotName='synthetic-provider-bot', verifiedBotCategory='synthetic-role')
        view = self.view()
        self.assertEqual(view['verified_identity']['state'], 'PROVIDER_VERIFIED_BOT')
        self.assertEqual(view['verified_identity']['category'], 'synthetic-role')
        self.assertEqual(view['category']['value'], 'AutomationDetected')
        self.assertEqual(view['application_branch'], 'BOT_BRANCH')

    def test_verified_bool_without_name_does_not_invent_bot_name(self):
        self.first['sdk_result']['isVerifiedBot'] = True
        self.assertEqual(self.view()['verified_identity']['state'], 'PROVIDER_VERIFIED_BOT_NAME_UNKNOWN')

    def test_untrusted_client_payload_has_no_application_branch_or_cdn_join(self):
        self.first['result_origin'] = 'client_json'
        self.first['sdk_result'].update(isVerifiedBot=True, verifiedBotName='claimed-bot')
        view = self.view()
        self.assertEqual(view['application_branch'], 'UNKNOWN')
        self.assertEqual(view['verified_identity']['state'], 'UNKNOWN')
        self.assertEqual(view['cdn_correlation']['observations'], [])
        self.assertFalse(view['result_confirmed'])

    def test_development_default_false_does_not_prove_human(self):
        view = next(row for row in self.report()['checks'] if row['execution'] == 'development')
        self.assertFalse(view['returned_is_bot'])
        self.assertEqual(view['application_branch'], 'UNKNOWN')
        self.assertEqual(view['verified_identity']['state'], 'UNKNOWN')
        self.assertEqual(view['cdn_correlation']['observations'], [])

    def test_bypassed_is_recorded_without_overriding_verdict(self):
        self.first['sdk_result'].update(bypassed=True, classificationCategory='FirewallBypass')
        self.assertTrue(self.view()['bypassed'])
        self.assertEqual(self.view()['application_branch'], 'BOT_BRANCH')

    def test_all_matching_cdn_observations_survive(self):
        report = self.report()
        first, second = report['checks'][:2]
        self.assertEqual(len(first['cdn_correlation']['observations']), 2)
        self.assertEqual(first['cdn_correlation'], second['cdn_correlation'])
        self.assertNotEqual(first['observation'], second['observation'])
        self.assertIsNone(report['unique_http_operations'])
        self.assertEqual(report['counting_unit'], 'captured_result_observations_not_http_requests')

    def test_no_cdn_report_does_not_invent_zero_requests(self):
        report = self.report(cdn=None)
        self.assertEqual(report['cdn_capture_state'], 'NOT_SUPPLIED')
        self.assertEqual(report['checks'][0]['cdn_correlation']['relation'], 'UNCONFIRMED')
        self.assertIsNone(report['unique_http_operations'])

    def test_cdn_partial_coverage_remains_partial(self):
        cdn = deepcopy(CDN)
        cdn['capture_state'] = 'INCOMPLETE_EVIDENCE'
        report = self.report(cdn)
        self.assertEqual(report['cdn_capture_state'], 'INCOMPLETE_EVIDENCE')
        self.assertEqual(report['population_completeness'], 'NOT_ESTABLISHED')
        self.assertEqual(len(report['checks'][0]['cdn_correlation']['observations']), 2)

    def test_scope_and_window_boundaries_prevent_cdn_join(self):
        for key in ('team_id', 'project_id', 'environment', 'deployment_id'):
            with self.subTest(scope=key):
                self.setUp()
                self.first['scope'][key] = 'other'
                self.assertEqual(self.view()['cdn_correlation']['observations'], [])
        self.setUp()
        self.first['request_context']['window']['end'] = '2026-12-21T14:00:00Z'
        self.assertEqual(self.view()['cdn_correlation']['observations'], [])

    def test_missing_association_or_scope_evidence_prevents_join(self):
        self.first['request_context']['association_evidence'] = None
        self.assertEqual(self.view()['cdn_correlation']['observations'], [])
        self.setUp()
        self.first['scope_evidence'] = None
        self.assertEqual(self.view()['cdn_correlation']['observations'], [])

    def test_check_outside_window_cannot_join(self):
        self.first['request_context']['observed_at'] = '2026-12-21T13:00:00Z'
        self.assertEqual(self.view()['cdn_correlation']['observations'], [])
        self.assertIn('request_time_or_window_unknown', self.view()['issues'])

    def test_identical_capture_reread_is_ignored(self):
        self.bundle['captures'].append(deepcopy(self.first))
        report = self.report()
        self.assertEqual(report['observed_checks'], len(BASE['captures']))
        self.assertEqual(report['duplicate_captures_ignored'], ['botid-check-a'])

    def test_different_capture_ids_keep_repeated_check(self):
        other = deepcopy(self.first)
        other['capture_id'] = 'new-capture'
        self.bundle['captures'].append(other)
        self.assertEqual(self.report()['observed_checks'], len(BASE['captures']) + 1)

    def test_same_capture_isbot_boolean_vs_number_is_conflict(self):
        other = deepcopy(self.first)
        other['sdk_result']['isBot'] = 1
        self.bundle['captures'].append(other)
        with self.assertRaises(ValueError):
            self.report()

    def test_same_capture_priority_boolean_vs_number_is_conflict(self):
        other = deepcopy(self.first)
        other['priority_project'] = 1
        self.bundle['captures'].append(other)
        with self.assertRaises(ValueError):
            self.report()

    def test_secrets_and_unrelated_payload_are_not_copied_to_report(self):
        self.first['sdk_result'].update(classificationReason='PRIVATE_REASON', responseHeaders={'secret': 'PRIVATE_RESPONSE'})
        self.first.update(headers={'authorization': 'PRIVATE_AUTH', 'cookie': 'PRIVATE_COOKIE'}, body='PRIVATE_BODY')
        rendered = json.dumps(self.report())
        for marker in ('PRIVATE_REASON', 'PRIVATE_RESPONSE', 'PRIVATE_AUTH', 'PRIVATE_COOKIE', 'PRIVATE_BODY'):
            self.assertNotIn(marker, rendered)

    def test_real_local_cli_uses_existing_cdn_parser(self):
        result = subprocess.run([sys.executable, '-B', str(HERE / 'diagnose.py'), 'botid', str(HERE / 'fixtures' / 'botid.json'), '--cdn-manifest', str(HERE / 'fixtures' / 'cdn-manifest.json')], capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['live_qualification'], 'NOT_RUN')
        self.assertEqual(len(report['checks'][0]['cdn_correlation']['observations']), 2)

    def test_cli_invalid_json_is_not_an_empty_report(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'invalid.json'
            path.write_bytes(b'{"private":"SENTINEL"}\xff')
            result = subprocess.run([sys.executable, '-B', str(HERE / 'diagnose.py'), 'botid', str(path)], capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b'')
        self.assertNotIn(b'SENTINEL', result.stderr)


if __name__ == '__main__':
    unittest.main()
