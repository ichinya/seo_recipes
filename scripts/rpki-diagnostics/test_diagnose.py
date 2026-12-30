"""Synthetic operational evidence, not certificate or routing experiments."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from diagnose import analyze, compare, moment

HERE = Path(__file__).parent


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.before = json.loads((HERE / "fixtures/before.json").read_text())
        self.failed = json.loads((HERE / "fixtures/validator-failure.json").read_text())

    def test_examples_are_not_live_measurements(self):
        self.assertEqual(self.before["kind"], "synthetic-observation")
        self.assertEqual(self.before["qualification"], "NOTRUN")
        with patch("socket.create_connection", side_effect=AssertionError("offline only")):
            result = analyze(self.before)
        self.assertEqual(result["validator_consensus"], "Invalid")

    def test_lost_vrps_do_not_turn_invalid_into_valid(self):
        result = compare(self.before, self.failed)
        self.assertEqual(result["transition"], "UNVERIFIED_TRANSITION")
        self.assertEqual(result["origin_authorization_change"], "NOT_ESTABLISHED")
        for v in result["after"]["validators"]:
            self.assertEqual(v["reported_state"], "NotFound")
            self.assertEqual(v["reviewed_state"], "UNKNOWN")
            self.assertIn("empty_vrp_snapshot", v["reasons"])

    def test_healthy_observed_transitions_keep_notfound_distinct(self):
        scenarios = json.loads((HERE / "fixtures/scenarios.json").read_text())
        for case in scenarios["state_transitions"]:
            with self.subTest(case=case["id"]):
                before, after = copy.deepcopy(self.before), copy.deepcopy(self.before)
                after["evaluated_at"] = "2026-12-20T04:35:00Z"
                for v in before["validators"]:
                    v["reported_state"] = case["before"]
                for v in after["validators"]:
                    v["reported_state"] = case["after"]
                    v["measured_at"] = "2026-12-20T04:34:00Z"
                result = compare(before, after)
                self.assertEqual(result["transition"], case["expected"])
                self.assertFalse(result["after"]["automatic_policy_change"])

    def test_validator_disagreement_is_not_majority_approval(self):
        self.before["validators"][1]["reported_state"] = "NotFound"
        self.assertEqual(analyze(self.before)["validator_consensus"], "DISAGREEMENT")

    def test_same_implementation_twice_is_not_diversity(self):
        self.before["validators"][1]["implementation"] = self.before["validators"][0]["implementation"]
        self.assertEqual(analyze(self.before)["validator_consensus"], "INSUFFICIENT_EVIDENCE")

    def test_blank_or_cosmetically_different_implementations_are_not_diversity(self):
        for labels in ((" ", "  "), (" RP-A ", "rp-a")):
            with self.subTest(labels=labels):
                for v, label in zip(self.before["validators"], labels):
                    v["implementation"] = label
                self.assertEqual(analyze(self.before)["validator_consensus"], "INSUFFICIENT_EVIDENCE")
        self.before["validators"][0]["version"] = " "
        self.assertIn("implementation_unknown", analyze(self.before)["validators"][0]["reasons"])

    def test_nonstring_state_is_unknown(self):
        self.before["validators"][0]["reported_state"] = []
        self.assertEqual(analyze(self.before)["validator_consensus"], "INSUFFICIENT_EVIDENCE")

    def test_missing_expected_validator_cannot_be_substituted(self):
        self.before["validators"][1]["id"] = "unexpected"
        self.assertEqual(analyze(self.before)["validator_consensus"], "INSUFFICIENT_EVIDENCE")

    def test_duplicate_validator_observation_is_ambiguous(self):
        self.before["validators"].append(dict(self.before["validators"][0]))
        self.assertIn("missing_or_duplicate_observation", analyze(self.before)["validators"][0]["reasons"])

    def test_rtr_connection_does_not_make_old_data_current(self):
        for v in self.before["validators"]:
            v["measured_at"] = "2026-12-20T04:00:00Z"
            v["fetched_at"] = self.before["evaluated_at"]
        result = analyze(self.before)
        self.assertTrue(result["all_expected_rtr_established"])
        self.assertEqual(result["validator_consensus"], "INSUFFICIENT_EVIDENCE")
        self.assertEqual(result["validators"][0]["freshness"], "STALE")

    def test_data_freshness_boundary_is_explicit(self):
        self.before["validators"][0]["measured_at"] = "2026-12-20T04:15:00Z"
        self.assertEqual(analyze(self.before)["validators"][0]["freshness"], "FRESH")
        self.before["validators"][0]["measured_at"] = "2026-12-20T04:14:59Z"
        self.assertEqual(analyze(self.before)["validators"][0]["freshness"], "STALE")

    def test_future_or_timezone_free_measurement_is_unknown(self):
        for stamp, expected in (("2026-12-20T04:31:00Z", "FUTURE"), ("2026-12-20T04:29:00", "UNKNOWN"), (None, "UNKNOWN")):
            with self.subTest(stamp=stamp):
                self.before["validators"][0]["measured_at"] = stamp
                self.assertEqual(analyze(self.before)["validators"][0]["freshness"], expected)
                self.assertEqual(analyze(self.before)["validator_consensus"], "INSUFFICIENT_EVIDENCE")

    def test_fractional_seconds_keep_the_same_instant_and_legacy_parser_width(self):
        for digits in ("1", "12", "123", "1234", "12345", "123456"):
            with self.subTest(digits=digits), patch("diagnose.datetime", wraps=datetime) as parser:
                result = moment("2026-12-20T04:29:00." + digits + "Z")
                expected = "2026-12-20T04:29:00." + digits.ljust(6, "0") + "+00:00"
                self.assertEqual(result, datetime.fromisoformat(expected))
                self.assertEqual(parser.fromisoformat.call_args.args[0], expected)
                self.assertEqual(moment("2026-12-20t09:29:00." + digits + "+05:00"), result)

    def test_timestamp_precision_is_explicit_and_never_rounded(self):
        for stamp in ("2026-12-20T04:29:00.1234567Z", "2026-12-20T04:29Z", "2026-12-20T04:29:00.1"):
            with self.subTest(stamp=stamp), self.assertRaises(ValueError):
                moment(stamp)

    def test_zero_empty_and_failed_snapshots_are_not_trusted(self):
        for field, value in (("vrp_count", 0), ("vrp_count", True), ("vrp_count", -1), ("complete", False), ("health", "ERROR")):
            with self.subTest(field=field, value=value):
                sample = copy.deepcopy(self.before)
                sample["validators"][0][field] = value
                self.assertEqual(analyze(sample)["validator_consensus"], "INSUFFICIENT_EVIDENCE")

    def test_rtr_failure_remains_separate_from_validator_output(self):
        self.before["validators"][0]["rtr_state"] = "DISCONNECTED"
        result = analyze(self.before)
        self.assertEqual(result["validator_consensus"], "Invalid")
        self.assertFalse(result["all_expected_rtr_established"])

    def test_other_prefix_or_origin_is_not_the_same_route(self):
        self.before["validators"][0]["route"] = {"prefix": "198.51.100.0/24", "origin_asn": 64496}
        self.assertIn("route_mismatch", analyze(self.before)["validators"][0]["reasons"])
        self.failed["route"] = {"prefix": "192.0.2.0/24", "origin_asn": 64500}
        with self.assertRaisesRegex(ValueError, "same prefix"):
            compare(self.before, self.failed)

    def test_one_missing_collector_does_not_mean_global_outage(self):
        result = analyze(self.before)["bgp_visibility"]
        self.assertEqual((result["visible"], result["not_visible"]), (1, 1))
        self.assertEqual(result["global_reachability"], "NOT_ESTABLISHED")

    def test_unstable_or_incomplete_sessions_are_excluded(self):
        self.before["collectors"][0]["session"] = "RESET"
        self.before["collectors"][1]["complete"] = False
        result = analyze(self.before)["bgp_visibility"]
        self.assertEqual(result["stable_peer_observations"], 0)
        self.assertEqual(result["excluded"], 2)

    def test_repeated_peer_and_collector_do_not_inflate_visibility(self):
        self.before["collectors"].append(dict(self.before["collectors"][0]))
        result = analyze(self.before)["bgp_visibility"]
        self.assertEqual(result["stable_peer_observations"], 1)
        self.assertEqual(result["excluded"], 2)

    def test_other_routes_do_not_suppress_target_peer_or_change_its_cohort(self):
        for route in ({"prefix": "192.0.2.0/24", "origin_asn": 64500},
                      {"prefix": "198.51.100.0/24", "origin_asn": 64496}):
            with self.subTest(route=route):
                after = copy.deepcopy(self.before)
                after["evaluated_at"] = "2026-12-20T04:35:00Z"
                other = copy.deepcopy(after["collectors"][0])
                other["route"] = route
                after["collectors"].append(other)
                result = compare(self.before, after)
                bgp = result["after"]["bgp_visibility"]
                self.assertEqual((bgp["stable_peer_observations"], bgp["visible"], bgp["excluded"]), (2, 1, 1))
                self.assertFalse(result["context_changed"])

    def test_equivalent_implementation_labels_preserve_comparison_context(self):
        after = copy.deepcopy(self.before)
        after["evaluated_at"] = "2026-12-20T04:35:00Z"
        for v in after["validators"]:
            v["measured_at"] = "2026-12-20T04:34:00Z"
            v["reported_state"] = "NotFound"
        after["validators"][0]["implementation"] = " " + after["validators"][0]["implementation"].upper() + " "
        result = compare(self.before, after)
        self.assertFalse(result["context_changed"])
        self.assertEqual(result["transition"], "Invalid_TO_NotFound")

    def test_same_peer_asn_in_two_collectors_is_one_asn(self):
        self.before["collectors"][1]["peer_asn"] = self.before["collectors"][0]["peer_asn"]
        self.assertEqual(analyze(self.before)["bgp_visibility"]["peer_asn_count"], 1)

    def test_missing_visibility_is_not_false(self):
        del self.before["collectors"][0]["visible"]
        self.assertEqual(analyze(self.before)["bgp_visibility"]["excluded"], 1)

    def test_http_success_does_not_override_invalid_or_prove_causality(self):
        result = analyze(self.before)
        self.assertEqual(result["probes"][0]["result"], "EXPECTED_CONTENT_OBSERVED")
        self.assertEqual(result["validator_consensus"], "Invalid")
        self.assertEqual(result["causal_attribution"], "UNDETERMINED")

    def test_200_with_wrong_content_is_not_reachability_pass(self):
        self.before["probes"][0]["content_matches"] = False
        self.assertEqual(analyze(self.before)["probes"][0]["result"], "HTTP_RESPONSE_REQUIRES_REVIEW")

    def test_403_remains_an_http_response(self):
        self.before["probes"][0]["http_status"] = 403
        self.assertEqual(analyze(self.before)["probes"][0]["result"], "HTTP_RESPONSE_REQUIRES_REVIEW")

    def test_stage_failure_is_not_an_rpki_root_cause(self):
        self.before["probes"][0]["tls"] = "FAIL"
        result = analyze(self.before)
        self.assertEqual(result["probes"][0]["result"], "OBSERVED_STAGE_FAILURE")
        self.assertEqual(result["causal_attribution"], "UNDETERMINED")

    def test_unknown_probe_scope_and_stale_probe_do_not_pass(self):
        for field, value in (("source_asn", True), ("ip_version", "4"), ("measured_at", "2026-12-20T03:00:00Z")):
            with self.subTest(field=field):
                sample = copy.deepcopy(self.before)
                sample["probes"][0][field] = value
                self.assertEqual(analyze(sample)["probes"][0]["result"], "UNKNOWN")

    def test_invalid_budget_ids_and_routes_rejected(self):
        for field, value in (("max_age_seconds", True), ("max_age_seconds", 0), ("expected_validator_ids", ["a", "a"]), ("schema_version", 2)):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                analyze({**self.before, field: value})
        with self.assertRaises(ValueError):
            analyze({**self.before, "route": {"prefix": "192.0.2.1/24", "origin_asn": 64496}})

    def test_reversed_observation_order_rejected(self):
        with self.assertRaisesRegex(ValueError, "later"):
            compare(self.failed, self.before)

    def test_state_change_requires_new_measurements_from_every_validator(self):
        after = copy.deepcopy(self.before)
        after["evaluated_at"] = "2026-12-20T04:35:00Z"
        for v in after["validators"]:
            v["reported_state"] = "NotFound"
        for later_count in (0, 1):
            with self.subTest(later_count=later_count):
                if later_count:
                    after["validators"][0]["measured_at"] = "2026-12-20T04:34:00Z"
                result = compare(self.before, after)
                self.assertFalse(result["validator_measurements_advanced"])
                self.assertEqual(result["transition"], "UNVERIFIED_TRANSITION")

    def test_collector_and_probe_cohorts_are_comparison_boundaries(self):
        for collection, field, value in (("collectors", "collector", "other-rrc"),
                                          ("collectors", "peer_asn", 64500),
                                          ("probes", "source_asn", 64500),
                                          ("probes", "target", "other.example.test"),
                                          ("probes", "ip_version", 6)):
            with self.subTest(collection=collection, field=field):
                after = copy.deepcopy(self.before)
                after["evaluated_at"] = "2026-12-20T04:35:00Z"
                after[collection][0][field] = value
                result = compare(self.before, after)
                self.assertTrue(result["context_changed"])
                self.assertEqual(result["transition"], "UNVERIFIED_TRANSITION")
                self.assertEqual(result["after"]["probes"][0]["target"], after["probes"][0]["target"])

    def test_comparison_rejects_nonobject_inputs_before_accessing_fields(self):
        for malformed in (None, [], "invalid"):
            with self.subTest(value=malformed), self.assertRaisesRegex(ValueError, "object"):
                compare(malformed, self.before)

    def test_boolean_or_integer_prefix_cannot_become_an_ip_address(self):
        for prefix in (True, 1, None, " "):
            with self.subTest(prefix=prefix), self.assertRaisesRegex(ValueError, "prefix"):
                analyze({**self.before, "route": {"prefix": prefix, "origin_asn": 64496}})

    def test_malformed_previous_cli_returns_controlled_error(self):
        with tempfile.TemporaryDirectory() as directory:
            previous = Path(directory) / "null.json"
            previous.write_text("null")
            result = subprocess.run([sys.executable, "-B", str(HERE / "diagnose.py"),
                                     str(HERE / "fixtures/before.json"), "--previous", str(previous)],
                                    capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Invalid observation: snapshot must be an object", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_changed_validator_build_is_an_explicit_comparison_boundary(self):
        after = copy.deepcopy(self.before)
        after["evaluated_at"] = "2026-12-20T04:35:00Z"
        after["validators"][0]["version"] = "fixture-2"
        result = compare(self.before, after)
        self.assertTrue(result["context_changed"])
        self.assertEqual(result["transition"], "UNVERIFIED_TRANSITION")

    def test_ipv6_route_is_not_silently_compared_with_ipv4(self):
        route = {"prefix": "2001:db8::/32", "origin_asn": 64496}
        self.before["route"] = route
        for r in self.before["validators"] + self.before["collectors"]:
            r["route"] = route
        self.assertEqual(analyze(self.before)["validator_consensus"], "Invalid")
        with self.assertRaisesRegex(ValueError, "same prefix"):
            compare(self.before, self.failed)

    def test_cli_executes_comparison_without_network(self):
        result = subprocess.run([sys.executable, "-B", str(HERE / "diagnose.py"), str(HERE / "fixtures/validator-failure.json"),
                                 "--previous", str(HERE / "fixtures/before.json")], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout)["transition"], "UNVERIFIED_TRANSITION")


if __name__ == "__main__":
    unittest.main()
