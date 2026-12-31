from datetime import timedelta, timezone
import json
from pathlib import Path
import unittest

import journal


FIXTURE = Path(__file__).parent / "fixtures" / "2026-12-31.json"
CONTABO = ("contabo", "local:2026-12-29:vps-vds-security:18:00")


class ContaboMaintenance(unittest.TestCase):
    def setUp(self):
        self.current = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.row = {journal.key(r): r for r in journal.validate(self.current)}[CONTABO]

    def test_completion_and_local_date(self):
        row = self.row
        self.assertEqual((row["kind"], row["status"]), ("maintenance", "COMPLETED"))
        self.assertEqual(row["provider_status"], "The maintenance has been completed.")
        self.assertEqual(row["source_urls"], ["https://contabo-status.com/"])
        self.assertEqual(row["source_updated_at"], row["times"]["last_update_at"])
        self.assertEqual(row["times"]["last_update_at"], row["times"]["closed_at"])
        zone = timezone(timedelta(hours=5))
        times = {k: journal.moment(v).astimezone(zone) for k, v in row["times"].items()}
        self.assertEqual(times["published_at"].isoformat(), "2026-12-29T20:50:00+05:00")
        self.assertEqual(times["scheduled_start"].isoformat(), "2026-12-29T22:00:00+05:00")
        self.assertEqual(times["closed_at"].isoformat(), "2026-12-31T03:49:00+05:00")
        self.assertEqual(times["closed_at"] - times["scheduled_start"],
                         timedelta(hours=29, minutes=49))

    def test_rollout_does_not_establish_a_customer_outage(self):
        row = self.row
        self.assertEqual((row["evidence"], row["impact"]), ("provider_notice", "possible"))
        self.assertNotIn(row, journal.confirmed_impact_records(self.current))
        self.assertFalse({"impact_started_at", "impact_ended_at"} & row["times"].keys())
        window = dict(row["times"], impact_started_at=row["times"]["scheduled_start"],
                      impact_ended_at=row["times"]["closed_at"])
        with self.assertRaisesRegex(ValueError, "unconfirmed impact"):
            journal.validate_record(dict(row, times=window, impact_start_precision="exact"))

    def test_ongoing_and_completed_are_one_event(self):
        # Reconstruct the interim notice for comparison only. Keep the 30th fixture intact.
        update = "2026-12-30T20:32+01:00"
        times = dict(self.row["times"], last_update_at=update)
        del times["closed_at"]
        ongoing = dict(self.row, times=times, source_updated_at=update, checked_at=update,
                       status="IN_PROGRESS", provider_status="ongoing", note="ETA 22:00 CET")
        interim = dict(self.current, checked_on="2026-12-30", records=[ongoing])
        delta = journal.compare_snapshots(interim, self.current)
        self.assertEqual(delta["updated"], [CONTABO])
        self.assertNotIn(CONTABO, delta["new"])
        with self.assertRaisesRegex(ValueError, "duplicate event"):
            journal.validate(dict(self.current, records=[ongoing, self.row]))


class SelectelMaintenance(unittest.TestCase):
    def test_december_notice_for_january_window(self):
        current = json.loads(FIXTURE.read_text(encoding="utf-8"))
        row = {journal.key(r): r for r in journal.validate(current)}["selectel", "419174"]
        self.assertEqual(row["identity_kind"], "upstream")
        self.assertEqual(row["source_urls"], ["https://selectel.live/incidents/419174"])
        self.assertEqual((row["kind"], row["status"]), ("maintenance", "SCHEDULED"))
        self.assertEqual(row["impact"], "possible")
        self.assertEqual(row["times"]["published_at"], "2026-12-30T16:35+03:00")
        self.assertEqual(row["times"]["scheduled_start"], "2027-01-14T09:00+03:00")
        self.assertEqual(row["times"]["scheduled_end"], "2027-01-14T18:00+03:00")
        self.assertIn("up to 15 minutes", row["scope"])
        self.assertFalse({"closed_at", "impact_started_at", "impact_ended_at"} & row["times"].keys())
        self.assertNotIn(row, journal.confirmed_impact_records(current))
