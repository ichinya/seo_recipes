import copy
import json
from pathlib import Path
import unittest

from inventory import assess_inventory, assess_process, patch_level

DATA = json.loads(Path(__file__).with_name("fixtures.json").read_text())


class InventoryTests(unittest.TestCase):
    def test_synthetic_not_live_evidence(self):
        self.assertEqual(DATA["qualification"], "NOTRUN")
        self.assertEqual(DATA["kind"], "synthetic-contract-fixtures")

    def test_installed_patch_does_not_update_worker(self):
        self.assertEqual(assess_process({**DATA["process"], "loaded_version": "8.2.36"}), "UPDATE_REQUIRED")

    def test_no_running_observation(self):
        self.assertEqual(assess_process({**DATA["process"], "running_observed": False}), "UNKNOWN")

    def test_missing_time(self):
        self.assertEqual(assess_process({**DATA["process"], "observed_at": None}), "UNKNOWN")

    def test_missing_sapi(self):
        self.assertEqual(assess_process({**DATA["process"], "sapi": None}), "UNKNOWN")

    def test_missing_replica(self):
        self.assertEqual(assess_inventory(["web-a", "web-b"], [DATA["process"]]), {"web-a": "PATCH_LEVEL_MET", "web-b": "UNKNOWN"})

    def test_cli_cannot_substitute_fpm(self):
        cli = {**DATA["process"], "id": "cli-a", "sapi": "cli"}
        self.assertEqual(assess_inventory(["web-a"], [cli]), {"web-a": "UNKNOWN"})

    def test_duplicate_observation_ambiguous(self):
        self.assertEqual(assess_inventory(["web-a"], [DATA["process"], DATA["process"]]), {"web-a": "UNKNOWN"})

    def test_empty_inventory_invalid(self):
        with self.assertRaises(ValueError):
            assess_inventory([], [])

    def test_duplicate_expected_id_invalid(self):
        with self.assertRaises(ValueError):
            assess_inventory(["web-a", "web-a"], [])

    def test_vendor_evidence_scoped(self):
        self.assertEqual(assess_process(DATA["vendor_process"]), "VENDOR_FIX_CONFIRMED")

    def test_missing_and_invalid_loaded_versions_do_not_confirm_backport(self):
        process = copy.deepcopy(DATA["vendor_process"])
        del process["loaded_version"]
        del process["vendor_evidence"]["loaded_version"]
        self.assertEqual(assess_process(process), "UNKNOWN")
        for value in (None, "", "   ", 1):
            with self.subTest(value=value):
                process["loaded_version"] = process["vendor_evidence"]["loaded_version"] = value
                self.assertEqual(assess_process(process), "UNKNOWN")

    def test_invalid_advisory_url_does_not_confirm_backport(self):
        process = copy.deepcopy(DATA["vendor_process"])
        for value in (None, 42, "https://", "https:///no-host", "http://vendor.example.test"):
            with self.subTest(value=value):
                process["vendor_evidence"]["advisory_url"] = value
                self.assertEqual(assess_process(process), "UPDATE_REQUIRED")

    def test_unverified_vendor_claim(self):
        process = copy.deepcopy(DATA["vendor_process"])
        process["vendor_evidence"]["verified"] = False
        self.assertEqual(assess_process(process), "UPDATE_REQUIRED")

    def test_vendor_revision_must_match_loaded_package(self):
        process = copy.deepcopy(DATA["vendor_process"])
        process["loaded_package_revision"] = "fixture-vendor-8.2.29-r6"
        self.assertEqual(assess_process(process), "UPDATE_REQUIRED")

    def test_other_cve_not_evidence_for_this_one(self):
        process = copy.deepcopy(DATA["vendor_process"])
        process["vendor_evidence"]["cve"] = "CVE-2024-8928"
        self.assertEqual(assess_process(process), "UPDATE_REQUIRED")


def add_version_case(index, version, expected):
    def check(self):
        self.assertEqual(patch_level(version), expected)
    setattr(InventoryTests, "test_version_" + str(index), check)


for index, (version, expected) in enumerate(DATA["versions"]):
    add_version_case(index, version, expected)


if __name__ == "__main__":
    unittest.main()
