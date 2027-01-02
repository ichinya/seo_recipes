"""Offline mail-isolation contract, not a WordPress/plugin implementation.

No sockets, HTTP client, database, real mail or reset tokens are used. The caller
supplies trusted message classification and capabilities, as a staging adapter
would obtain from the application. This model does not authenticate a caller.
"""
from dataclasses import dataclass
from html import escape
import json


PRIVATE_HEADERS = (('Cache-Control', 'private, no-store'), ('X-Robots-Tag', 'noindex'))
PREVIEW_POLICY = "default-src 'none'; base-uri 'none'; form-action 'none'"


@dataclass(frozen=True)
class Response:
    status: int
    body: str
    headers: tuple = PRIVATE_HEADERS


@dataclass(frozen=True)
class PublicCopy:
    language: str
    original: str
    translated: str


@dataclass(frozen=True)
class Mail:
    category: str
    recipient: str
    subject: str
    body: str


def render_preview(mail):
    """Display text in an isolated frame; intentionally no rich-HTML sanitizer."""
    document = (
        '<!doctype html><html><head><meta charset="utf-8">'
        '<meta http-equiv="Content-Security-Policy" content="'
        + escape(PREVIEW_POLICY, quote=True)
        + '"></head><body><h2>' + escape(mail.subject, quote=True)
        + '</h2><p>' + escape(mail.recipient, quote=True)
        + '</p><pre>' + escape(mail.body, quote=True)
        + '</pre></body></html>'
    )
    return ('<iframe title="Email preview" sandbox="" referrerpolicy="no-referrer" '
            'srcdoc="' + escape(document, quote=True) + '"></iframe>')


def canary_failures(surfaces, canaries):
    """Report surface names only; never echo a matching confidential value."""
    return sorted(name for name, value in surfaces.items()
                  if any(marker in value for marker in canaries))


class MailBoundary:
    """Small executable model with independent public and private storage."""

    def __init__(self):
        self.default_language = 'en_US'
        self.translation_languages = ('ru_RU', 'de_DE')
        self.dictionary = {language: {} for language in self.translation_languages}
        self.public_cache = {}
        self.outbox = []
        self.logs = {}
        self.events = []

    def publish(self, copy):
        # PublicCopy is produced by a trusted publishing path, never from mail.
        if (type(copy) is not PublicCopy
                or copy.language not in self.translation_languages
                or not all(isinstance(value, str) and value
                           for value in (copy.original, copy.translated))):
            raise ValueError('Invalid public copy')
        self.dictionary[copy.language][copy.original] = copy.translated
        self.public_cache.clear()

    def public_page(self, language):
        if not isinstance(language, str) or language not in (
                self.default_language, *self.translation_languages):
            return Response(400, 'Invalid language')
        if language not in self.public_cache:
            if language == self.default_language:
                texts = sorted({text for rows in self.dictionary.values() for text in rows})
            else:
                texts = list(self.dictionary[language].values())
            self.public_cache[language] = '<main>' + ''.join(
                '<p>' + escape(text, quote=True) + '</p>' for text in texts) + '</main>'
        return Response(200, self.public_cache[language], (('Cache-Control', 'public, max-age=60'),))

    def translations(self, language, original_language, originals):
        # Membership and the source language are checked before selecting rows.
        if (not isinstance(language, str) or language not in self.translation_languages
                or original_language != self.default_language
                or not isinstance(originals, list)
                or not all(isinstance(text, str) for text in originals)):
            return Response(400, 'Invalid translation request')
        rows = self.dictionary[language]
        selected = {text: rows[text] for text in originals if text in rows}
        return Response(200, json.dumps(selected, ensure_ascii=False))

    def deliver(self, mail, *, source_route='/'):
        if (type(mail) is not Mail or mail.category not in ('reset', 'notification')
                or not isinstance(source_route, str)
                or not all(isinstance(value, str) and value
                           for value in (mail.recipient, mail.subject, mail.body))
                or not mail.recipient.endswith('.invalid')):
            raise ValueError('Only complete synthetic mail is accepted')
        # Classification does not depend on a URL spelling. source_route is not
        # retained in diagnostics because real request URLs may hold secrets.
        self.outbox.append(mail)
        log_id = len(self.logs) + 1
        self.logs[log_id] = (Mail('reset', '[redacted]', '[redacted]', '[redacted]')
                             if mail.category == 'reset' else mail)
        self.events.append({'category': mail.category, 'delivery': 'in-memory'})
        return log_id

    def view_log(self, log_id, capabilities=frozenset()):
        # Check authority before looking up an ID, including after an allowed view.
        if type(capabilities) is not frozenset or 'view_email_logs' not in capabilities:
            return Response(403, 'Forbidden')
        if type(log_id) is not int or log_id not in self.logs:
            return Response(404, 'Not found')
        return Response(200, render_preview(self.logs[log_id]))

    def public_surfaces(self):
        surfaces = {'dictionary': json.dumps(self.dictionary, ensure_ascii=False),
                    'diagnostics': json.dumps(self.events, ensure_ascii=False)}
        for language in (self.default_language, *self.translation_languages):
            surfaces['page/' + language] = self.public_page(language).body
        for key, body in self.public_cache.items():
            surfaces['cache/' + key] = body
        return surfaces
