import copy
import ipaddress
import unittest

from check import address, check_basin_export, check_local, corpus, in_cidr, local_values


class IPProfile(unittest.TestCase):
    def test_hand_labelled_corpus(self):
        rows = corpus()
        self.assertEqual(len(rows), 23)
        check_local(rows)

    def test_private_is_not_global_reachability(self):
        for value in ('127.0.0.1', '169.254.1.1', '::1', 'fe80::1', '192.0.2.1', '::ffff:10.0.0.1'):
            with self.subTest(value=value):
                self.assertTrue(ipaddress.ip_address(value).is_private)
                self.assertIs(local_values(value)['ip_is_private'], False)

    def test_private_boundaries(self):
        for value, expected in [('9.255.255.255', False), ('10.0.0.0', True),
                                ('10.255.255.255', True), ('11.0.0.0', False),
                                ('172.15.255.255', False), ('172.16.0.0', True),
                                ('172.31.255.255', True), ('172.32.0.0', False),
                                ('fbff:ffff::1', False), ('fc00::', True),
                                ('fdff:ffff::1', True), ('fe00::', False)]:
            with self.subTest(value=value):
                self.assertIs(local_values(value)['ip_is_private'], expected)

    def test_host_bits_are_ignored(self):
        for value in ('10.0.0.0', '10.255.255.255', '11.0.0.0', None, 'invalid'):
            self.assertEqual(in_cidr(value, '10.1.2.3/8'), in_cidr(value, '10.0.0.0/8'))

    def test_mapped_ipv6_does_not_match_ipv4_cidr(self):
        self.assertEqual(local_values('::ffff:10.0.0.1')['ip_version'], 6)
        self.assertIs(in_cidr('::ffff:10.0.0.1', '10.0.0.0/8'), False)
        self.assertIs(in_cidr('::ffff:10.0.0.1', '::ffff:10.0.0.0/104'), True)
        self.assertIs(in_cidr('10.0.0.1', '::/0'), False)

    def test_invalid_is_null_not_false(self):
        for value in (None, '', 'not-an-ip'):
            self.assertIsNone(in_cidr(value, '0.0.0.0/0'))
            self.assertIsNone(local_values(value)['ip_is_private'])
        self.assertIsNone(local_values(None)['is_ipv4'])
        self.assertIs(local_values('not-an-ip')['is_ipv4'], False)

    def test_bad_cidr_fails_before_null_ip(self):
        for cidr in (None, '', '10.0.0.0', '10.0.0.0/33', '::/129', '10.0.0.0/255.0.0.0',
                     'bad/8', 'client_ip', 'fe80::%eth0/64'):
            with self.subTest(cidr=cidr), self.assertRaises(ValueError):
                in_cidr(None, cidr)

    def test_normalization_preserves_address(self):
        self.assertEqual(local_values('2001:0DB8:0:0:0:0:0:1')['ip_normalize'], '2001:db8::1')

    def test_local_input_limits_are_explicit(self):
        for value in (123, True, b'127.0.0.1', 'fe80::1%eth0', '1' * 129):
            with self.subTest(value=value), self.assertRaises(ValueError):
                address(value)
        self.assertIsNone(address(' 192.0.2.1'))
        self.assertIsNone(address('192.000.2.1'))


class ExportValidation(unittest.TestCase):
    def setUp(self):
        self.rows = corpus()
        # A simulated export tests the validator, not Cloudflare or XXH3 itself.
        self.export = [dict(event_id=r['event_id'], **r['expected'],
                            ip_hash_hint=None if r['expected']['ip_normalize'] is None else '0') for r in self.rows]

    def test_reordered_export_preserves_all_events(self):
        check_basin_export(self.rows, self.export[::-1])

    def test_only_declared_mapped_canonical_forms_are_allowed(self):
        for value in ('::ffff:a00:1', '::ffff:10.0.0.1'):
            self.export[18]['ip_normalize'] = value
            check_basin_export(self.rows, self.export)

    def test_expanded_and_uppercase_normalization_rejected(self):
        for value in ('2001:0DB8:0:0:0:0:0:1', '2001:db8:0:0:0:0:0:1', '2001:DB8::1'):
            self.export[12]['ip_normalize'] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'noncanonical'):
                check_basin_export(self.rows, self.export)

    def test_mapped_noncanonical_spellings_rejected(self):
        for value in ('::FFFF:a00:1', '::FFFF:10.0.0.1', '0:0:0:0:0:ffff:a00:1',
                      '0:0:0:0:0:ffff:10.0.0.1'):
            self.export[18]['ip_normalize'] = value
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'noncanonical'):
                check_basin_export(self.rows, self.export)

    def test_lost_or_duplicate_event_rejected(self):
        for export in (self.export[:-1], self.export + self.export[:1],
                       self.export[:-1] + self.export[:1]):
            with self.assertRaises(ValueError):
                check_basin_export(self.rows, export)

    def test_null_to_false_coercion_rejected(self):
        self.export[-1]['ip_is_private'] = False
        with self.assertRaisesRegex(ValueError, 'ip_is_private mismatch'):
            check_basin_export(self.rows, self.export)

    def test_missing_fields_are_not_null(self):
        for name in ('ip_is_private', 'ip_normalize', 'ip_hash_hint'):
            export = copy.deepcopy(self.export)
            del export[-1][name]
            with self.assertRaises(ValueError):
                check_basin_export(self.rows, export)

    def test_integer_is_not_boolean(self):
        self.export[0]['ip_is_private'] = 1
        with self.assertRaises(ValueError):
            check_basin_export(self.rows, self.export)

    def test_hash_hint_roundtrip_preserves_uint64(self):
        self.export[0]['ip_hash_hint'] = str(2**64 - 1)
        check_basin_export(self.rows, self.export)
        for hint in (2**64 - 1, str(2**64), '-1', '1.0', '٠'):
            self.export[0]['ip_hash_hint'] = hint
            with self.subTest(hint=hint), self.assertRaises(ValueError):
                check_basin_export(self.rows, self.export)

    def test_changed_normalized_address_rejected(self):
        self.export[0]['ip_normalize'] = '192.0.2.99'
        with self.assertRaises(ValueError):
            check_basin_export(self.rows, self.export)


if __name__ == '__main__':
    unittest.main()
