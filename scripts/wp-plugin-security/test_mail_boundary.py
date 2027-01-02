"""Execute transformations and inspect their output, using only inert canaries."""
from dataclasses import replace
from html import escape, unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import unittest

from mail_boundary import (Mail, MailBoundary, PREVIEW_POLICY, PublicCopy,
                           canary_failures)


READER = frozenset({'view_email_logs'})


class Tree(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.nodes = []
        self.text = []
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.nodes.append((tag, attrs))

    def handle_data(self, data):
        self.text.append(data)


class MailIsolation(unittest.TestCase):
    def setUp(self):
        self.fixture = json.loads(Path(__file__).with_name('mail-fixtures.json').read_text(encoding='utf-8'))
        self.model = MailBoundary()
        for item in self.fixture['public_copy']:
            self.model.publish(PublicCopy(**item))
        self.reset = Mail(**self.fixture['reset'])
        # One upstream entity decode is deliberately before the rendering boundary.
        self.notification = replace(Mail(**self.fixture['notification']),
                                    body=unescape(self.fixture['notification']['body']))
        self.baseline = self.model.public_surfaces()

    def assert_preview(self, source, mail):
        outer = Tree(source)
        self.assertEqual([tag for tag, _ in outer.nodes], ['iframe'])
        self.assertEqual(outer.text, [])
        attributes = dict(outer.nodes[0][1])
        self.assertEqual(set(attributes), {'title', 'sandbox', 'referrerpolicy', 'srcdoc'})
        self.assertEqual(len(attributes), len(outer.nodes[0][1]))
        self.assertEqual(attributes['sandbox'], '')
        self.assertEqual(attributes['referrerpolicy'], 'no-referrer')
        inner = Tree(attributes['srcdoc'])
        self.assertEqual([tag for tag, _ in inner.nodes],
                         ['html', 'head', 'meta', 'meta', 'body', 'h2', 'p', 'pre'])
        self.assertEqual(dict(inner.nodes[3][1]),
                         {'http-equiv': 'Content-Security-Policy', 'content': PREVIEW_POLICY})
        self.assertEqual(inner.text, [mail.subject, mail.recipient, mail.body])

    def test_reset_reaches_only_memory_outbox_without_public_side_effects(self):
        log_id = self.model.deliver(self.reset)
        self.assertEqual(self.model.outbox, [self.reset])
        after = self.model.public_surfaces()
        for name, before in self.baseline.items():
            if name != 'diagnostics':
                self.assertEqual(after[name], before, name)
        after['authorized-reset-preview'] = self.model.view_log(log_id, READER).body
        self.assertEqual(canary_failures(after, self.fixture['reset_canaries']), [])

    def test_all_reset_fields_are_redacted_even_for_authorized_reader(self):
        log_id = self.model.deliver(self.reset)
        expected = Mail('reset', '[redacted]', '[redacted]', '[redacted]')
        self.assertEqual(self.model.logs[log_id], expected)
        self.assert_preview(self.model.view_log(log_id, READER).body, expected)

    def test_reset_classification_is_independent_of_entry_route(self):
        for route in ('/wp-login.php', '/account/recover', '/contact', '/'):
            with self.subTest(route=route):
                log_id = self.model.deliver(self.reset, source_route=route)
                surfaces = self.model.public_surfaces()
                surfaces['preview'] = self.model.view_log(log_id, READER).body
                self.assertEqual(canary_failures(surfaces, self.fixture['reset_canaries']), [])
        self.assertEqual(len(self.model.outbox), 4)

    def test_diagnostics_do_not_retain_source_route_or_mail(self):
        self.model.deliver(self.reset, source_route='/SYNTHETIC_ROUTE_CANARY')
        self.assertEqual(self.model.events, [{'category': 'reset', 'delivery': 'in-memory'}])
        self.assertEqual(canary_failures(self.model.public_surfaces(),
                                        ['SYNTHETIC_ROUTE_CANARY']), [])

    def test_private_notification_is_available_only_to_log_reader(self):
        log_id = self.model.deliver(self.notification)
        allowed = self.model.view_log(log_id, READER)
        self.assertEqual(allowed.status, 200)
        self.assert_preview(allowed.body, self.notification)
        self.assertEqual(canary_failures(self.model.public_surfaces(),
                                        self.fixture['notification_canaries']), [])

    def test_guest_and_low_privilege_cannot_reuse_authorized_preview(self):
        log_id = self.model.deliver(self.notification)
        self.model.view_log(log_id, READER)
        for capabilities in (frozenset(), frozenset({'read'}), 'view_email_logs', None):
            with self.subTest(capabilities=capabilities):
                response = self.model.view_log(log_id, capabilities)
                self.assertEqual((response.status, response.body), (403, 'Forbidden'))
                self.assertEqual(canary_failures({'denied': response.body},
                                                self.fixture['notification_canaries']), [])

    def test_denial_does_not_disclose_whether_record_exists(self):
        log_id = self.model.deliver(self.notification)
        self.assertEqual(self.model.view_log(log_id), self.model.view_log(999))
        for missing in (999, True, '1', None):
            self.assertEqual(self.model.view_log(missing, READER).status, 404)

    def test_every_private_response_is_non_cacheable_and_non_indexable(self):
        log_id = self.model.deliver(self.notification)
        for response in (self.model.view_log(log_id, READER), self.model.view_log(log_id),
                         self.model.view_log(999, READER)):
            self.assertEqual(dict(response.headers),
                             {'Cache-Control': 'private, no-store', 'X-Robots-Tag': 'noindex'})
        self.assertEqual(self.model.public_cache,
                         {key.removeprefix('cache/'): value for key, value in self.baseline.items()
                          if key.startswith('cache/')})

    def test_decoded_and_nested_entities_stay_literal_in_subject_recipient_and_body(self):
        for raw in ('<canary data-note="fixture & text">visible</canary>',
                    '&lt;canary&gt;visible&lt;/canary&gt;',
                    '&amp;lt;canary&amp;gt;visible&amp;lt;/canary&amp;gt;',
                    '"quoted" & café <sample>',
                    '<img src="https://never-fetch.invalid/pixel">'):
            with self.subTest(raw=raw):
                content = unescape(raw)
                mail = Mail('notification', content + '@fixture.invalid', content, content)
                log_id = self.model.deliver(mail)
                self.assert_preview(self.model.view_log(log_id, READER).body, mail)

    def test_shape_check_detects_inert_markup_inserted_as_html(self):
        log_id = self.model.deliver(self.notification)
        preview = self.model.view_log(log_id, READER).body
        document = dict(Tree(preview).nodes[0][1])['srcdoc']
        broken = document.replace(escape(self.notification.body, quote=True), self.notification.body)
        mutated = preview.replace(escape(document, quote=True), escape(broken, quote=True))
        with self.assertRaises(AssertionError):
            self.assert_preview(mutated, self.notification)

    def test_shape_check_detects_removed_or_weakened_sandbox(self):
        log_id = self.model.deliver(self.notification)
        preview = self.model.view_log(log_id, READER).body
        for replacement in ('', 'sandbox="allow-scripts"', 'sandbox="allow-same-origin"'):
            with self.subTest(replacement=replacement), self.assertRaises(AssertionError):
                self.assert_preview(preview.replace('sandbox=""', replacement), self.notification)

    def test_shape_check_detects_relaxed_policy(self):
        log_id = self.model.deliver(self.notification)
        preview = self.model.view_log(log_id, READER).body
        weakened = preview.replace('default-src', 'script-src')
        with self.assertRaises(AssertionError):
            self.assert_preview(weakened, self.notification)

    def test_language_scope_and_requested_rows_are_exact(self):
        self.model.deliver(self.reset)
        original = self.fixture['public_copy'][0]['original']
        for language in self.model.translation_languages:
            response = self.model.translations(language, 'en_US', [original, 'unknown'])
            self.assertEqual(response.status, 200)
            self.assertEqual(json.loads(response.body),
                             {original: self.model.dictionary[language][original]})
            self.assertEqual(canary_failures({'response': response.body},
                                            self.fixture['reset_canaries']), [])
            self.assertEqual(json.loads(self.model.translations(language, 'en_US', []).body), {})

    def test_invalid_language_and_source_do_not_fall_back_to_all_rows(self):
        for language in ('en_US', 'fr_FR', 'ru_RU extra', '', None, ['ru_RU']):
            with self.subTest(language=language):
                self.assertEqual(self.model.translations(language, 'en_US', ['anything']),
                                 self.model.translations('invalid', 'en_US', []))
        for source in ('ru_RU', '', None, ['en_US']):
            self.assertEqual(self.model.translations('ru_RU', source, []).status, 400)
        for originals in (None, 'text', [None], [1]):
            self.assertEqual(self.model.translations('ru_RU', 'en_US', originals).status, 400)

    def test_mail_cannot_be_submitted_to_public_copy_path(self):
        for value in (self.reset, self.notification, {'original': self.reset.body}, None,
                      PublicCopy('fr_FR', 'text', 'text')):
            with self.subTest(value=type(value).__name__), self.assertRaises(ValueError):
                self.model.publish(value)
        self.assertEqual(self.model.public_surfaces(), self.baseline)

    def test_invalid_mail_has_no_side_effects(self):
        for mail in (replace(self.reset, category='public'), replace(self.reset, body=None),
                     replace(self.reset, subject=''), replace(self.reset, recipient='real@example.com'),
                     self.fixture['reset']):
            with self.subTest(mail=type(mail).__name__), self.assertRaises(ValueError):
                self.model.deliver(mail)
        self.assertEqual((self.model.logs, self.model.outbox, self.model.events), ({}, [], []))
        self.assertEqual(self.model.public_surfaces(), self.baseline)

    def test_canary_check_detects_dictionary_cache_and_diagnostic_leaks(self):
        marker = self.fixture['reset_canaries'][0]
        for surface in ('dictionary', 'cache/ru_RU', 'diagnostics', 'denied-response'):
            with self.subTest(surface=surface):
                mutated = dict(self.baseline, **{surface: marker})
                failures = canary_failures(mutated, self.fixture['reset_canaries'])
                self.assertEqual(failures, [surface])
                self.assertNotIn(marker, json.dumps(failures))


if __name__ == '__main__':
    unittest.main()
