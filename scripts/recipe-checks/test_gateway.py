"""Offline checks for a synthetic, authenticated AI Gateway. No HTTP or secrets."""
import unittest

HOST = 'https://ai.example.com'
GATEWAY = 'Bearer gateway-canary'
PROVIDER = 'Bearer provider-canary'
REST = {'authorization': GATEWAY}
COMPAT = {'cf-aig-authorization': GATEWAY}
NATIVE = {**COMPAT, 'authorization': PROVIDER}

# These are the six allowed operation profiles of this demo, not a provider registry.
PROFILES = {
    '/run': ('envelope', None, REST),
    '/v1/chat/completions': ('messages', 'openai/demo', REST),
    '/v1/responses': ('input', 'openai/demo', REST),
    '/v1/messages': ('messages', 'anthropic/demo', REST),
    '/openai/v1/chat/completions': ('messages', 'demo', NATIVE),
    '/compat/chat/completions': ('messages', 'openai/demo', COMPAT),
}


def preflight(url, shape, model, credentials, *, method='POST', dns=None,
              redirected=False, access=None, byok=False):
    """Compare only credential headers. Access is a separate, preceding check."""
    if redirected is not False or dns != 'active' or access != 'verified':
        return 'stop'
    if method != 'POST' or not url.startswith(HOST + '/'):
        return 'deny'
    profile = PROFILES.get(url[len(HOST):])
    if not profile:
        return 'unknown'
    expected_shape, expected_model, required = profile
    if type(byok) is not bool:
        return 'unknown'
    if byok:
        if required != NATIVE:
            return 'unknown'
        required = COMPAT  # Stored upstream credential in this specific profile.
    normalized = {key.lower(): value for key, value in credentials.items()}
    if len(normalized) != len(credentials) or normalized != required:
        return 'deny'
    if (shape, model) != (expected_shape, expected_model):
        return 'deny'
    return 'ready'


def classify(*, stage='http', status=None, code=None, fragment=False,
             continuation_matches=True, complete=False):
    """Only complete, unambiguous synthetic replies can be consumed."""
    if fragment or continuation_matches is not True or stage == 'timeout':
        return 'reconcile'
    if stage in ('dns', 'tcp', 'tls', 'access'):
        return stage
    if stage != 'http':
        return 'unknown'
    if status in (301, 302, 303, 307, 308):
        return 'stop'
    if status == 200 and complete is True and code is None:
        return 'complete'
    return {(403, 2036): 'feature', (403, 2042): 'account',
            (401, 2009): 'provider-auth', (200, None): 'reconcile'}.get(
                (status, code), 'unknown')


class Gateway(unittest.TestCase):
    @staticmethod
    def checked(*args, **options):
        return preflight(*args, **({'dns': 'active', 'access': 'verified'} | options))

    def test_routes(self):
        for path, shape, model, headers in [
            ('/run', 'envelope', None, {'Authorization': GATEWAY}),
            ('/v1/chat/completions', 'messages', 'openai/demo', {'Authorization': GATEWAY}),
            ('/v1/responses', 'input', 'openai/demo', {'Authorization': GATEWAY}),
            ('/v1/messages', 'messages', 'anthropic/demo', {'Authorization': GATEWAY}),
            ('/openai/v1/chat/completions', 'messages', 'demo',
             {'cf-aig-authorization': GATEWAY, 'Authorization': PROVIDER}),
            ('/compat/chat/completions', 'messages', 'openai/demo', {'cf-aig-authorization': GATEWAY}),
        ]:
            with self.subTest(path=path):
                args = (HOST + path, shape, model)
                self.assertEqual(self.checked(*args, headers), 'ready')
                for bad in [{}, {'Authorization': PROVIDER}, {'Authorization': 'Access'},
                            headers | {'x-api-key': PROVIDER}]:
                    self.assertEqual(self.checked(*args, bad), 'deny')
                self.assertEqual(self.checked(HOST + path, shape, 'wrong', headers), 'deny')
                self.assertEqual(self.checked(HOST + path, 'wrong', model, headers), 'deny')
                for blocked in [dict(redirected=True), dict(dns='pending_dcv'), dict(access='missing')]:
                    self.assertEqual(self.checked(*args, headers, **blocked), 'stop')

    def test_audiences_and_destinations(self):
        for observed in [{}, dict(dns='active'), dict(access='verified')]:
            self.assertEqual(preflight(HOST + '/run', 'envelope', None, REST, **observed), 'stop')
        args = (HOST + '/openai/v1/chat/completions', 'messages', 'demo')
        self.assertEqual(self.checked(*args, COMPAT, byok='unknown'), 'unknown')
        self.assertEqual(self.checked(*args, COMPAT), 'deny')
        self.assertEqual(self.checked(*args, COMPAT, byok=True), 'ready')
        self.assertEqual(self.checked(*args, NATIVE, byok=True), 'deny')
        self.assertEqual(self.checked(*args, {'authorization': GATEWAY,
                                           'cf-aig-authorization': PROVIDER}), 'deny')
        self.assertEqual(self.checked(HOST + '/run', 'envelope', None,
                                   REST | {'Authorization': PROVIDER}), 'deny')
        for wrong in ['https://ai.example.com.other.test/run', 'https://provider.test/run']:
            self.assertEqual(self.checked(wrong, 'envelope', None, REST), 'deny')
        for path in ['/v1/v1/messages', '/ai/run', '/unknown']:
            self.assertEqual(self.checked(HOST + path, 'envelope', None, REST), 'unknown')

    def test_transport_and_http_evidence(self):
        for stage in ['dns', 'tcp', 'tls', 'access']:
            self.assertEqual(classify(stage=stage), stage)
        for status, code, result in [(403, 2036, 'feature'), (403, 2042, 'account'),
                                     (401, 2009, 'provider-auth'), (403, 2009, 'unknown'),
                                     (403, None, 'unknown'), (307, None, 'stop')]:
            self.assertEqual(classify(status=status, code=code), result)
        self.assertEqual(classify(status=200, complete=True), 'complete')

    def test_ambiguous_operations(self):
        self.assertEqual(classify(status=200, complete='unknown'), 'reconcile')
        self.assertEqual(classify(status=200, complete=True, continuation_matches='unknown'),
                         'reconcile')
        for case in [dict(stage='timeout'), dict(status=200), dict(status=200, fragment='SSE'),
                     dict(status=200, fragment='tool'), dict(status=200, complete=True,
                                                             continuation_matches=False)]:
            self.assertEqual(classify(**case), 'reconcile')
