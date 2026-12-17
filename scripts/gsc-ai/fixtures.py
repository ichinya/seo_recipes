"""Offline examples for the GSC AI recipe; no Google credentials or API calls.

Source checked 2026-12-17:
https://developers.google.com/search/blog/2026/12/search-console-api-ai-platforms
"""

import json
import math
import unittest
from datetime import date


AI_HISTORY_START = date(2026, 5, 18)


def iso_day(value):
    if not isinstance(value, str) or len(value) != 10:
        raise ValueError("expected YYYY-MM-DD")
    result = date.fromisoformat(value)
    if result.isoformat() != value:
        raise ValueError("expected YYYY-MM-DD")
    return result


def ai_backfill_start(property_id, verified_on=None):
    """Return a lower bound, not a promise of complete rows for each day.

    For platform properties None means unknown coverage, never zero traffic.
    verified_on is supplied by the owner; it is not an invented Sites API field.
    """
    if not isinstance(property_id, str) or not property_id:
        raise ValueError("missing property")
    if property_id.startswith("sc-creator-profile:"):
        if verified_on is None:
            return None
        return max(AI_HISTORY_START, iso_day(verified_on))
    return AI_HISTORY_START


def validate_request(scope, dimensions):
    """Only the documented query-dimension restriction; not a full API schema."""
    if not isinstance(dimensions, (list, tuple)) or any(
        not isinstance(item, str) for item in dimensions
    ):
        raise ValueError("invalid dimensions")
    if scope == "generativeAi" and "query" in dimensions:
        raise ValueError("query breakdown is unsupported for generativeAi")


def partition_key(property_id, scope, search_type, day, dimensions,
                  filters=(), aggregation_type="auto"):
    validate_request(scope, dimensions)
    iso_day(day)
    # Keep opaque platform IDs and dimension order. Sort only object field names.
    return (property_id, scope, search_type, day, tuple(dimensions),
            json.dumps(filters, sort_keys=True, separators=(",", ":")),
            aggregation_type)


def normalize(response, dimensions):
    if not isinstance(response, dict) or "error" in response:
        raise ValueError("invalid or failed response")
    rows = response.get("rows", [])
    if not isinstance(rows, list):
        raise ValueError("invalid rows")
    result = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("keys"), list):
            raise ValueError("invalid row")
        if any(not isinstance(key, str) for key in row["keys"]):
            raise ValueError("invalid keys")
        keys = tuple(row["keys"])
        if len(keys) != len(dimensions) or keys in result:
            raise ValueError("invalid or duplicate keys")
        clicks, impressions = row.get("clicks"), row.get("impressions")
        if any(type(value) not in (int, float) or not math.isfinite(value)
               for value in (clicks, impressions)):
            raise ValueError("invalid counts")
        if not 0 <= clicks <= impressions:
            raise ValueError("invalid counts")
        result[keys] = (clicks, impressions)
    return result


def partition(store, key, response, dimensions):
    # Validate the complete replacement before changing the successful partition.
    rows = normalize(response, dimensions)
    store[key] = rows


class Fixtures(unittest.TestCase):
    def setUp(self):
        self.response = {"rows": [{"keys": ["/a"], "clicks": 2, "impressions": 10}]}
        self.key = partition_key("https://example.com/", "generativeAi", "web",
                                 "2026-12-01", ["page"])

    def test_empty(self):
        self.assertEqual(normalize({}, ["page"]), {})
        self.assertEqual(normalize({"rows": []}, ["page"]), {})

    def test_no_position(self):
        self.assertEqual(normalize(self.response, ["page"]), {("/a",): (2, 10)})

    def test_bad_keys(self):
        with self.assertRaises(ValueError):
            normalize({"rows": [{"keys": [], "clicks": 0, "impressions": 0}]}, ["page"])

    def test_duplicate_keys(self):
        with self.assertRaises(ValueError):
            normalize({"rows": self.response["rows"] * 2}, ["page"])

    def test_reimport_replaces_instead_of_summing(self):
        store = {}
        partition(store, self.key, self.response, ["page"])
        partition(store, self.key, self.response, ["page"])
        self.assertEqual(len(store), 1)
        self.assertEqual(store[self.key], {("/a",): (2, 10)})

    def test_different_scopes_are_separate(self):
        store = {}
        for scope in ("generativeAi", "default"):
            key = partition_key("https://example.com/", scope, "web", "2026-12-01", ["page"])
            partition(store, key, self.response, ["page"])
        self.assertEqual(len(store), 2)

    def test_opaque_properties_are_separate(self):
        store = {}
        for property_id in ("sc-creator-profile:ID/A", "sc-creator-profile:ID/a"):
            key = partition_key(property_id, "generativeAi", "web", "2026-12-01", ["page"])
            partition(store, key, self.response, ["page"])
        self.assertEqual(len(store), 2)

    def test_filters_dimensions_and_aggregation_are_in_partition_key(self):
        variants = [
            partition_key("p", "generativeAi", "web", "2026-12-01", ["page"]),
            partition_key("p", "generativeAi", "web", "2026-12-01", ["country"]),
            partition_key("p", "generativeAi", "web", "2026-12-01", ["page"],
                          filters=[{"dimension": "country", "expression": "rus"}]),
            partition_key("p", "generativeAi", "web", "2026-12-01", ["page"],
                          aggregation_type="byPage"),
        ]
        self.assertEqual(len(set(variants)), 4)

    def test_missing_partition_is_not_successful_empty(self):
        store = {}
        self.assertNotIn(self.key, store)
        partition(store, self.key, {}, ["page"])
        self.assertIn(self.key, store)
        self.assertEqual(store[self.key], {})

    def test_error_preserves_successful_partition(self):
        store = {}
        partition(store, self.key, self.response, ["page"])
        with self.assertRaises(ValueError):
            partition(store, self.key, {"error": {"code": 429}}, ["page"])
        self.assertEqual(store[self.key], {("/a",): (2, 10)})

    def test_invalid_response(self):
        for response in (None, [], {"error": {}}, {"rows": None}, {"rows": [None]}):
            with self.subTest(response=response), self.assertRaises(ValueError):
                normalize(response, [])

    def test_invalid_counts(self):
        for clicks, impressions in ((True, 1), (-1, 2), (3, 2), (float("nan"), 2), (0, None)):
            with self.subTest(clicks=clicks, impressions=impressions), self.assertRaises(ValueError):
                normalize({"rows": [{"keys": ["/a"], "clicks": clicks,
                                     "impressions": impressions}]}, ["page"])

    def test_ai_query_is_rejected_before_partitioning(self):
        with self.assertRaisesRegex(ValueError, "query breakdown"):
            partition_key("p", "generativeAi", "web", "2026-12-01", ["query"])

    def test_regular_query_does_not_inherit_ai_restriction(self):
        key = partition_key("p", "default", "web", "2026-12-01", ["query"])
        self.assertEqual(key[4], ("query",))

    def test_website_ai_history_boundary(self):
        self.assertEqual(ai_backfill_start("sc-domain:example.com"), date(2026, 5, 18))

    def test_platform_verification_after_global_boundary(self):
        self.assertEqual(ai_backfill_start("sc-creator-profile:example", "2026-12-12"),
                         date(2026, 12, 12))

    def test_platform_verification_before_global_boundary(self):
        self.assertEqual(ai_backfill_start("sc-creator-profile:example", "2026-01-01"),
                         date(2026, 5, 18))

    def test_platform_verification_unknown_means_unknown_coverage(self):
        self.assertIsNone(ai_backfill_start("sc-creator-profile:example"))

    def test_invalid_verification_date(self):
        for day in ("2026-02-30", "20261212", "2026-12-12T00:00:00Z"):
            with self.subTest(day=day), self.assertRaises(ValueError):
                ai_backfill_start("sc-creator-profile:example", day)


if __name__ == "__main__":
    unittest.main()
