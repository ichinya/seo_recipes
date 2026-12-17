"""Offline editorial regressions; mutations are synthetic, never live incidents."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import journal as j

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
FIXTURE = HERE / "fixtures" / "2026-12-17.json"


class JournalTests(unittest.TestCase):
    def setUp(self):
        self.bundle = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def record(self, identifier):
        return next(record for record in self.bundle["records"] if record["id"] == identifier)

    def rejects(self, change):
        change()
        with self.assertRaises(ValueError):
            j.validate(self.bundle)

    def test_reviewed_records_validate_without_network(self):
        with patch("socket.create_connection", side_effect=AssertionError("offline only")):
            self.assertEqual(len(j.validate(self.bundle)), 29)
            self.assertEqual(len(j.confirmed_impact_records(self.bundle)), 15)

    def test_empty_selection_is_not_green(self):
        self.rejects(lambda: self.bundle.update(records=[]))

    def test_facts_are_not_mislabeled_as_raw_capture(self):
        self.rejects(lambda: self.bundle.update(fixture_kind="raw_capture"))

    def test_exact_repeat_from_another_brief_is_duplicate(self):
        duplicate = copy.deepcopy(self.record("417508"))
        self.rejects(lambda: self.bundle["records"].append(duplicate))

    def test_status_change_does_not_create_new_event_identity(self):
        duplicate = copy.deepcopy(self.record("417508"))
        duplicate["status"] = "IN_PROGRESS"
        duplicate["provider_status"] = "Synthetic in-progress update"
        self.rejects(lambda: self.bundle["records"].append(duplicate))

    def test_provider_is_part_of_identity(self):
        duplicate = copy.deepcopy(self.record("417508"))
        duplicate["provider"] = "synthetic-other-provider"
        self.bundle["records"].append(duplicate)
        self.assertEqual(len(j.validate(self.bundle)), 30)

    def test_two_dme_windows_stay_separate(self):
        old = self.record("2hl14p91ajik")
        current = self.record("wrbc2p0sf9a0")
        self.assertNotEqual(j.key(old), j.key(current))
        self.assertEqual(old["status"], "COMPLETED")
        self.assertEqual(current["status"], "IN_PROGRESS")
        self.assertNotIn("closed_at", current["times"])

    def test_missing_dme_from_active_list_is_not_completion(self):
        self.rejects(lambda: self.record("wrbc2p0sf9a0").update(status="COMPLETED"))

    def test_r2_cancelled_record_preserves_raw_resolved(self):
        chicago = self.record("6owxhywx68cl")
        writes = self.record("p99730j8ttvg")
        self.assertEqual(chicago["provider_status"], "Resolved")
        self.assertEqual(chicago["status"], "CANCELLED_NO_CUSTOMER_IMPACT")
        self.assertNotEqual(j.key(chicago), j.key(writes))
        affected = {record["id"] for record in j.confirmed_impact_records(self.bundle)}
        self.assertNotIn(chicago["id"], affected)
        self.assertIn(writes["id"], affected)

    def test_cancelled_no_impact_cannot_count_as_outage(self):
        self.rejects(lambda: self.record("6owxhywx68cl").update(impact="confirmed"))

    def test_cancelled_no_impact_cannot_acquire_impact_interval(self):
        self.rejects(lambda: self.record("6owxhywx68cl")["times"].update(
            impact_started_at="2026-12-16T08:09Z"))

    def test_notification_start_does_not_fill_impact_start(self):
        writes = self.record("p99730j8ttvg")
        self.assertEqual(writes["times"]["published_at"], "2026-12-16T18:10Z")
        self.assertNotIn("impact_started_at", writes["times"])
        self.assertNotIn("impact_ended_at", writes["times"])

    def test_gru_impact_predates_notice_and_remains_approximate(self):
        gru = self.record("228mnyxy3xlo")
        self.assertEqual(gru["impact_start_precision"], "approximate")
        self.assertLess(j.moment(gru["times"]["impact_started_at"]),
                        j.moment(gru["times"]["published_at"]))
        self.assertIsNone(gru["times"]["impact_ended_at"])
        j.validate(self.bundle)

    def test_retrospective_cdg_publication_does_not_extend_impact(self):
        cdg = self.record("21nr44vfl9we")
        self.assertEqual(cdg["times"]["impact_ended_at"], "2026-12-13T11:00Z")
        self.assertGreater(j.moment(cdg["times"]["published_at"]),
                           j.moment(cdg["times"]["impact_ended_at"]))
        j.validate(self.bundle)

    def test_impact_time_requires_precision(self):
        self.rejects(lambda: self.record("228mnyxy3xlo").pop("impact_start_precision"))

    def test_past_selectel_windows_remain_scheduled(self):
        affected = {record["id"] for record in j.confirmed_impact_records(self.bundle)}
        for identifier in ("416481", "416732", "417508"):
            record = self.record(identifier)
            self.assertEqual(record["status"], "SCHEDULED")
            self.assertNotIn("closed_at", record["times"])
            self.assertNotIn(identifier, affected)

    def test_selectel_417508_timezone_and_midnight_boundary(self):
        times = self.record("417508")["times"]
        self.assertEqual(j.moment(times["scheduled_start"]).isoformat(), "2026-12-17T17:00:00+00:00")
        local_end = j.moment(times["scheduled_end"]).astimezone(timezone(timedelta(hours=5)))
        self.assertEqual(local_end.isoformat(), "2026-12-18T00:00:00+05:00")

    def test_firstvds_unknown_zone_keeps_literal_times(self):
        records = [record for record in self.bundle["records"]
                   if record["provider"] == "firstvds" and record["kind"] == "incident"]
        self.assertEqual(len(records), 5)
        for record in records:
            self.assertIsNone(record["source_timezone"])
            self.assertTrue(record["id"].startswith("local:"))
            self.assertFalse(any(record["times"].values()))
            self.assertIn("closed", record["source_clock"])

    def test_firstvds_cannot_invent_utc(self):
        self.rejects(lambda: self.record("local:2026-12-16:cyber-backup:09:04")["times"].update(
            published_at="2026-12-16T09:04Z"))

    def test_naive_timestamp_rejected(self):
        self.rejects(lambda: self.record("417508")["times"].update(
            published_at="2026-12-16T14:45"))

    def test_firstvds_closed_restriction_does_not_complete_maintenance(self):
        incident = self.record("local:2026-12-16:cyber-backup:09:04")
        work = self.record("local:maintenance:cyber-backup:2026-12-16")
        self.assertEqual(incident["status"], "RESOLVED")
        self.assertEqual(work["status"], "SCHEDULED")
        self.assertNotIn("closed_at", work["times"])

    def test_observations_are_never_confirmed_impact(self):
        affected = j.confirmed_impact_records(self.bundle)
        for record in self.bundle["records"]:
            if record["kind"] == "observation":
                self.assertEqual(record["status"], "OBSERVED")
                self.assertNotIn(record, affected)

    def test_geocables_measurement_cannot_be_promoted_to_incident(self):
        self.rejects(lambda: self.record("local:ru:2026-12-16:city-measurements").update(
            kind="incident", status="UNRESOLVED", impact="confirmed"))

    def test_geocables_counts_are_separate_not_total_affected_cities(self):
        geo = self.record("local:ru:2026-12-16:city-measurements")
        self.assertEqual(geo["metrics"], {"latency_city_count": 5,
                                         "traceroute_city_count": 4,
                                         "unresponsive_city_count": 1})
        self.rejects(lambda: geo["metrics"].update(affected_city_total=10))

    def test_timeweb_snapshot_is_not_database_creation_incident(self):
        incident = self.record("local:database-creation:2026-12-13")
        snapshot = self.record("local:component-snapshot:2026-12-17")
        self.assertEqual(incident["kind"], "incident")
        self.assertEqual(snapshot["kind"], "observation")
        self.assertFalse(snapshot["times"])
        self.assertNotEqual(j.key(incident), j.key(snapshot))

    def test_ionos_later_txl_update_prevents_false_final(self):
        txl = self.record("w32zmnpd5stp")
        self.assertEqual(txl["status"], "UNRESOLVED")
        self.assertEqual(txl["times"]["last_update_at"], "2026-12-12T21:26Z")
        self.assertEqual(self.record("8pzb4n5kmcnl")["status"], "RESOLVED")
        self.assertEqual(self.record("5wm6hxsyvsmf")["status"], "MONITORING")
        self.rejects(lambda: txl.update(status="RESOLVED"))

    def test_commercial_announcements_do_not_become_incidents(self):
        affected = {record["id"] for record in j.confirmed_impact_records(self.bundle)}
        for identifier in ("416433", "local:ai-studio-agreement:2026-12-11"):
            record = self.record(identifier)
            self.assertEqual(record["status"], "ANNOUNCED")
            self.assertGreater(record["effective_on"], self.bundle["checked_on"])
            self.assertNotIn(identifier, affected)

    def test_invented_downtime_field_is_rejected(self):
        self.rejects(lambda: self.record("417508").update(downtime_minutes=120))

    def test_reversed_window_is_rejected(self):
        self.rejects(lambda: self.record("417508")["times"].update(
            scheduled_end="2026-12-17T19:00+03:00"))

    def test_fixture_sources_are_linked_in_real_journal_files(self):
        for record in self.bundle["records"]:
            with self.subTest(id=record["id"]):
                text = (REPO / record["document"]).read_text(encoding="utf-8")
                for url in record["source_urls"]:
                    self.assertIn(url, text)
                if record["identity_kind"] == "upstream":
                    self.assertIn(record["id"], text)

    def test_cli_valid_and_invalid_results(self):
        command = [sys.executable, str(HERE / "journal.py")]
        result = subprocess.run(command + [str(FIXTURE)], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Validated 29 editorial records", result.stdout)
        self.assertIn("No downtime or uptime computed", result.stdout)
        with tempfile.TemporaryDirectory() as folder:
            invalid = Path(folder) / "invalid.json"
            invalid.write_text('{"records": []}', encoding="utf-8")
            result = subprocess.run(command + [str(invalid)], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 1)
            self.assertIn("Invalid journal fixture", result.stderr)


if __name__ == "__main__":
    unittest.main()
