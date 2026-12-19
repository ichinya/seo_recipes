"""Offline result interpretation tests. All fixture observations are synthetic."""
import json
from pathlib import Path
import unittest

from browser_extension import qualify

FIXTURES = json.loads(Path(__file__).with_name("browser-extension-fixtures.json").read_text())


class BrowserExtensionTests(unittest.TestCase):
    def test_not_a_live_claim(self):
        self.assertEqual(FIXTURES["qualification"], "NOTRUN")
        self.assertEqual(FIXTURES["kind"], "synthetic-contract-fixtures")

    def test_missing_evidence(self):
        self.assertEqual(qualify({}), "NOTRUN")

    def test_boolean_not_a_browser_version(self):
        self.assertEqual(qualify({**FIXTURES["baseline"], "browser_major": True}), "UNKNOWN")


def add_case(case):
    def check(self):
        observation = {**FIXTURES["baseline"], **case["changes"]}
        self.assertEqual(qualify(observation), case["expected"])
    setattr(BrowserExtensionTests, "test_" + case["id"].replace("-", "_"), check)


for case in FIXTURES["cases"]:
    add_case(case)


if __name__ == "__main__":
    unittest.main()
