"""Offline contract test; no HTTP requests and no WordPress runtime."""
import unittest
from urllib.parse import urljoin

def valid_redirect(status, location, base, allowed):
    return status in (301, 302, 303, 307, 308) and bool(location) and urljoin(base, location) in allowed

class RedirectTests(unittest.TestCase):
    def test_public(self):
        self.assertTrue(valid_redirect(302, "/public-a/", "https://example.test/?random", {"https://example.test/public-a/"}))
    def test_private(self):
        self.assertFalse(valid_redirect(302, "/private/", "https://example.test/?random", {"https://example.test/public-a/"}))
    def test_external(self):
        self.assertFalse(valid_redirect(302, "https://other.test/public-a/", "https://example.test/?random", {"https://example.test/public-a/"}))
    def test_missing(self):
        self.assertFalse(valid_redirect(302, "", "https://example.test/?random", set()))
    def test_not_redirect(self):
        self.assertFalse(valid_redirect(200, "/public-a/", "https://example.test/?random", {"https://example.test/public-a/"}))

if __name__ == "__main__":
    unittest.main()
