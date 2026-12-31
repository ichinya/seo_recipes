"""Synthetic traces only. No live keys, network access, token parsing or signing."""
from dataclasses import replace
from unittest import TestCase
from unittest.mock import Mock

from policy import Application, CERTS, ISSUER, KEYS, check

NOW = 1_800_000_000
PQ = Application('article-admin', 'ML-DSA-44')
RSA = Application('legacy-admin', 'RS256')


def observation(app=PQ, kid='current'):
    claims = dict(iss=ISSUER, aud=[app.audience], type='app', sub='user-a',
                  iat=NOW - 30, nbf=NOW, exp=NOW + 60, groups=['editors'])
    proof = dict(verified=True, kid=kid, algorithm=app.algorithm, claims=claims)
    return dict(algorithm=app.algorithm, kid=kid, verification=proof)


def snapshot(app=PQ, ids=('current', 'previous')):
    return dict(source=app.endpoint, expires_at=NOW + 60,
                keys=[dict(kid=k, algorithm=app.algorithm) for k in ids])


class AccessTrace(TestCase):
    def setUp(self):
        self.refresh = Mock(return_value=snapshot(ids=('next', 'current')))

    def evaluate(self, row, keys=None, app=PQ):
        return check(app, row, snapshot(app) if keys is None else keys, self.refresh, NOW)

    def test_allowed_profiles(self):
        for app in (PQ, RSA, replace(RSA, validator='cloudflared', endpoint=CERTS)):
            trace = observation(app)
            for aud in (app.audience, ['other', app.audience]):
                trace['verification']['claims']['aud'] = aud
                self.assertEqual(self.evaluate(trace, app=app), 'PASS')
        self.refresh.assert_not_called()

    def test_incompatible_configuration(self):
        for field in [dict(endpoint=CERTS), dict(validator='cloudflared')]:
            self.assertEqual(self.evaluate(observation(), app=replace(PQ, **field)), 'UNSUPPORTED')
        for field in [dict(endpoint='other'), dict(audience=''), dict(algorithm='unknown')]:
            self.assertEqual(self.evaluate(observation(), app=replace(PQ, **field)), 'CONFIG')
        self.refresh.assert_not_called()

    def test_application_pinning_even_with_mixed_keys(self):
        keys = snapshot()
        keys['keys'] += snapshot(RSA, ('legacy',))['keys']
        self.assertEqual(self.evaluate(observation(RSA, 'legacy'), keys), 'ALGORITHM')
        self.assertEqual(self.evaluate(observation(PQ, 'legacy'), keys), 'KEY_BINDING')
        self.assertEqual(self.evaluate(observation(kid=' '), keys), 'KID')
        self.refresh.assert_not_called()

    def test_rotation_and_retirement(self):
        self.assertEqual(self.evaluate(observation(kid='previous')), 'PASS')
        self.assertEqual(self.evaluate(observation(kid='next')), 'PASS')
        self.refresh.assert_called_once_with(KEYS)
        self.refresh.reset_mock()
        self.assertEqual(self.evaluate(observation(kid='previous'), snapshot(ids=('current',))), 'MISSING')
        self.refresh.assert_called_once_with(KEYS)

    def test_expired_cache_requires_fresh_evidence(self):
        old = dict(snapshot(), expires_at=NOW)
        self.assertEqual(self.evaluate(observation(), old), 'PASS')
        self.refresh.return_value = old
        self.assertEqual(self.evaluate(observation(), old), 'STALE')
        self.refresh.side_effect = TimeoutError
        self.assertEqual(self.evaluate(observation(), old), 'REFRESH_FAILED')
        self.assertEqual(self.refresh.call_count, 3)

    def test_key_source_and_ambiguity(self):
        for keys, reason in [(dict(snapshot(), source='other'), 'KEY_SOURCE'),
                             (snapshot(ids=('current', 'current')), 'KEY_BINDING'),
                             (dict(snapshot(), keys=[{}]), 'KEY_SET')]:
            self.assertEqual(self.evaluate(observation(), keys), reason)
        self.refresh.assert_not_called()
        self.refresh.return_value = dict(snapshot(), source='other')
        self.assertEqual(self.evaluate(observation(kid='next')), 'KEY_SOURCE')

    def test_signature_failure_precedes_claims_and_does_not_retry(self):
        for field in [dict(verified=False), dict(verified=1), dict(kid='previous'),
                      dict(algorithm='RS256')]:
            trace = observation()
            trace['verification'].update(field, claims=None)
            self.assertEqual(self.evaluate(trace), 'SIGNATURE')
        self.assertEqual(self.evaluate(dict(observation(), verification=None)), 'SIGNATURE')
        self.refresh.assert_not_called()

    def test_required_claims(self):
        for key, reason, bad in [
            ('iss', 'ISSUER', [ISSUER + '/', 'other']),
            ('aud', 'AUDIENCE', [RSA.audience, [PQ.audience, None], 'article-admin-extra']),
            ('type', 'IDENTITY', ['org']), ('sub', 'IDENTITY', ['', 7]),
            ('exp', 'TIME', [NOW, NOW - 1, str(NOW + 1)]),
            ('nbf', 'TIME', [NOW + 1, False]), ('iat', 'TIME', [NOW + 1, None]),
            ('groups', 'PERMISSION', [[], ['viewer'], 'editors', ['editors', {}]]),
        ]:
            for value in [*bad, ...]:
                with self.subTest(key=key, value=value):
                    trace = observation()
                    claims = trace['verification']['claims']
                    if value is ...:
                        del claims[key]
                    else:
                        claims[key] = value
                    self.assertEqual(self.evaluate(trace), reason)
