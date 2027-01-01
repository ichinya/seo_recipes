"""Offline tests. Every action reopens the same temporary journal."""
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from batch import acknowledge, journal, reserve, settle


SOURCE = '\n'.join(json.dumps(dict(id=key, model='fixture-v1')) for key in ('a', 'b'))
ROWS = [dict(id='b', status='ok', label='article'), dict(id='a', status='ok', label='product')]
POLICY = dict(zdr=False, retention='approved', cost_bound=1)


class BatchRecovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'ledger.sqlite'

    def start(self):
        self.assertEqual(reserve(self.path, 'job', SOURCE, **POLICY), 'reserved')
        self.assertEqual(acknowledge(self.path, 'job', SOURCE, 'receipt'), 'pending')

    def deliver(self, rows, costs=None, state='complete'):
        return settle(self.path, SOURCE, 'receipt', state, rows, costs)

    def published(self):
        with journal(self.path) as db:
            return db.execute('select results, cost_microusd, attempts from published').fetchall()

    def test_denial_creates_no_reservation(self):
        for change in (dict(zdr=True), dict(zdr=None), dict(retention='unknown'),
                       dict(cost_bound=None), dict(cost_bound=float('inf'))):
            self.assertEqual(reserve(self.path, 'job', SOURCE, **(POLICY | change)), 'denied')
        for invalid in (SOURCE + '\n' + SOURCE, '{"id":"a","id":"b"}', '{"id":"  "}'):
            with self.assertRaises(ValueError):
                reserve(self.path, 'job', invalid, **POLICY)
        self.assertFalse(self.path.exists())

    def test_lost_ack_and_competing_submitters(self):
        def claim(_):
            return reserve(self.path, 'job', SOURCE, **POLICY)

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(claim, range(2)), ['reserved', 'hold'])
        self.assertEqual(claim(None), 'hold')
        self.assertEqual(reserve(self.path, 'job', SOURCE + '\n', **POLICY), 'review')
        self.assertEqual(reserve(self.path, 'other', SOURCE, **POLICY), 'review')
        self.assertEqual(acknowledge(self.path, 'job', SOURCE, '   '), 'hold')
        self.assertEqual(self.deliver(ROWS, [2, 5]), 'hold')
        self.assertEqual(acknowledge(self.path, 'job', SOURCE, 'receipt'), 'pending')
        self.assertEqual(claim(None), 'pending')
        self.assertEqual(self.deliver([], [2, 5]), 'partial')
        self.assertFalse(self.published())

    def test_receipt_must_match_one_job(self):
        self.start()
        other = SOURCE.replace('fixture-v1', 'fixture-v2')
        self.assertEqual(reserve(self.path, 'other', other, **POLICY), 'reserved')
        self.assertEqual(acknowledge(self.path, 'job', other, 'wrong'), 'review')
        self.assertEqual(acknowledge(self.path, 'other', other, 'receipt'), 'review')
        self.assertEqual(acknowledge(self.path, 'job', SOURCE, 'changed'), 'review')
        for receipt, status in [(None, 'hold'), ('  ', 'hold'), ('changed', 'review')]:
            self.assertEqual(settle(self.path, SOURCE, receipt, 'complete', ROWS, [7]), status)
        self.assertFalse(self.published())

    def test_resume_only_missing_row_then_complete_billing(self):
        self.start()
        self.assertEqual(self.deliver(ROWS[:1] * 2, [2, None]), 'partial')
        self.assertEqual(self.deliver(ROWS[1:]), 'billing-unknown')
        self.assertFalse(self.published())
        self.assertEqual(self.deliver([], [None, 5]), 'published')
        self.assertEqual(self.deliver(ROWS[::-1] + ROWS, [2, 5]), 'replay')
        self.assertEqual(self.deliver([], [1, 6]), 'review')
        self.assertEqual(self.published(), [('{"a": "product", "b": "article"}', 7, '[2, 5]')])

    def test_cannot_drop_unpriced_attempt(self):
        self.start()
        self.assertEqual(self.deliver(ROWS, [2, None]), 'billing-unknown')
        self.assertEqual(self.deliver([], [2]), 'review')
        self.assertEqual(self.deliver([], [2, 5]), 'review')
        self.assertFalse(self.published())

    def test_no_provisional_or_invalid_billing(self):
        self.start()
        self.assertEqual(self.deliver(ROWS, [1], 'pending'), 'partial')
        for costs in (None, [], [True], [-1], [1.5], [2**63 - 1, 1], 'unknown'):
            self.assertEqual(self.deliver([], costs), 'billing-unknown')
        self.assertFalse(self.published())
        self.assertEqual(self.deliver([], [0]), 'published')

    def test_error_row_stays_partial(self):
        self.start()
        self.assertEqual(self.deliver([ROWS[0], dict(id='a', status='error')], [2]), 'partial')
        self.assertEqual(self.deliver([]), 'partial')
        self.assertFalse(self.published())

    def test_concurrent_pages_do_not_overwrite_each_other(self):
        self.start()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = pool.map(lambda row: self.deliver([row], [2, 5]), ROWS)
            self.assertCountEqual(results, ['partial', 'published'])
        self.assertEqual(self.deliver(ROWS), 'replay')
        self.assertEqual(len(self.published()), 1)
        self.assertEqual(self.deliver([dict(ROWS[0], label='product')]), 'review')
        self.assertEqual(json.loads(self.published()[0][0]), {'a': 'product', 'b': 'article'})

    def test_bad_page_is_quarantined_as_a_whole(self):
        for i, bad in enumerate([dict(ROWS[0], label='product'), dict(ROWS[0], id='extra'),
                                 dict(ROWS[0], label='other'), {}, dict(id=[], status='error')]):
            with self.subTest(row=bad):
                self.path = self.path.with_name(f'conflict-{i}.sqlite')
                self.start()
                self.assertEqual(self.deliver(ROWS[:1]), 'partial')
                self.assertEqual(self.deliver([ROWS[1], bad], [2, 5]), 'review')
                self.assertEqual(self.deliver(ROWS, [2, 5]), 'review')
                with journal(self.path) as db:
                    saved = db.execute('select items from jobs').fetchone()[0]
                    self.assertEqual(json.loads(saved), {'b': ROWS[0]})
                self.assertFalse(self.published())

    def test_stopped_batch_retains_results_and_costs_without_publication(self):
        for state in ('cancelled', 'expired', 'failed'):
            with self.subTest(state=state):
                self.path = self.path.with_name(f'{state}.sqlite')
                self.start()
                self.assertEqual(self.deliver(ROWS[:1], None, state), state)
                self.assertEqual(self.deliver([], None, 'pending'), state)
                self.assertEqual(self.deliver(ROWS[1:], [2, 5], state), state)
                with journal(self.path) as db:
                    items, costs = db.execute('select items, attempts from jobs').fetchone()
                    self.assertEqual(json.loads(items), {r['id']: r for r in ROWS})
                    self.assertEqual(json.loads(costs), [2, 5])
                self.assertEqual(self.deliver(ROWS, [2, 5]), 'review')
                self.assertFalse(self.published())

    def test_rollback_last_page_with_failed_publication(self):
        self.start()
        self.assertEqual(self.deliver(ROWS[:1]), 'partial')
        with journal(self.path) as db:
            db.execute("create trigger fail before insert on published "
                       "begin select raise(abort, 'fixture failure'); end")
        with self.assertRaisesRegex(sqlite3.IntegrityError, 'fixture failure'):
            self.deliver(ROWS[1:], [2, 5])
        self.assertFalse(self.published())
        with journal(self.path) as db:
            db.execute('drop trigger fail')
        self.assertEqual(self.deliver([]), 'partial')
        self.assertEqual(self.deliver(ROWS[1:]), 'billing-unknown')
        self.assertEqual(self.deliver([], [2, 5]), 'published')
