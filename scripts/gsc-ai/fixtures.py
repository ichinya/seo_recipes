import unittest

def normalize(response, dimensions):
    if not isinstance(response, dict):
        raise ValueError("invalid response")
    rows = response.get("rows", [])
    result = {}
    for row in rows:
        keys = tuple(row.get("keys", []))
        if len(keys) != len(dimensions) or keys in result:
            raise ValueError("invalid or duplicate keys")
        clicks, impressions = row["clicks"], row["impressions"]
        if not 0 <= clicks <= impressions:
            raise ValueError("invalid counts")
        result[keys] = (clicks, impressions)
    return result

def partition(store, key, response, dimensions):
    rows = normalize(response, dimensions)
    store[key] = rows

class Fixtures(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(normalize({}, ["page"]), {})
    def test_no_position(self):
        self.assertEqual(normalize({"rows":[{"keys":["/a"],"clicks":2,"impressions":10}]}, ["page"]), {("/a",):(2,10)})
    def test_bad_keys(self):
        with self.assertRaises(ValueError):
            normalize({"rows":[{"keys":[],"clicks":0,"impressions":0}]}, ["page"])
    def test_reimport(self):
        s = {}
        x = {"rows":[{"keys":["/a"],"clicks":2,"impressions":10}]}
        partition(s, ("property","generativeAi","web","2026-12-01"), x, ["page"])
        partition(s, ("property","generativeAi","web","2026-12-01"), x, ["page"])
        self.assertEqual(len(s), 1)
        self.assertEqual(sum(v[0] for v in next(iter(s.values())).values()), 2)
    def test_scopes(self):
        s = {}
        for scope in ("generativeAi","default"):
            partition(s, ("property",scope,"web","2026-12-01"), {}, ["page"])
        self.assertEqual(len(s), 2)
    def test_invalid_response(self):
        with self.assertRaises(ValueError):
            normalize(None, [])
if __name__ == "__main__":
    unittest.main()
