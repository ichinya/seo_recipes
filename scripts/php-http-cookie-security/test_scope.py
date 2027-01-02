import json
from pathlib import Path
import unittest

from scope import accept_scope, domain_matches, eligible, host

DATA = json.loads(Path(__file__).with_name("fixtures.json").read_text())
ALLOWED = DATA["allowed_domain_scopes"]


class ScopePolicyTests(unittest.TestCase):
    def test_case_and_one_leading_dot_normalize(self):
        scope = accept_scope("SHOP.TEST", ".ShOp.TeSt", ALLOWED)
        self.assertEqual((scope.origin, scope.domain, scope.host_only), ("shop.test", "shop.test", False))

    def test_absent_domain_retains_host_only_flag(self):
        scope = accept_scope("shop.test", None, ALLOWED)
        self.assertTrue(scope.host_only)
        self.assertEqual(scope.origin, "shop.test")

    def test_child_can_set_explicitly_permitted_parent(self):
        scope = accept_scope("api.shop.test", "shop.test", ALLOWED)
        self.assertTrue(eligible(scope, "www.shop.test"))

    def test_unrelated_origin_cannot_set_trusted_scope(self):
        for origin in ("other.test", "other-shop.test", "x.other-shop.test"):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                accept_scope(origin, "shop.test", ALLOWED)

    def test_related_suffix_does_not_expand_allowlist(self):
        with self.assertRaises(ValueError):
            accept_scope("api.shop.test", "api.shop.test", ALLOWED)

    def test_single_label_scope_is_rejected_even_if_listed(self):
        with self.assertRaises(ValueError):
            accept_scope("shop.test", "test", ["test"])

    def test_empty_or_malformed_scope_is_not_host_only(self):
        for domain in ("", ".", "..shop.test", "shop.test.", "shop..test", "shop.test\n", 42):
            with self.subTest(domain=domain), self.assertRaises(ValueError):
                accept_scope("shop.test", domain, ALLOWED)

    def test_invalid_request_hosts_fail_before_selection(self):
        scope = accept_scope("shop.test", "shop.test", ALLOWED)
        values = (
            ".shop.test", "shop.test.", "shop..test", "-shop.test", "shop-.test",
            "shop_test.test", "https://shop.test", "shop.test:443", "shop.test/path",
            "shop.test\n", "\tshop.test", " shop.test", "shop.test ", "*.shop.test",
            "b\u00fccher.test", "127.0.0.1", "[::1]", "::1", "\x00shop.test",
            "a" * 64 + ".test", ".".join(["a" * 63] * 4), "", None,
        )
        for value in values:
            with self.subTest(value=value), self.assertRaises(ValueError):
                eligible(scope, value)

    def test_domain_match_requires_a_label_boundary(self):
        self.assertFalse(domain_matches("other-shop.test", "shop.test"))
        self.assertTrue(domain_matches("other.shop.test", "shop.test"))

    def test_host_normalization_does_not_trim_ambiguous_input(self):
        self.assertEqual(host("SHOP.TEST"), "shop.test")
        with self.assertRaises(ValueError):
            host(" shop.test ")

    def test_idna_alabels_require_separate_profile(self):
        for value in ("xn--bcher-kva.test", "XN--BCHER-KVA.TEST", "api.xn--bcher-kva.test"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                accept_scope(value, None, ALLOWED)

    def test_legacy_numeric_hosts_do_not_enter_host_only_scope(self):
        for value in ("127.1", "2130706433", "0x7f000001", "0177.0.0.1", "0x7f.1", "shop.123"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                accept_scope(value, None, ALLOWED)

    def test_fixture_values_are_synthetic(self):
        self.assertEqual(DATA["cookie"], {"name": "fixture_session", "value": "synthetic-only"})
        for _, name, _ in DATA["domain_cases"] + DATA["host_only_cases"]:
            self.assertTrue(name.lower().endswith(".test") or name == "test")


def add_case(index, label, request_host, expected, host_only):
    def check(self):
        attribute = None if host_only else DATA["domain_attribute"]
        scope = accept_scope(DATA["origin_host"], attribute, ALLOWED)
        self.assertEqual(eligible(scope, request_host), expected, label)
    prefix = "host_only" if host_only else "domain"
    setattr(ScopePolicyTests, f"test_{prefix}_{index}", check)


for index, case in enumerate(DATA["domain_cases"]):
    add_case(index, *case, False)
for index, case in enumerate(DATA["host_only_cases"]):
    add_case(index, *case, True)


if __name__ == "__main__":
    unittest.main()
