import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from inventory import PACKAGE, assess, inspect_lock, version_status

HERE = Path(__file__).parent
LOCK = json.loads((HERE / "composer.fixture.json").read_text())
OBSERVED = json.loads((HERE / "observed.fixture.json").read_text())
CASES = json.loads((HERE / "fixtures.json").read_text())


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.lock = copy.deepcopy(LOCK)
        self.observed = copy.deepcopy(OBSERVED)

    def test_transitive_dependency_is_reported(self):
        result = inspect_lock(self.lock)
        self.assertEqual(result["required_by"], ["fixture/catalog-importer"])
        self.assertEqual(result["section"], "packages")

    def test_development_dependency_is_not_discarded(self):
        package = self.lock["packages"].pop()
        self.lock["packages-dev"].append(package)
        self.assertEqual(inspect_lock(self.lock)["section"], "packages-dev")

    def test_no_observation_does_not_confirm_running_artifact(self):
        self.assertEqual(assess(self.lock)["status"], "BASELINE_IN_LOCK")

    def test_matching_observation_is_only_an_inventory_match(self):
        self.assertEqual(assess(self.lock, self.observed)["status"], "BASELINE_AND_ARTIFACT_MATCH")

    def test_stale_worker_version(self):
        self.observed["version"] = "1.16.2"
        self.assertEqual(assess(self.lock, self.observed)["status"], "ARTIFACT_MISMATCH")

    def test_different_reference_with_same_version(self):
        self.observed["reference"] = "fixture-other-build"
        self.assertEqual(assess(self.lock, self.observed)["status"], "ARTIFACT_MISMATCH")

    def test_other_package_observation_is_not_substitute(self):
        self.observed["package"] = "fixture/other"
        self.assertEqual(assess(self.lock, self.observed)["status"], "ARTIFACT_MISMATCH")

    def test_unknown_observed_version(self):
        self.observed["version"] = "dev-main"
        self.assertEqual(assess(self.lock, self.observed)["status"], "OBSERVATION_INCOMPLETE")

    def test_required_evidence_cannot_be_omitted(self):
        for field in ("package", "version", "reference", "workload_id", "artifact_id", "observed_at"):
            with self.subTest(field=field):
                observation = {k: v for k, v in self.observed.items() if k != field}
                self.assertEqual(assess(self.lock, observation)["status"], "OBSERVATION_INCOMPLETE")

    def test_invalid_or_naive_timestamp(self):
        for value in ("invalid", "2027-01-02T00:00:00", "2027-13-02T00:00:00Z"):
            with self.subTest(value=value):
                self.observed["observed_at"] = value
                self.assertEqual(assess(self.lock, self.observed)["status"], "OBSERVATION_INCOMPLETE")

    def test_version_match_cannot_replace_reference(self):
        self.lock["packages"][1].pop("source")
        self.lock["packages"][1].pop("dist")
        self.assertEqual(assess(self.lock, self.observed)["status"], "OBSERVATION_INCOMPLETE")

    def test_conflicting_source_dist_references_require_review(self):
        self.lock["packages"][1]["dist"]["reference"] = "fixture-other-build"
        self.assertEqual(assess(self.lock, self.observed)["status"], "OBSERVATION_INCOMPLETE")

    def test_empty_complete_lock_is_scoped_absence_only(self):
        result = inspect_lock({"packages": [], "packages-dev": []})
        self.assertEqual(result["status"], "NOT_LISTED_IN_LOCK")

    def test_missing_dev_list_is_not_confirmed_absence(self):
        with self.assertRaises(ValueError):
            inspect_lock({"packages": []})

    def test_invalid_lock_shapes_fail_closed(self):
        for value in ([], None, {"packages": {}, "packages-dev": []},
                      {"packages": ["php-http/message"], "packages-dev": []}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                inspect_lock(value)

    def test_duplicate_package_in_inventory_is_ambiguous(self):
        self.lock["packages-dev"].append(self.lock["packages"][1])
        with self.assertRaises(ValueError):
            inspect_lock(self.lock)

    def test_composer_replacement_is_not_absence(self):
        for key in ("replace", "provide"):
            with self.subTest(key=key):
                lock = {"packages": [{"name": "fixture/fork", key: {PACKAGE: "*"}}], "packages-dev": []}
                self.assertEqual(inspect_lock(lock)["status"], "ALTERNATIVE_IMPLEMENTATION")

    def test_requirement_without_resolved_package_is_unknown(self):
        self.lock["packages"].pop()
        self.assertEqual(inspect_lock(self.lock)["status"], "UNRESOLVED_REQUIREMENT")

    def test_alias_does_not_prove_a_stable_fix(self):
        self.lock["aliases"] = [{"package": PACKAGE, "alias": "1.17.0"}]
        self.assertEqual(inspect_lock(self.lock)["status"], "UNKNOWN_VERSION")

    def test_observation_cannot_override_old_lock(self):
        self.lock["packages"][1]["version"] = "1.16.3"
        self.assertEqual(assess(self.lock, self.observed)["status"], "BELOW_CONFIRMED_BASELINE")

    def test_fixtures_are_not_live_qualification(self):
        self.assertEqual(CASES["kind"], "synthetic-contract-fixtures")
        self.assertEqual(OBSERVED["kind"], "synthetic-observation-not-live-evidence")


class InventoryCliTests(unittest.TestCase):
    def run_inventory(self, *args):
        return subprocess.run(
            [sys.executable, "-B", str(HERE / "inventory.py"), *map(str, args)],
            text=True, capture_output=True, timeout=5, check=False,
        )

    def test_missing_lock_has_explicit_status(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_inventory(Path(directory) / "absent.lock")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["status"], "LOCKFILE_MISSING")

    def test_synthetic_matching_inventory_exits_zero(self):
        result = self.run_inventory(HERE / "composer.fixture.json", "--observed", HERE / "observed.fixture.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "BASELINE_AND_ARTIFACT_MATCH")

    def test_lock_without_observation_is_not_success(self):
        result = self.run_inventory(HERE / "composer.fixture.json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["status"], "BASELINE_IN_LOCK")

    def test_not_listed_is_not_success(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "empty.lock"
            path.write_text('{"packages": [], "packages-dev": []}')
            result = self.run_inventory(path)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["status"], "NOT_LISTED_IN_LOCK")

    def test_invalid_json_is_input_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.lock"
            path.write_text("{")
            result = self.run_inventory(path)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["status"], "INVALID_LOCKFILE")

    def test_invalid_schema_is_input_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "incomplete.lock"
            path.write_text('{"packages": []}')
            result = self.run_inventory(path)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["status"], "INVALID_INPUT")


def add_version_case(index, value, expected):
    def check(self):
        self.assertEqual(version_status(value), expected)
    setattr(InventoryTests, "test_version_" + str(index), check)


for index, (value, expected) in enumerate(CASES["versions"]):
    add_version_case(index, value, expected)


if __name__ == "__main__":
    unittest.main()
