import copy
import json
from pathlib import Path
import unittest

from alerts import audit_coverage, deduplicate_attempts, delivery_state, destination_report, timeline_durations

DATA = json.loads(Path(__file__).with_name("fixtures.json").read_text())
BASE = DATA["alerts"]


class AlertsTests(unittest.TestCase):
    def test_conflicting_capture_types_survive_in_both_orders(self):
        valid = BASE["receipt"]
        invalid = dict(valid, signature_verified=1)
        for pair in ([valid, invalid], [invalid, valid]):
            with self.assertRaises(ValueError):
                deduplicate_attempts(pair)
            report = destination_report("webhook_old", [], [], pair + [pair[0]], BASE["scope"])
            self.assertEqual(report["delivery_states"], ["INCONSISTENT", "INCONSISTENT"])
            self.assertEqual([type(r["raw_record"]["signature_verified"]) for r in report["receipts"]],
                             [type(r["signature_verified"]) for r in pair])

    def test_delivery_facts_distinguish_nested_json_types(self):
        first = copy.deepcopy(BASE["receipt"])
        first["event_facts"]["checks"] = [False]
        second = copy.deepcopy(first)
        second["attempt_id"] = "next"
        second["event_facts"]["checks"] = [0]
        with self.assertRaises(ValueError):
            deduplicate_attempts([first, second])

    def test_timeline_durations(self):
        self.assertEqual(timeline_durations(BASE["timeline"]), {
            "detection_seconds": 300, "publication_seconds": 60, "resolution_seconds": 3600,
        })

    def test_equivalent_offsets(self):
        timeline = {**BASE["timeline"], "started_at": "2026-12-18T17:00:00+05:00"}
        self.assertEqual(timeline_durations(timeline)["detection_seconds"], 300)

    def test_missing_detection_does_not_mean_zero(self):
        result = timeline_durations({**BASE["timeline"], "detected_at": None})
        self.assertIsNone(result["detection_seconds"])
        self.assertIsNone(result["publication_seconds"])
        self.assertEqual(result["resolution_seconds"], 3600)

    def test_ongoing_has_no_resolution_duration(self):
        self.assertIsNone(timeline_durations({**BASE["timeline"], "resolved_at": None})["resolution_seconds"])

    def test_negative_latency_is_not_clamped(self):
        with self.assertRaises(ValueError):
            timeline_durations({**BASE["timeline"], "detected_at": "2026-12-18T11:59:00Z"})

    def test_partial_timeline_can_still_be_contradictory(self):
        with self.assertRaises(ValueError):
            timeline_durations({**BASE["timeline"], "detected_at": None, "published_at": "2026-12-18T11:59:00Z"})

    def test_local_time_needs_offset(self):
        with self.assertRaises(ValueError):
            timeline_durations({**BASE["timeline"], "started_at": "2026-12-18T12:00:00"})

    def test_retention_90_day_boundary(self):
        self.assertEqual(audit_coverage("2026-09-21T12:00:00Z", "2026-12-20T12:00:00Z", "2026-12-20T12:00:00Z", True, True), "COVERED_INTERVAL")
        self.assertEqual(audit_coverage("2026-09-21T11:59:59Z", "2026-12-20T12:00:00Z", "2026-12-20T12:00:00Z", True, True), "PARTIAL")

    def test_partial_csv(self):
        self.assertEqual(audit_coverage("2026-12-18T00:00:00Z", "2026-12-19T00:00:00Z", "2026-12-20T12:00:00Z", False, True), "PARTIAL")

    def test_missing_permission_not_empty_audit(self):
        self.assertEqual(audit_coverage(None, None, None, None, False), "UNAVAILABLE")

    def test_future_export_window_not_covered(self):
        self.assertEqual(audit_coverage("2026-12-18T00:00:00Z", "2026-12-21T00:00:00Z", "2026-12-20T12:00:00Z", True, True), "UNKNOWN")

    def test_configuration_and_audit_do_not_prove_delivery(self):
        report = destination_report("webhook_old", ["webhook_old"], ["webhook_old"], [], BASE["scope"])
        self.assertTrue(report["currently_configured"])
        self.assertTrue(report["targeted_at_publication"])
        self.assertEqual(report["delivery_states"], ["DELIVERY_UNKNOWN"])

    def test_changed_destination_preserves_history(self):
        report = destination_report("webhook_old", ["webhook_new"], ["webhook_old"], [BASE["receipt"]], BASE["scope"])
        self.assertFalse(report["currently_configured"])
        self.assertTrue(report["targeted_at_publication"])
        self.assertEqual(report["delivery_states"], ["PROCESSED"])

    def test_unknown_historical_targets_not_empty(self):
        self.assertIsNone(destination_report("webhook_old", [], None, [], BASE["scope"])["targeted_at_publication"])

    def test_destination_report_keeps_escalation_delivery_attribution(self):
        old = copy.deepcopy(BASE["receipt"])
        old.update(delivery_id="delivery_high", attempt_id="capture_high")
        critical = copy.deepcopy(old)
        critical.update(delivery_id="delivery_critical", attempt_id="capture_critical",
                        durably_stored=False, consumer_processed=False,
                        http_status=None, response_seconds=None)
        critical["event_facts"]["severity"] = "critical"
        first = destination_report("webhook_old", [], ["webhook_old"], [old, critical], BASE["scope"])

        critical_processed = copy.deepcopy(old)
        critical_processed.update(delivery_id="delivery_critical", attempt_id="capture_critical")
        critical_processed["event_facts"]["severity"] = "critical"
        old_missing = copy.deepcopy(critical)
        old_missing.update(delivery_id="delivery_high", attempt_id="capture_high")
        old_missing["event_facts"]["severity"] = "high"
        second = destination_report("webhook_old", [], ["webhook_old"],
                                    [critical_processed, old_missing], BASE["scope"])

        self.assertEqual(first["delivery_states"], second["delivery_states"])
        first_by_id = {r["delivery_id"]: r for r in first["receipts"]}
        second_by_id = {r["delivery_id"]: r for r in second["receipts"]}
        self.assertEqual(first_by_id["delivery_critical"]["state"], "NO_CONFIRMED_RECEIPT")
        self.assertEqual(second_by_id["delivery_critical"]["state"], "PROCESSED")
        self.assertNotEqual(first, second)

    def test_report_preserves_receipt_scope_time_and_payload_without_audit_join(self):
        receipt = copy.deepcopy(BASE["receipt"])
        report = destination_report("webhook_old", None, None, [receipt], BASE["scope"])
        view = report["receipts"][0]
        for key in ("team_id", "project_id", "destination_id", "group_id",
                    "delivery_id", "attempt_id", "attempted_at", "event_facts"):
            self.assertEqual(view[key], receipt[key])
        self.assertIsNone(report["targeted_at_publication"])
        self.assertEqual(view["state"], "PROCESSED")
        receipt["event_facts"]["severity"] = "critical"
        self.assertEqual(view["event_facts"]["severity"], "high")

    def test_optional_payload_group_is_not_reconstructed(self):
        receipt = copy.deepcopy(BASE["receipt"])
        del receipt["group_id"]
        del receipt["event_facts"]["groupId"]
        self.assertEqual(delivery_state(receipt, BASE["scope"]), "UNKNOWN_SCOPE")
        broad_scope = {key: value for key, value in BASE["scope"].items() if key != "group_id"}
        report = destination_report("webhook_old", [], None, [receipt], broad_scope)
        self.assertEqual(report["receipts"][0]["state"], "PROCESSED")
        self.assertIsNone(report["receipts"][0]["group_id"])
        self.assertNotIn("groupId", report["receipts"][0]["event_facts"])

    def test_duplicate_capture_read_once(self):
        self.assertEqual(len(deduplicate_attempts([BASE["receipt"], copy.deepcopy(BASE["receipt"])])), 1)

    def test_report_deduplicates_capture_but_keeps_real_retry(self):
        retry = {**copy.deepcopy(BASE["receipt"]), "attempt_id": "capture_2"}
        report = destination_report("webhook_old", [], None,
                                    [BASE["receipt"], copy.deepcopy(BASE["receipt"]), retry], BASE["scope"])
        self.assertEqual([r["attempt_id"] for r in report["receipts"]], ["capture_1", "capture_2"])
        self.assertEqual(report["delivery_states"], ["PROCESSED", "PROCESSED"])

    def test_report_retains_conflicting_capture_versions_as_inconsistent(self):
        conflicting = {**copy.deepcopy(BASE["receipt"]), "http_status": 500}
        report = destination_report("webhook_old", [], None,
                                    [BASE["receipt"], copy.deepcopy(BASE["receipt"]), conflicting], BASE["scope"])
        self.assertEqual(report["delivery_states"], ["INCONSISTENT", "INCONSISTENT"])
        self.assertEqual([r["raw_record"]["http_status"] for r in report["receipts"]], [202, 500])
        self.assertTrue(all("same capture" in r["evidence_error"] for r in report["receipts"]))

    def test_report_rejects_conflicting_facts_across_retry_attempts(self):
        conflicting = {**copy.deepcopy(BASE["receipt"]), "attempt_id": "capture_2"}
        conflicting["event_facts"]["severity"] = "critical"
        report = destination_report("webhook_old", [], None, [BASE["receipt"], conflicting], BASE["scope"])
        self.assertEqual(report["delivery_states"], ["INCONSISTENT", "INCONSISTENT"])
        self.assertEqual([r["attempt_id"] for r in report["receipts"]], ["capture_1", "capture_2"])

    def test_report_keeps_unknown_identity_and_facts_visible(self):
        missing_id = {**copy.deepcopy(BASE["receipt"]), "delivery_id": None}
        missing_facts = {**copy.deepcopy(BASE["receipt"]), "event_facts": None}
        missing_destination = {**copy.deepcopy(BASE["receipt"]), "destination_id": None}
        report = destination_report("webhook_old", [], None,
                                    [missing_id, missing_facts, missing_destination], BASE["scope"])
        self.assertEqual(report["delivery_states"], ["UNKNOWN_ID", "UNKNOWN_EVENT_FACTS", "UNKNOWN_SCOPE"])
        self.assertEqual(len(report["receipts"]), 3)

    def test_retry_attempts_remain_separate(self):
        second = {**BASE["receipt"], "attempt_id": "capture_2"}
        self.assertEqual(len(deduplicate_attempts([BASE["receipt"], second])), 2)

    def test_group_not_a_delivery_dedup_key(self):
        second = copy.deepcopy(BASE["receipt"])
        second.update({"delivery_id": "delivery_critical", "attempt_id": "capture_2"})
        second["event_facts"]["severity"] = "critical"
        self.assertEqual(len(deduplicate_attempts([BASE["receipt"], second])), 2)

    def test_destinations_remain_separate(self):
        second = {**BASE["receipt"], "destination_id": "webhook_new"}
        self.assertEqual(len(deduplicate_attempts([BASE["receipt"], second])), 2)

    def test_conflicting_capture_rejected(self):
        with self.assertRaises(ValueError):
            deduplicate_attempts([BASE["receipt"], {**BASE["receipt"], "http_status": 500}])

    def test_same_delivery_with_conflicting_event_rejected(self):
        second = copy.deepcopy(BASE["receipt"])
        second["attempt_id"] = "capture_2"
        second["event_facts"]["severity"] = "critical"
        with self.assertRaises(ValueError):
            deduplicate_attempts([BASE["receipt"], second])

    def test_payload_group_contradiction_cannot_be_processed(self):
        receipt = copy.deepcopy(BASE["receipt"])
        receipt["event_facts"]["groupId"] = "ag_other"
        self.assertEqual(delivery_state(receipt, BASE["scope"]), "INCONSISTENT")

    def test_payload_group_contradiction_rejected_before_deduplication(self):
        receipt = copy.deepcopy(BASE["receipt"])
        receipt["event_facts"]["groupId"] = "ag_other"
        with self.assertRaisesRegex(ValueError, "payload group"):
            deduplicate_attempts([receipt])

    def test_missing_identity_not_guessed(self):
        with self.assertRaises(ValueError):
            deduplicate_attempts([{**BASE["receipt"], "delivery_id": None}])

    def test_missing_payload_facts_not_deduplicated(self):
        with self.assertRaises(ValueError):
            deduplicate_attempts([{**BASE["receipt"], "event_facts": None}])

    def test_alert_acknowledged_is_not_consumer_success(self):
        record = {**BASE["receipt"], "consumer_processed": False, "alert_acknowledged": True}
        self.assertEqual(delivery_state(record, BASE["scope"]), "STORED")


def add_case(case):
    def check(self):
        record = {**copy.deepcopy(BASE["receipt"]), **case["changes"]}
        self.assertEqual(delivery_state(record, BASE["scope"]), case["expected"])
    setattr(AlertsTests, "test_" + case["id"].replace("-", "_"), check)


for case in BASE["cases"]:
    add_case(case)


if __name__ == "__main__":
    unittest.main()
