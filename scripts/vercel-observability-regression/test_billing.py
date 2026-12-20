import copy
from decimal import Decimal
import json
from pathlib import Path
import unittest

from billing import estimate

DATA = json.loads(Path(__file__).with_name("fixtures.json").read_text())
BASE = DATA["billing"]


def merge(base, changes):
    if not isinstance(base, dict) or not isinstance(changes, dict):
        return copy.deepcopy(changes)
    result = copy.deepcopy(base)
    for key, value in changes.items():
        result[key] = merge(result.get(key), value)
    return result


def inputs(case):
    return [merge(BASE[key], case.get(key, {})) for key in ("window", "context", "rate", "credit")]


class BillingTests(unittest.TestCase):
    def test_synthetic_boundary_not_provider_evidence(self):
        self.assertEqual(DATA["live_qualification"], "NOTRUN")
        self.assertIn("SYNTHETIC", BASE["context"]["isr_boundary"]["evidence"])

    def test_missing_count_cannot_be_zero(self):
        window, context, rate, credit = inputs({})
        del window["counts"]["isr_writes"]
        self.assertEqual(estimate(window, context, rate, credit)["status"], "UNKNOWN_COUNTS")

    def test_unrecognized_category_cannot_disappear(self):
        window, context, rate, credit = inputs({})
        window["counts"]["legacy_combined_total"] = 1
        self.assertEqual(estimate(window, context, rate, credit)["status"], "UNKNOWN_COUNTS")

    def test_no_assumption_about_cdn_mode(self):
        window, context, rate, credit = inputs({})
        del context["cdn_mode"]
        self.assertEqual(estimate(window, context, rate, credit)["status"], "UNKNOWN_CDN_MODE")

    def test_unknown_plus_setting(self):
        window, context, rate, credit = inputs({})
        context["plus_enabled"] = None
        self.assertEqual(estimate(window, context, rate, credit)["status"], "UNKNOWN_CONFIG")

    def test_credit_currency_not_converted(self):
        window, context, rate, credit = inputs({})
        credit["currency"] = "EUR"
        result = estimate(window, context, rate, credit)
        self.assertEqual(result["status"], "UNKNOWN_CREDIT")
        self.assertIsNone(result["net_usd"])

    def test_explicit_rate_zero_is_distinct_from_unknown(self):
        window, context, rate, credit = inputs({})
        rate["value"] = "0"
        self.assertEqual(Decimal(estimate(window, context, rate, credit)["gross_usd"]), 0)
        self.assertIsNone(estimate(window, context, None, credit)["gross_usd"])

    def test_no_infrastructure_cost_claim(self):
        result = estimate(*inputs({}))
        self.assertEqual(result["infrastructure"], "NOT_ESTIMATED")
        self.assertEqual(result["excluded_image_events"], 3_000_000)


def add_case(case):
    def check(self):
        result = estimate(*inputs(case))
        for key, expected in case["expected"].items():
            if key.endswith("_usd") and expected is not None:
                self.assertIsInstance(result[key], str)
                self.assertEqual(Decimal(result[key]), Decimal(expected), key)
            else:
                self.assertEqual(result[key], expected, key)
    setattr(BillingTests, "test_" + case["id"].replace("-", "_"), check)


for case in BASE["cases"]:
    add_case(case)


if __name__ == "__main__":
    unittest.main()
