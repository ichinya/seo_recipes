"""Offline contract oracle, not Cloudflare runtime or browser emulation."""
import unittest

def public_path(host, path, expected_host):
    return host == expected_host and (path == "/health" or path.startswith("/assets/"))

def consent_ok(events):
    allowed = False
    for event in events:
        if event == "grant":
            allowed = True
        elif event in ("deny", "revoke"):
            allowed = False
        elif event == "beacon" and not allowed:
            return False
    return True

class Fixtures(unittest.TestCase):
    def test_exact(self):
        self.assertTrue(public_path("app.example.test", "/health", "app.example.test"))
    def test_neighbors(self):
        for path in ("/health/", "/health-details", "/admin", "/assets-private/a.css"):
            self.assertFalse(public_path("app.example.test", path, "app.example.test"))
    def test_wildcard(self):
        self.assertTrue(public_path("app.example.test", "/assets/a.css", "app.example.test"))
    def test_hostname(self):
        self.assertFalse(public_path("other.example.test", "/health", "app.example.test"))
    def test_before_consent(self):
        self.assertFalse(consent_ok(["beacon", "grant"]))
    def test_deny(self):
        self.assertFalse(consent_ok(["deny", "beacon"]))
    def test_grant(self):
        self.assertTrue(consent_ok(["grant", "beacon"]))
    def test_revoke(self):
        self.assertFalse(consent_ok(["grant", "beacon", "revoke", "beacon"]))

if __name__ == "__main__":
    unittest.main()
