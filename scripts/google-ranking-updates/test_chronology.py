"""Regression cases for source facts and the local chronology contract."""

import copy
import unittest
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from chronology import (core_analysis_ready, day_events, instant, load_snapshot,
                        overlap_days, state, validate_snapshot)


CORE = "AXrqxXXdtSjj3672ux7X"
SPAM = "heo3hA3QQ3rnMjqxFW5z"
JANUARY = "fU879N8NogSGvAqh2dqp"


class ChronologyFixtures(unittest.TestCase):
    def setUp(self):
        self.snapshot = load_snapshot(Path(__file__).parent / "fixtures" / "2026-12-17.json")
        self.events = {event["id"]: event for event in self.snapshot["events"]}

    def test_snapshot_contains_three_distinct_source_events(self):
        self.assertEqual({key: state(value) for key, value in self.events.items()},
                         {CORE: "ROLLING_OUT", SPAM: "COMPLETED", JANUARY: "ANNOUNCED"})

    def test_retrospective_confirmation_does_not_move_actual_start(self):
        core = self.events[CORE]
        self.assertEqual(core["effective_start"], "2026-12-02")
        self.assertEqual(instant(core["confirmed_at"]).date().isoformat(), "2026-12-16")
        self.assertEqual(day_events(self.snapshot, "2026-12-01"), [])
        self.assertEqual(day_events(self.snapshot, "2026-12-02"), [CORE])

    def test_dashboard_card_does_not_start_core_rollout(self):
        self.assertEqual(day_events(self.snapshot, "2026-11-24"), [])
        self.assertNotIn(JANUARY, day_events(self.snapshot, "2026-12-16"))

    def test_date_only_start_never_invents_midnight(self):
        self.assertIsNone(self.events[CORE]["started_at"])
        self.events[CORE]["started_at"] = "2026-12-02T00:00:00-08:00"
        with self.assertRaisesRegex(ValueError, "date-only"):
            validate_snapshot(self.snapshot)

    def test_january_announcement_stays_announced(self):
        event = self.events[JANUARY]
        self.assertEqual(event["scheduled_month"], "2027-01")
        for field in ("effective_start", "confirmed_at", "completed_at"):
            self.assertIsNone(event[field])
        self.assertEqual(state(event), "ANNOUNCED")

    def test_announcement_crosses_yekaterinburg_calendar_day(self):
        local = instant(self.events[JANUARY]["announced_at"]).astimezone(ZoneInfo("Asia/Yekaterinburg"))
        self.assertEqual(local.isoformat(), "2026-12-17T03:51:00+05:00")

    def test_duration_estimate_never_completes_an_open_event(self):
        event = self.events[CORE]
        self.assertEqual(event["estimated_max_days"], 21)
        # Even well beyond an estimated end, the reviewed fields lack completion.
        self.assertFalse(core_analysis_ready(event, "2027-01-01T00:00:00+00:00"))
        self.assertEqual(state(event), "ROLLING_OUT")

    def test_fabricated_completion_without_source_message_is_rejected(self):
        event = self.events[CORE]
        event["completed_at"] = "2026-12-17T00:00:00+00:00"
        event["state"] = "COMPLETED"
        with self.assertRaisesRegex(ValueError, "completion requires"):
            validate_snapshot(self.snapshot)

    def test_overlap_is_december_8_and_9_only(self):
        self.assertEqual(overlap_days(self.snapshot, CORE, SPAM, "2026-12-01", "2026-12-16"),
                         ["2026-12-08", "2026-12-09"])
        for day in range(2, 8):
            with self.subTest(day=day):
                self.assertEqual(day_events(self.snapshot, f"2026-12-{day:02d}"), [CORE])

    def test_spam_completion_does_not_close_core(self):
        self.assertEqual(day_events(self.snapshot, "2026-12-10"), [CORE])
        self.assertFalse(core_analysis_ready(self.events[CORE], "2026-12-17T00:00:00+00:00"))

    def test_future_days_are_not_extrapolated_from_snapshot(self):
        for day in ("2026-12-17", "2026-12-18", "2026-12-23", "2027-01-01"):
            with self.subTest(day=day), self.assertRaisesRegex(ValueError, "outside"):
                day_events(self.snapshot, day)

    def test_pacific_cutoff_is_not_yekaterinburg_editorial_date(self):
        self.assertEqual(self.snapshot["checked_on"], "2026-12-17")
        source_day = instant(self.snapshot["checked_at"]).astimezone(
            ZoneInfo(self.snapshot["source_timezone"])).date().isoformat()
        self.assertEqual(source_day, "2026-12-16")
        self.assertEqual(day_events(self.snapshot, source_day), [CORE])
        with self.assertRaisesRegex(ValueError, "outside"):
            day_events(self.snapshot, self.snapshot["checked_on"])

    def test_spam_end_and_completion_message_remain_distinct(self):
        event = self.events[SPAM]
        self.assertEqual(instant(event["completed_at"]) - instant(event["completion_reported_at"]),
                         timedelta(minutes=2))
        self.assertEqual(instant(event["completed_at"]) - instant(event["started_at"]),
                         timedelta(hours=28, minutes=16))

    def test_duplicate_incident_is_rejected(self):
        self.snapshot["events"].append(copy.deepcopy(self.events[CORE]))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            validate_snapshot(self.snapshot)

    def test_announced_event_cannot_be_marked_rolling_out(self):
        self.events[JANUARY]["state"] = "ROLLING_OUT"
        with self.assertRaisesRegex(ValueError, "state disagrees"):
            validate_snapshot(self.snapshot)

    def test_timestamp_requires_timezone(self):
        self.events[CORE]["confirmed_at"] = "2026-12-16T08:35:00"
        with self.assertRaisesRegex(ValueError, "timezone"):
            validate_snapshot(self.snapshot)

    def test_effective_start_rejects_timestamp_in_date_field(self):
        self.events[CORE]["effective_start"] = "2026-12-02T00:00:00-08:00"
        with self.assertRaisesRegex(ValueError, "date-only"):
            validate_snapshot(self.snapshot)

    def test_future_source_message_is_rejected(self):
        # Still the same editorial date, but later than the precise check time.
        self.events[JANUARY]["announced_at"] = "2026-12-17T05:15:00+00:00"
        with self.assertRaisesRegex(ValueError, "future source"):
            validate_snapshot(self.snapshot)

    def test_precise_start_cannot_disagree_with_effective_day(self):
        self.events[SPAM]["effective_start"] = "2026-12-07"
        with self.assertRaisesRegex(ValueError, "disagree"):
            validate_snapshot(self.snapshot)

    def test_incident_url_is_identity_not_title(self):
        self.events[SPAM]["source_url"] = self.events[CORE]["source_url"]
        with self.assertRaisesRegex(ValueError, "same incident"):
            validate_snapshot(self.snapshot)

    def test_minimum_wait_is_seven_full_days_after_actual_completion(self):
        # Synthetic timing example, deliberately unrelated to the 2026 source cards.
        example = {"kind": "core", "completed_at": "2020-01-01T04:45:00+00:00",
                   "completion_reported_at": "2020-01-01T04:43:00+00:00"}
        self.assertFalse(core_analysis_ready(example, "2020-01-08T04:44:59+00:00"))
        self.assertTrue(core_analysis_ready(example, "2020-01-08T04:45:00+00:00"))

    def test_late_completion_report_must_also_be_known(self):
        example = {"kind": "core", "completed_at": "2020-01-01T04:45:00+00:00",
                   "completion_reported_at": "2020-01-09T12:00:00+00:00"}
        self.assertFalse(core_analysis_ready(example, "2020-01-08T04:45:00+00:00"))
        self.assertTrue(core_analysis_ready(example, "2020-01-09T12:00:00+00:00"))

    def test_core_wait_rule_is_not_a_spam_recovery_promise(self):
        with self.assertRaisesRegex(ValueError, "specific to core"):
            core_analysis_ready(self.events[SPAM], "2026-12-17T00:00:00+00:00")


if __name__ == "__main__":
    unittest.main()
