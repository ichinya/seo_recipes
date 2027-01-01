"""Synthetic response contracts. No credentials or Supabase client."""
import json
import unittest

PAGE_A = {'id': 1, 'title': 'alpha'}
PAGE_B = {'id': 2, 'title': 'beta'}


def check_surface(actor, record):
    """Compare a projected, synthetic response. Never print the received body."""
    allowed = {'owner-a': [PAGE_A], 'member-a': [PAGE_A], 'stranger-b': [PAGE_B], 'anon': []}
    expected = allowed[actor]
    html = ''.join(f'<h1>{row["title"]}</h1>' for row in expected)
    if set(record) != {'status','key','rows','html','error','log','cache_control','cache_write'}:
        raise ValueError('incomplete or unexpected response fields')
    if record.get('status') != 200 or record.get('key') != 'publishable':
        raise ValueError('client or status')
    if record.get('cache_control') != 'private, no-store' or record.get('cache_write') is not False:
        raise ValueError('cache')
    # Compare JSON types too: in Python True == 1.
    if (json.dumps(record.get('rows'), sort_keys=True) != json.dumps(expected, sort_keys=True)
            or record.get('html') != html or record.get('error') is not None
            or record.get('log') != {'status': 200, 'count': len(expected)}):
        raise ValueError('projection')


def check_write(case, observed):
    """Expected PATCH receipts for the demo API with representation requested."""
    base = [[1, 'a', 'alpha'], [2, 'b', 'beta']]
    expected = {
        'edit-own': (200, None, [1], base, [[1, 'a', 'edited'], [2, 'b', 'beta']]),
        'edit-hidden': (200, None, [], base, base),
        'move-to-b': (403, '42501', None, base, base),
    }[case]
    fields = ('status', 'code', 'ids', 'before', 'after')
    if set(observed) != set(fields) or json.dumps([observed[k] for k in fields]) != json.dumps(expected):
        raise ValueError('write receipt')


ACTIONS = ('broadcast_send', 'broadcast_receive', 'presence_track', 'presence_receive')


def check_channel(trace):
    """Closed synthetic timeline, times in ms relative to revocation, per connection."""
    if trace is None:
        return 'NOTRUN'
    if (trace.get('private') is not True or trace.get('public_enabled') is not False
            or trace.get('topic') != 'room-a'):
        raise ValueError('channel')
    expected = {actor: dict(zip(ACTIONS, permissions)) for actor, permissions in (
        ('member-a', [True] * 4), ('reader-a', [False, True, False, True]),
        ('stranger-b', [False] * 4), ('anon', [False] * 4))}
    if json.dumps(trace.get('rights'), sort_keys=True) != json.dumps(expected, sort_keys=True):
        raise ValueError('channel rights')
    boundary = trace.get('boundary')
    if boundary not in ('new_jwt', 'rejoin', 'expiry'):
        raise ValueError('missing boundary')
    if boundary == 'expiry':
        if trace.get('disconnected') is not True:
            raise ValueError('expired socket')
    elif trace.get('reevaluated') is not True:
        raise ValueError('missing policy check')
    # An unaffected observer must receive every probe, including those after the deadline.
    probes = [['before', -1], ['queued', 20], ['after', 100], ['late', 300]]
    ids = [key for key, _ in probes]
    if trace.get('control') != ids or trace.get('probes') != probes:
        raise ValueError('incomplete observation')
    delivered = trace.get('delivered')
    if not isinstance(delivered, list) or not delivered or delivered != ids[:len(delivered)]:
        raise ValueError('unexpected delivery')
    # A probe can be sent before revocation takes effect but arrive after the cutoff.
    received = trace.get('received_ms')
    if not isinstance(received, dict) or set(received) != set(delivered):
        raise ValueError('missing or unexpected receipt')
    sent = dict(probes)
    last = None
    for key in delivered:
        at = received[key]
        if type(at) is not int or at < sent[key] or (last is not None and at < last):
            raise ValueError('invalid receipt time')
        last = at
    cut = trace.get('boundary_ms')
    deadline = trace.get('deadline_ms')
    if (type(cut) is not int or type(deadline) is not int or not 0 < cut <= 100
            or not 0 < deadline <= 100 or last >= min(cut, deadline)):
        raise ValueError('delivery after cutoff')
    return max(0, last)


class SupabaseContracts(unittest.TestCase):
    def test_isolation(self):
        def sample(rows, html):
            return dict(status=200, key='publishable', rows=rows, html=html, error=None,
                        log={'status': 200, 'count': len(rows)}, cache_control='private, no-store',
                        cache_write=False)

        a = sample([{'id': 1, 'title': 'alpha'}], '<h1>alpha</h1>')
        b = sample([{'id': 2, 'title': 'beta'}], '<h1>beta</h1>')
        for actor, record in [('owner-a', a), ('member-a', a), ('stranger-b', b), ('anon', sample([], ''))]:
            check_surface(actor, record)
        for change in [a, {'key': 'service_role'}, {'cache_write': True}, {'cache_control': 'public'},
                       {'rows': []}, {'rows': [PAGE_B | {'internal_note': 'sentinel'}]},
                       {'rows': [PAGE_A]}, {'rows': [{'id': 2}]}, {'html': a['html']},
                       {'error': 'sentinel'}, {'log': {'authorization': 'sentinel'}}]:
            with self.assertRaises(ValueError):
                check_surface('stranger-b', b | change)

    def test_readback(self):
        base = [[1, 'a', 'alpha'], [2, 'b', 'beta']]
        edited = [[1, 'a', 'edited'], [2, 'b', 'beta']]
        receipts = {
            'edit-own': dict(status=200, code=None, ids=[1], before=base, after=edited),
            'edit-hidden': dict(status=200, code=None, ids=[], before=base, after=base),
            'move-to-b': dict(status=403, code='42501', ids=None, before=base, after=base),
        }
        for case, receipt in receipts.items():
            check_write(case, receipt)
            for other in receipts.keys() - {case}:
                with self.assertRaises(ValueError):
                    check_write(other, receipt)
            for mutation in [dict(status=500), dict(code='23505'), dict(ids=[2]), dict(before=[]),
                             dict(after=[base[0]])]:
                with self.assertRaises(ValueError):
                    check_write(case, receipt | mutation)

    @staticmethod
    def channel_trace():
        rights = {name: dict.fromkeys(ACTIONS, name == 'member-a')
                  for name in ('member-a', 'stranger-b', 'anon')}
        rights['reader-a'] = dict(broadcast_send=False, broadcast_receive=True,
                                  presence_track=False, presence_receive=True)
        return dict(topic='room-a', rights=rights, private=True, public_enabled=False,
                    boundary='new_jwt', boundary_ms=80, reevaluated=True, deadline_ms=100,
                    probes=[['before', -1], ['queued', 20], ['after', 100], ['late', 300]],
                    control=['before', 'queued', 'after', 'late'], delivered=['before', 'queued'],
                    received_ms={'before': -1, 'queued': 45})

    def test_revoke(self):
        self.assertEqual(check_channel(None), 'NOTRUN')
        trace = self.channel_trace()
        rights = trace['rights']
        for boundary in ('new_jwt', 'rejoin', 'expiry'):
            self.assertEqual(check_channel(trace | dict(boundary=boundary, disconnected=True)), 45)
        self.assertEqual(check_channel(trace | dict(delivered=['before'], received_ms={'before': -1})), 0)
        for mutation in [dict(topic='room-b'), dict(private=False), dict(public_enabled=True),
                         dict(boundary='expiry', disconnected=False), dict(reevaluated=False),
                         dict(boundary_ms=20), dict(deadline_ms=15), dict(control=['before']),
                         dict(delivered=[]), dict(delivered=['before', 'queued', 'after'],
                                                  received_ms={'before': -1, 'queued': 45, 'after': 100}),
                         dict(rights=rights | {'stranger-b': rights['member-a']})]:
            with self.assertRaises(ValueError):
                check_channel(trace | mutation)

    def test_receipt_cutoff(self):
        trace = self.channel_trace()
        # Same send at +20 ms, different receive times and independent application deadline.
        for boundary, deadline in [(80, 100), (100, 80)]:
            sample = trace | dict(boundary_ms=boundary, deadline_ms=deadline)
            for timestamp in (20, 45, 79):
                self.assertEqual(check_channel(sample | dict(received_ms={'before': -1, 'queued': timestamp})),
                                 timestamp)
            for timestamp in (80, 81, 120):
                with self.subTest(boundary=boundary, deadline=deadline, received=timestamp):
                    with self.assertRaisesRegex(ValueError, 'delivery after cutoff'):
                        check_channel(sample | dict(received_ms={'before': -1, 'queued': timestamp}))

    def test_receipt_evidence(self):
        trace = self.channel_trace()
        del trace['received_ms']
        with self.assertRaises(ValueError):
            check_channel(trace)
        for receipts in (None, [], {'before': -1}, {'queued': 45},
                         {'before': -1, 'queued': 45, 'unknown': 50},
                         {'before': -1, 'queued': 19}, {'before': 50, 'queued': 45},
                         {'before': True, 'queued': 45}, {'before': -1, 'queued': '45'}):
            with self.subTest(receipts=receipts), self.assertRaises(ValueError):
                check_channel(trace | dict(received_ms=receipts))
