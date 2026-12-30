"""Small application-side oracles. No account, webhook delivery or model calls."""
from collections import defaultdict
import unittest


def decision(policies, identity, model, spend, *, cached=False, revision='v2'):
    """Only for a configured policy set. Input identity was resolved by the backend."""
    if not policies or revision != 'v2':
        return 'hold'
    buckets = defaultdict(dict)
    for field, actor, resource, action, period, cap in policies:
        if resource not in ('*', model):
            continue
        if identity.get(field) is None:
            if action == 'block':
                return 403
            continue
        if identity[field] != actor:
            continue
        if action == 'block':
            return 403
        limits = buckets[field, actor, resource]
        if action == 'allow':
            limits['unlimited'] = True
        elif action == 'cap' and period in ('day', 'month') and type(cap) is int and cap > 0:
            limits[period] = max(cap, limits.get(period, 0))
        else:
            return 'hold'
    if not buckets:
        return 403
    if cached is True:
        return 'cached'
    if cached is not False:
        return 'hold'
    missing = False
    for bucket, limits in buckets.items():
        if limits.get('unlimited'):
            continue
        for period, limit in limits.items():
            value = spend.get((*bucket, period))
            if type(value) is not int or value < 0:
                missing = True
            elif value >= limit:
                return 429
    return 'hold' if missing else 'allow'


def preview_allowed(approved, candidate, snapshots):
    # Evaluate only the projected canaries from build and runtime, never the full env.
    expected = {(service, phase): {'PUBLIC_CANARY': 'preview-' + service}
                for service in ('web', 'api') for phase in ('build', 'runtime')}
    return bool(approved) and approved == candidate and snapshots == expected


class GatewayControls(unittest.TestCase):
    def test_scoped_preview(self):
        rows = {(s, p): {'PUBLIC_CANARY': 'preview-' + s}
                for s in ('web', 'api') for p in ('build', 'runtime')}
        self.assertTrue(preview_allowed('commit-a', 'commit-a', rows))
        self.assertFalse(preview_allowed('commit-a', 'commit-b', rows))
        for scope in rows:
            for value in ('production-before', 'production-after', 'preview-other', None):
                candidate = rows | {scope: {'PUBLIC_CANARY': value}}
                self.assertFalse(preview_allowed('commit-a', 'commit-a', candidate))
            for bad in (rows | {scope: rows[scope] | {'PRIVATE_CANARY': 'denied'}},
                        {key: val for key, val in rows.items() if key != scope}):
                self.assertFalse(preview_allowed('commit-a', 'commit-a', bad))

    def test_policy_match_and_failure(self):
        actor = dict(user='alice', team='blue')
        team = ('team', 'blue', '*', 'cap', 'day', 500)
        deny = ('user', 'alice', 'vendor/model', 'block', None, None)
        for rules in ([team, deny], [deny, team]):
            for cached in (False, True):
                for person in (actor, {'team': 'blue'}):
                    self.assertEqual(decision(rules, person, 'vendor/model', {}, cached=cached), 403)
        self.assertEqual(decision([team], {'metadata': actor}, 'vendor/model', {}), 403)
        self.assertEqual(decision([deny], actor, 'other/model', {}, cached=True), 403)
        self.assertEqual(decision(None, actor, 'vendor/model', {}), 'hold')
        self.assertEqual(decision([team], actor, 'vendor/model', {}, revision='v1'), 'hold')
        self.assertEqual(decision([team], actor, 'vendor/model', {}), 'hold')

    def test_buckets_and_late_usage(self):
        actor = dict(user='alice', team='blue')
        team = ('team', 'blue', '*')
        person = ('user', 'alice', 'vendor/model')
        rules = [(*team, 'cap', 'day', 500), (*team, 'cap', 'day', 1000),
                 (*person, 'cap', 'month', 5000), (*person, 'cap', 'day', 600)]
        spend = {(*team, 'day'): 990, (*person, 'month'): 4900, (*person, 'day'): 510}

        def check(data, extra=(), cached=False):
            return decision([*rules, *extra], actor, 'vendor/model', data, cached=cached)

        for scope in spend:
            self.assertEqual(check(spend | {scope: 5000}), 429)
        self.assertEqual(check(spend, cached=True), 'cached')
        self.assertEqual(check(spend, cached='unknown'), 'hold')
        # Both requests saw 990 cents. A delayed accounting update adds 2 x 8 cents.
        self.assertEqual([check(spend) for _ in range(2)], ['allow', 'allow'])
        late = spend | {(*team, 'day'): 1006}
        self.assertEqual(check(late), 429)
        self.assertEqual(check(late, cached=True), 'cached')
        unlimited = [(*team, 'allow', None, None)]
        self.assertEqual(check(late, unlimited), 'allow')
        self.assertEqual(check(late | {(*person, 'day'): 600}, unlimited), 429)
