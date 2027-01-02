import copy
import json
from pathlib import Path
import unittest

from inventory import CVE, assess_inventory, assess_node, version_status

DATA = json.loads(Path(__file__).with_name("fixtures.json").read_text(encoding="utf-8"))


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.inventory = copy.deepcopy(DATA["inventory"])
        self.node = self.inventory["nodes"][0]

    def backport(self):
        installed = self.node["installed"]
        installed["version"] = "1.9.2"
        installed["package_revision"] = "synthetic-ols-1.9.2-backport1"
        self.node["running"]["package_revision"] = installed["package_revision"]
        self.node["vendor_backport"] = {
            "verified": True, "cve": CVE, "product": "openlitespeed", "covers_helper": True,
            "advisory_url": "https://vendor.example.test/synthetic-backport",
            **{key: installed[key] for key in ("version", "package_revision", "server_sha256", "helper_sha256")},
        }

    def test_synthetic_inventory_does_not_claim_live_qualification(self):
        report = assess_inventory(self.inventory)
        self.assertEqual(DATA["kind"], "synthetic-contract-fixtures")
        self.assertEqual(DATA["target_validation"], "NOTRUN")
        self.assertEqual(report["target_validation"], "NOTRUN")
        self.assertTrue(report["inventory_consistent"])
        self.assertEqual(report["nodes"], {"node-a": "UPSTREAM_BASELINE_RECORDED"})

    def test_old_version_requires_update(self):
        self.node["installed"]["version"] = "1.9.2"
        self.assertEqual(assess_node(self.node), "UPDATE_REQUIRED")
        self.assertFalse(assess_inventory(self.inventory)["inventory_consistent"])

    def test_new_disk_version_does_not_replace_old_running_helper(self):
        self.node["running"]["helper_sha256"] = "b" * 64
        self.assertEqual(assess_node(self.node), "RUNNING_BINARY_MISMATCH")

    def test_old_running_server_blocks(self):
        self.node["running"]["server_sha256"] = "b" * 64
        self.assertEqual(assess_node(self.node), "RUNNING_BINARY_MISMATCH")

    def test_missing_helper_observation_is_unknown(self):
        del self.node["running"]["helper_sha256"]
        self.assertEqual(assess_node(self.node), "UNKNOWN")

    def test_http_banner_cannot_substitute_process_observation(self):
        self.node["running"]["processes_observed"] = False
        self.node["http_banner"] = "LiteSpeed 1.9.3"
        self.assertEqual(assess_node(self.node), "UNKNOWN")

    def test_source_must_be_verified(self):
        self.node["installed"]["provenance_verified"] = False
        self.assertEqual(assess_node(self.node), "UNKNOWN")

    def test_missing_or_invalid_digests_are_unknown(self):
        for value in (None, "", "short", "z" * 64, 42):
            with self.subTest(value=value):
                self.node["installed"]["helper_sha256"] = value
                self.assertEqual(assess_node(self.node), "UNKNOWN")

    def test_unscoped_or_invalid_source_is_unknown(self):
        for value in (None, "https://", "http://vendor.example.test/release", "https://user@vendor.example.test/release"):
            with self.subTest(value=value):
                self.node["installed"]["source_url"] = value
                self.assertEqual(assess_node(self.node), "UNKNOWN")

    def test_times_require_timezone_and_installed_record_precedes_observation(self):
        for value in (None, "not-a-date", "2027-01-02T06:10:00", "2027-01-02T05:59:59Z"):
            with self.subTest(value=value):
                self.node["running"]["observed_at"] = value
                self.assertEqual(assess_node(self.node), "UNKNOWN")

    def test_package_revision_must_match(self):
        self.node["running"]["package_revision"] = "synthetic-old-build"
        self.assertEqual(assess_node(self.node), "RUNNING_BINARY_MISMATCH")

    def test_embedded_helper_is_bound_to_server_binary(self):
        self.node["installed"]["helper_sha256"] = self.node["running"]["helper_sha256"] = "b" * 64
        self.assertEqual(assess_node(self.node), "UNKNOWN")

    def test_separate_helper_has_its_own_manifest_entry(self):
        for record in (self.node["installed"], self.node["running"]):
            record["helper_mode"] = "separate"
            record["helper_sha256"] = "b" * 64
        self.assertEqual(assess_node(self.node), "UPSTREAM_BASELINE_RECORDED")

    def test_helper_mode_change_is_mismatch(self):
        self.node["running"]["helper_mode"] = "separate"
        self.assertEqual(assess_node(self.node), "RUNNING_BINARY_MISMATCH")

    def test_missing_replica_is_unknown(self):
        self.inventory["required_nodes"].append("node-b")
        report = assess_inventory(self.inventory)
        self.assertEqual(report["nodes"]["node-b"], "UNKNOWN")
        self.assertFalse(report["inventory_consistent"])

    def test_duplicate_observation_is_unknown(self):
        self.inventory["nodes"].append(copy.deepcopy(self.node))
        self.assertEqual(assess_inventory(self.inventory)["nodes"]["node-a"], "UNKNOWN")

    def test_incomplete_scope_never_passes(self):
        self.inventory["complete"] = False
        self.assertFalse(assess_inventory(self.inventory)["inventory_consistent"])

    def test_unexpected_node_requires_inventory_review(self):
        self.inventory["nodes"].append({**self.node, "id": "unlisted-node"})
        self.assertFalse(assess_inventory(self.inventory)["inventory_consistent"])

    def test_invalid_inventory_rejected(self):
        for required in ([], ["node-a", "node-a"], [None], [""]):
            with self.subTest(required=required), self.assertRaises(ValueError):
                assess_inventory({"required_nodes": required, "nodes": []})

    def test_malformed_node_is_unknown(self):
        for node in (None, [], {}, {"installed": []}, {**self.node, "product": []}):
            with self.subTest(node=node):
                self.assertEqual(assess_node(node), "UNKNOWN")

    def test_exact_backport_evidence_is_recorded_separately(self):
        self.backport()
        self.assertEqual(assess_node(self.node), "VENDOR_BACKPORT_RECORDED")
        self.assertEqual(assess_inventory(self.inventory)["target_validation"], "NOTRUN")

    def test_backport_must_cover_helper_and_exact_build(self):
        self.backport()
        original = copy.deepcopy(self.node["vendor_backport"])
        for key, value in (("verified", False), ("covers_helper", False), ("cve", "CVE-2026-OTHER"),
                           ("product", "enterprise"), ("version", "1.9.1"),
                           ("package_revision", "another-revision"), ("helper_sha256", "b" * 64),
                           ("server_sha256", "b" * 64), ("advisory_url", "https://")):
            with self.subTest(key=key):
                self.node["vendor_backport"] = {**original, key: value}
                self.assertEqual(assess_node(self.node), "UPDATE_REQUIRED")

    def test_backport_does_not_override_running_mismatch(self):
        self.backport()
        self.node["running"]["helper_sha256"] = "b" * 64
        self.assertEqual(assess_node(self.node), "RUNNING_BINARY_MISMATCH")


def add_version_case(index, product, version, expected):
    def check(self):
        self.assertEqual(version_status(product, version), expected)
    setattr(InventoryTests, f"test_version_{index:02d}", check)


for index, case in enumerate(DATA["versions"]):
    add_version_case(index, *case)


if __name__ == "__main__":
    unittest.main()
