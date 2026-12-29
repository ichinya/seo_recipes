import json
import unittest

from check import FIXTURE, ISOLATION, evaluate
from isolation import experiment


class MoveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.isolation = experiment()

    def setUp(self):
        self.data = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.after = self.data["after"]["observed"]

    def verify(self, decision, channel, lab=None):
        report = evaluate(self.data, self.isolation if lab is None else lab)
        self.assertEqual(decision, report["decision"])
        checks = {row["channel"]: row["status"] for row in report["checks"]}
        self.assertEqual(decision, checks[channel])

    def test_isolation_and_clean_pair(self):
        self.assertEqual(self.isolation, dict.fromkeys(ISOLATION, True))
        self.verify("PASS", "isolation.b_intact")
        for row in evaluate(self.data, self.isolation)["checks"]:
            self.assertTrue(row["source"] and row["at"])
            self.assertIn("observed", row)
            self.assertIn("expected", row)

    def test_owner_conflict_beats_http_200_and_missing_evidence(self):
        del self.after["tls_chain"]
        self.verify("BLOCK", "isolation.owner_conflict", self.isolation | {"owner_conflict": False})

    def test_missing_channel(self):
        del self.data["suspended_legacy"]["observed"]["ftp"]
        self.verify("UNKNOWN", "suspended_legacy.ftp")

    def test_backup_belongs_to_another_tenant(self):
        self.after["backup_owner"] = "B"
        self.verify("BLOCK", "after.backup_owner")

    def test_null_snapshot(self):
        self.data["suspended_new"] = None
        self.verify("UNKNOWN", "suspended_new.panel")

    def test_old_suspension_still_allows_mail(self):
        self.data["suspended_legacy"]["observed"]["mail_read"] = "allow"
        self.verify("BLOCK", "suspended_legacy.mail_read")

    def test_restart_reopens_session(self):
        self.data["restarted"]["observed"]["session"] = "allow"
        self.verify("BLOCK", "restarted.session")

    def test_domain_ban_survives_restore(self):
        self.data["restored"]["observed"]["domain_mail"] = "allow"
        self.verify("BLOCK", "restored.domain_mail")

    def test_wrong_ds(self):
        self.after["DS"] = "old-key-id"
        self.verify("BLOCK", "after.DS")

    def test_lost_redirect(self):
        self.after["urls"]["/old/"][1] = []
        self.verify("BLOCK", "after:/old/:redirects")

    def test_staging_noindex(self):
        self.after["urls"]["/"][4] = "noindex"
        self.verify("BLOCK", "after:/:x_robots_tag")

    def test_missing_observation_is_not_empty_header(self):
        self.after["urls"]["/"] = [200, [], "https://shop.example/", "index,follow"]
        self.verify("UNKNOWN", "after:/:x_robots_tag")

    def test_incomplete_observation_after_switch(self):
        for start, seconds in [
            ("2026-12-28T07:06:00Z", 599),  # less than the old TTL
            ("2026-12-28T07:20:00Z", 900),  # includes pre-switch time
            ("2026-12-28T07:00:00Z", 900),  # before access checks
            (None, 900),
        ]:
            with self.subTest(start=start, seconds=seconds):
                self.after.update(switched_at=start, observed_seconds=seconds)
                self.verify("UNKNOWN", "window.seconds")

    def test_5xx(self):
        self.after["http_5xx"] = 1
        self.verify("BLOCK", "window.5xx")

    def test_missing_provenance(self):
        del self.data["restarted"]["source"]
        self.verify("UNKNOWN", "restarted.ftp")

    def test_out_of_order_snapshots(self):
        self.data["restored"]["at"] = self.data["suspended_new"]["at"]
        self.verify("BLOCK", "restarted < restored")

    def test_missing_entire_baseline(self):
        del self.data["before"]
        self.verify("UNKNOWN", "before.A")

    def test_no_requests(self):
        self.after["requests"] = 0
        self.verify("UNKNOWN", "window.requests")
