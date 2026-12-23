import copy
from datetime import datetime, timedelta
from decimal import Decimal
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from billing import estimate, timestamp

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
    def test_fractional_timestamps_reach_parser_with_compatible_precision(self):
        native_parse = datetime.fromisoformat

        def legacy_precision_parse(value):
            fraction = re.search(r"\.([0-9]+)", value)
            if fraction and len(fraction[1]) not in (3, 6):
                raise ValueError("Python 3.9/3.10 fractional precision contract")
            return native_parse(value)

        with patch("billing.datetime") as parser:
            parser.fromisoformat.side_effect = legacy_precision_parse
            for fraction in ("1", "12", "123", "1234", "12345", "123456"):
                for suffix, minutes in (("Z", 0), ("+05:30", 330), ("-03:30", -210)):
                    with self.subTest(fraction=fraction, suffix=suffix):
                        result = timestamp("2027-01-20T00:00:00." + fraction + suffix)
                        self.assertEqual(result.microsecond, int(fraction.ljust(6, "0")))
                        self.assertEqual(result.utcoffset(), timedelta(minutes=minutes))

    def test_submicrosecond_timestamp_is_not_silently_truncated(self):
        for fraction in ("1234567", "1234560", "000000001"):
            with self.subTest(fraction=fraction), self.assertRaises(ValueError):
                timestamp("2027-01-20T00:00:00." + fraction + "Z")

    def test_timestamp_profile_requires_seconds_and_offset(self):
        for value in ("2027-01-20T00:00Z", "2027-01-20T00:00:00.1", "2027-01-20"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                timestamp(value)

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
