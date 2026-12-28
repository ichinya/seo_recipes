"""Observed December completion plus explicitly synthetic later qualification.

No future Google event or Search Console observation is represented as real data.
"""

import copy
import unittest
from datetime import date, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from chronology import (assess_daily_comparison, core_analysis_ready,
                        daily_comparison_plan, day_events, instant, load_snapshot)

CORE = "AXrqxXXdtSjj3672ux7X"
JANUARY = "fU879N8NogSGvAqh2dqp"
ZONE = "America/Los_Angeles"


def synthetic_complete_report():
    """Test-only report with zero clicks, never an actual property export."""
    rows = []
    for start in (date(2026, 11, 25), date(2026, 12, 19)):
        rows.extend({"date": (start + timedelta(days=n)).isoformat(),
                     "status": "COMPLETE", "clicks": 0} for n in range(7))
    return rows


class CompletedCoreFixtures(unittest.TestCase):
    def setUp(self):
        self.snapshot = load_snapshot()
        self.core = next(e for e in self.snapshot["events"] if e["id"] == CORE)

    def synthetic_later_review(self):
        # A hypothetical reread used only to exercise the gate, not source evidence.
        later = copy.deepcopy(self.snapshot)
        later["checked_at"] = "2026-12-26T08:00:00+00:00"
        later["checked_on"] = "2026-12-26"
        return later

    def assess(self, snapshot=None, rows=None, at="2026-12-26T08:00:00+00:00"):
        return assess_daily_comparison(snapshot or self.synthetic_later_review(), CORE,
                                       at, synthetic_complete_report() if rows is None else rows, ZONE)

    def test_completed_source_is_now_the_default(self):
        self.assertEqual(self.snapshot["checked_on"], "2026-12-19")
        self.assertEqual(self.core["state"], "COMPLETED")
        january = next(e for e in self.snapshot["events"] if e["id"] == JANUARY)
        self.assertEqual(january["state"], "ANNOUNCED")
        self.assertIsNone(january["effective_start"])

    def test_prior_snapshot_preserves_open_status(self):
        old = load_snapshot(Path(__file__).parent / "fixtures" / "2026-12-17.json")
        previous = next(e for e in old["events"] if e["id"] == CORE)
        self.assertEqual(previous["state"], "ROLLING_OUT")
        self.assertIsNone(previous["completed_at"])
        for field in ("effective_start", "confirmed_at", "announced_at", "dashboard_began_at"):
            self.assertEqual(previous[field], self.core[field])
        self.assertIsNone(daily_comparison_plan(previous, ZONE))

    def test_completion_post_and_dashboard_end_differ_by_one_minute(self):
        self.assertEqual(instant(self.core["completed_at"]) -
                         instant(self.core["completion_reported_at"]), timedelta(minutes=1))
        local = instant(self.core["completion_reported_at"]).astimezone(ZoneInfo("Asia/Yekaterinburg"))
        self.assertEqual(local.isoformat(), "2026-12-18T15:09:00+05:00")

    def test_completion_day_is_partial_and_next_day_has_no_known_rollout(self):
        self.assertEqual(day_events(self.snapshot, "2026-12-18"), [CORE])
        self.assertEqual(day_events(self.snapshot, "2026-12-19"), [])
        with self.assertRaisesRegex(ValueError, "outside"):
            day_events(self.snapshot, "2026-12-20")

    def test_seven_day_minimum_is_not_seven_complete_daily_buckets(self):
        plan = daily_comparison_plan(self.core, ZONE)
        self.assertEqual(plan["minimum_wait_until"], "2026-12-25T02:10:00-08:00")
        self.assertEqual(plan["earliest_compare_at"], "2026-12-26T00:00:00-08:00")
        self.assertFalse(core_analysis_ready(self.core, "2026-12-25T02:09:59-08:00"))
        self.assertTrue(core_analysis_ready(self.core, "2026-12-25T02:10:00-08:00"))

    def test_comparison_windows_exclude_both_boundary_days(self):
        plan = daily_comparison_plan(self.core, ZONE)
        self.assertEqual((plan["before_start"], plan["before_end"]), ("2026-11-25", "2026-12-01"))
        self.assertEqual((plan["after_start"], plan["after_end"]), ("2026-12-19", "2026-12-25"))

    def test_today_is_not_ready_even_with_fabricated_complete_report(self):
        result = self.assess(self.snapshot, at=self.snapshot["checked_at"])
        self.assertEqual(result["status"], "NOT_READY")
        for reason in ("minimum_wait_not_elapsed", "full_daily_window_not_elapsed", "ranking_snapshot_too_old"):
            self.assertIn(reason, result["reasons"])

    def test_elapsed_time_does_not_refresh_source_evidence(self):
        result = self.assess(self.snapshot)
        self.assertEqual(result["reasons"], ["ranking_snapshot_too_old"])

    def test_last_post_day_midday_source_review_is_insufficient(self):
        later = self.synthetic_later_review()
        later["checked_at"] = "2026-12-25T20:00:00+00:00"
        self.assertIn("ranking_snapshot_too_old", self.assess(later)["reasons"])

    def test_zero_clicks_are_valid_when_day_is_explicitly_complete(self):
        result = self.assess()
        self.assertEqual(result["status"], "ELIGIBLE_FOR_REVIEW")
        self.assertEqual(result["causal_attribution"], "UNDETERMINED")

    def test_incomplete_or_failed_day_is_never_zero_filled(self):
        for status in ("PARTIAL", "ERROR", "UNAVAILABLE", "UNKNOWN"):
            with self.subTest(status=status):
                rows = synthetic_complete_report()
                rows[-1]["status"] = status
                self.assertEqual(self.assess(rows=rows)["reasons"], ["report_not_complete:2026-12-25"])

    def test_missing_before_and_after_days_both_block_comparison(self):
        rows = synthetic_complete_report()[1:-1]
        self.assertEqual(self.assess(rows=rows)["reasons"],
                         ["report_not_complete:2026-11-25", "report_not_complete:2026-12-25"])

    def test_duplicate_day_does_not_supply_missing_coverage(self):
        rows = synthetic_complete_report()
        rows.append(dict(rows[-1]))
        with self.assertRaisesRegex(ValueError, "duplicate reporting"):
            self.assess(rows=rows)

    def test_success_boolean_is_not_a_data_completeness_status(self):
        rows = synthetic_complete_report()
        rows[-1]["status"] = True
        with self.assertRaisesRegex(ValueError, "invalid reporting"):
            self.assess(rows=rows)

    def test_different_report_timezone_requires_explicit_normalization(self):
        with self.assertRaisesRegex(ValueError, "normalize report"):
            assess_daily_comparison(self.snapshot, CORE, self.snapshot["checked_at"], [], "UTC")

    def test_observation_cannot_be_used_before_it_was_checked(self):
        with self.assertRaisesRegex(ValueError, "predates"):
            self.assess(self.snapshot, at="2026-12-19T13:02:47+00:00")

    def test_hypothetical_new_update_blocks_clean_post_window(self):
        later = self.synthetic_later_review()
        event = copy.deepcopy(self.core)
        event.update(id="synthetic-test-only", name="Synthetic later update",
                     source_url="https://status.search.google.com/incidents/synthetic-test-only",
                     effective_start="2026-12-24", confirmed_at="2026-12-24T08:00:00-08:00",
                     completed_at=None, completion_reported_at=None, state="ROLLING_OUT")
        later["events"].append(event)
        self.assertEqual(self.assess(later)["reasons"],
                         ["known_update_overlap:2026-12-24", "known_update_overlap:2026-12-25"])

    def test_late_completion_publication_delays_eligibility(self):
        event = copy.deepcopy(self.core)
        event["completion_reported_at"] = "2026-12-27T12:00:00-08:00"
        self.assertEqual(daily_comparison_plan(event, ZONE)["earliest_compare_at"],
                         "2026-12-27T12:00:00-08:00")

    def test_seven_days_is_elapsed_time_across_spring_dst(self):
        event = copy.deepcopy(self.core)
        event.update(effective_start="2026-02-25", completed_at="2026-03-07T02:10:00-08:00",
                     completion_reported_at="2026-03-07T02:09:00-08:00")
        self.assertEqual(daily_comparison_plan(event, ZONE)["minimum_wait_until"],
                         "2026-03-14T03:10:00-07:00")


if __name__ == "__main__":
    unittest.main()
