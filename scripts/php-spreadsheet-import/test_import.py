import json
import os
import sqlite3
import multiprocessing
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from import_model import LIMITS, MAX_CELL_BYTES, MAX_ROWS, initialize, publish
from inventory import assess

HERE = Path(__file__).parent
DATA = json.loads((HERE / 'fixtures.json').read_text(encoding='utf-8'))
SAMPLE = DATA['sample']


def lock(version):
    return {'packages': [{'name': 'openspout/openspout', 'version': version}]}


class InventoryTests(unittest.TestCase):
    def test_release_matrix(self):
        for version, expected in DATA['versions'].items():
            with self.subTest(version=version):
                self.assertEqual(assess(lock(version), version.removeprefix('v')), expected)

    def test_no_inferred_patch(self):
        package = lock('4.33.1')['packages']
        for manifest in [{}, {'packages': []}, {'packages-dev': package},
                         {'packages': package * 2}, {'packages': [None]},
                         {'packages': [{'name': 'box/spout', 'version': '4.33.1'}]}]:
            self.assertEqual(assess(manifest, '4.33.1'), 'UNKNOWN')
        self.assertEqual(assess(lock('4.33.1'), '4.33.0'), 'MISMATCH')
        self.assertEqual(assess(lock('5.16.1'), None), 'UNKNOWN')


def state(db):
    return (db.execute('SELECT * FROM catalog ORDER BY slug').fetchall(),
            db.execute('SELECT * FROM published ORDER BY job').fetchall())


def crash_before_commit(path):
    publish(sqlite3.connect(path), 'demo', SAMPLE, before_commit=lambda: os._exit(42))


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        initialize(self.db)

    def reject(self, report, error=ValueError):
        before = state(self.db)
        with self.assertRaises(error):
            publish(self.db, 'demo', report)
        self.assertEqual(state(self.db), before)

    def test_missing_and_excess_measurements(self):
        for field, cap in LIMITS.items():
            for value in (None, -1, True, cap + 1):
                with self.subTest(field=field, value=value):
                    self.reject(dict(SAMPLE, **{field: value}))
        self.reject(dict(SAMPLE, expanded_bytes=40 * SAMPLE['input_bytes'] + 1))

    def test_exact_limits(self):
        rows = [[str(i), 'a' * MAX_CELL_BYTES] for i in range(MAX_ROWS)]
        self.assertEqual(publish(self.db, 'demo', dict(SAMPLE, **LIMITS, rows=rows)), 'COMMITTED')
        self.assertEqual(state(self.db)[0], list(map(tuple, rows)))

    def test_partial_or_invalid_batch(self):
        self.reject(dict(SAMPLE, rows=[['a', '1'], ['a', '2']]), sqlite3.IntegrityError)
        for rows in ([], [['one', 'title'], ['two']],
                     [['a', '1'], ['b', '   ']], [['a', '1'], ['b', 'я' * (MAX_CELL_BYTES // 2 + 1)]],
                     [[str(i), 'ok'] for i in range(MAX_ROWS + 1)]):
            self.reject(dict(SAMPLE, rows=rows))

    def test_incomplete_worker(self):
        for outcome in [dict(eof=False), dict(worker_exit=137), dict(worker_exit=None)]:
            self.reject(dict(SAMPLE, **outcome))
            self.assertEqual(self.db.execute('SELECT count(*) FROM stage').fetchone(), (0,))

    def test_idempotent_retry_and_conflict(self):
        self.assertEqual(publish(self.db, 'demo', SAMPLE), 'COMMITTED')
        newer = dict(SAMPLE, rows=[['gamma', 'Three']])
        publish(self.db, 'newer', newer)
        before = state(self.db)
        self.assertEqual(publish(self.db, 'demo', SAMPLE), 'REPLAY')
        self.assertEqual(state(self.db), before)
        self.reject(newer)

    def test_invalid_job_cannot_replace_newer_catalog(self):
        publish(self.db, 'newer', dict(SAMPLE, rows=[['gamma', 'Three']]))
        before = state(self.db)
        for job in (None, '', '  ', 0, False, b'newer'):
            with self.subTest(job=job):
                with self.assertRaisesRegex(ValueError, 'job id'):
                    publish(self.db, job, SAMPLE)
                self.assertEqual(state(self.db), before)

    def test_journal_rejects_null_job(self):
        with self.assertRaises(sqlite3.IntegrityError), self.db:
            self.db.execute("INSERT INTO published VALUES (NULL, 'digest')")

    def test_process_exit_before_commit(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'catalog.sqlite'
            with closing(sqlite3.connect(path)) as db:
                initialize(db)
                before = state(db)
            child = multiprocessing.get_context('spawn').Process(target=crash_before_commit, args=(path,))
            child.start()
            child.join(10)
            if child.is_alive():
                child.terminate()
                child.join()
                self.fail('fixture worker timed out')
            self.assertEqual(child.exitcode, 42)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(state(db), before)
                self.assertEqual(publish(db, 'demo', SAMPLE), 'COMMITTED')
                self.assertEqual(state(db)[0], list(map(tuple, SAMPLE['rows'])))


if __name__ == '__main__':
    unittest.main()
