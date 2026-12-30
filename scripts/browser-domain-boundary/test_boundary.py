import json
from pathlib import Path
import unittest

from boundary import evaluate, hostname


def sample():
    return json.loads(Path(__file__).with_name('chain.json').read_text(encoding='utf-8'))


class DomainBoundary(unittest.TestCase):
    def test_exact_or_one_label(self):
        for host in ('shop.test', 'en.shop.test', 'assets.static.test'):
            self.assertEqual(hostname('https://' + host.upper() + ':443/path'), host)
        for host in ('static.test', 'a.b.shop.test', 'admin.shop.test', 'private.static.test',
                     'shop.test.invalid', 'myshop.test', 'other.test', 'shop.test.', '127.0.0.1'):
            with self.subTest(host=host):
                self.assertIsNone(hostname('https://' + host))

    def test_unapproved_url_forms(self):
        for url in ('http://shop.test', 'https://shop.test:8443', 'https://user@shop.test',
                    'https://[::1]', 'https://тест.shop.test', 'https://bad name.shop.test', None):
            self.assertIsNone(hostname(url))

    def test_redirect_rechecks_destination_before_acceptance(self):
        self.assertEqual(evaluate(sample()), 'ACCEPT')
        chain = sample()
        chain[1]['url'] = 'https://other.test/product'
        self.assertEqual(evaluate(chain), 'REDIRECT')
        chain[0]['location'] = chain[1]['url']
        self.assertEqual(evaluate(chain), 'DOMAIN')

    def test_dns_on_every_hop(self):
        for step in (0, 1):
            for value in ([], None, ['invalid'], ['::1'], ['10.0.0.1'], ['169.254.1.1'],
                          ['93.184.216.35', '192.168.10.1'], ['ff02::1'], ['fc00::1']):
                chain = sample()
                chain[step]['answers'] = value
                self.assertEqual(evaluate(chain), 'DNS')

    def test_peer_and_tls(self):
        for field, value, reason in [('resolved_host', 'shop.test', 'DNS'),
                                     ('peer', '93.184.216.34', 'CONNECTION'),
                                     ('tls_verified', False, 'CONNECTION')]:
            chain = sample()
            chain[1][field] = value
            self.assertEqual(evaluate(chain), reason)

    def test_loop_uses_request_identity(self):
        for start, destination, expected in [
            ('/old', 'SHOP.TEST/old', 'LOOP'),
            ('/old', 'shop.test:443/old', 'LOOP'),
            ('/old', 'SHOP.TEST:443/old#details', 'LOOP'),
            ('', 'shop.test/', 'LOOP'),
            ('/old', 'shop.test/Old', 'ACCEPT'),
            ('/old?p=A', 'shop.test/old?p=a', 'ACCEPT'),
        ]:
            with self.subTest(start=start, destination=destination):
                chain = sample()
                chain[0]['url'] = 'https://shop.test' + start
                chain[0]['location'] = chain[1]['url'] = 'https://' + destination
                chain[1]['resolved_host'] = 'shop.test'
                self.assertEqual(evaluate(chain), expected)

    def test_incomplete_or_looping(self):
        self.assertEqual(evaluate([]), 'LENGTH')
        self.assertEqual(evaluate(sample() * 3), 'LENGTH')
        self.assertEqual(evaluate(sample()[:1]), 'HTTP')
        chain = sample()
        chain[0]['location'] = chain[1]['url'] = chain[0]['url']
        self.assertEqual(evaluate(chain), 'LOOP')
