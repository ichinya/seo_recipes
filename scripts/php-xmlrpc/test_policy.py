import json
import unittest
from pathlib import Path

from policy import review


def sample():
    return json.loads(Path(__file__).with_name('sample.json').read_text(encoding='utf-8'))


class ContractTests(unittest.TestCase):
    def test_inventory(self):
        for version, expected in [('4.11.7', 'UPDATE'), ('4.11.8', 'STATIC_CLIENT'),
                                  ('4.11.10', 'STATIC_CLIENT'), ('4.11.8-rc1', 'UNKNOWN_BUILD'),
                                  ('dev-main', 'UNKNOWN_BUILD'), (None, 'UNKNOWN_BUILD')]:
            with self.subTest(version=version):
                self.assertEqual(review(dict(sample(), installed=version, locked=version)), expected)
        self.assertEqual(review(dict(sample(), installed='4.11.7')), 'MISMATCH')
        self.assertEqual(review(dict(sample(), official_release=False)), 'UNKNOWN_BUILD')

    def test_explicit_policy_only(self):
        self.assertEqual(review(sample()), 'STATIC_CLIENT')
        for field in sample():
            data = sample()
            del data[field]
            with self.subTest(missing=field):
                self.assertNotEqual(review(data), 'STATIC_CLIENT')
        for key in ('return_source', 'loads_generated_code'):
            for value in (True, 0, 'false'):
                self.assertEqual(review(dict(sample(), **{key: value})), 'CODEGEN_REVIEW')

    def test_endpoint_binding(self):
        for changes in (dict(endpoint='https://other.test/rpc'), dict(redirected=True)):
            self.assertEqual(review(dict(sample(), **changes)), 'UNAPPROVED_ENDPOINT')

    def test_reject_metadata_drift_as_data(self):
        for changed in ([], [['unknown', 'int']], [['string', 'unknown']], ['int'],
                        [['string', 'int'], ['string', 'string']], [[None, 'int']]):
            report = sample()
            report['signatures']['catalog.title'] = changed
            self.assertEqual(review(report), 'SCHEMA_DRIFT')
        extra = sample()
        extra['signatures']['catalog.unlisted'] = [['boolean']]
        self.assertEqual(review(extra), 'SCHEMA_DRIFT')
