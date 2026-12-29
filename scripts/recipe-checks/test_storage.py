"""SQLite receipts and snapshot decision tests. No Cloudflare connection."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import sqlite3
import tempfile
import unittest


def inspect(path, identity, watermark, complete, expected_version, status=200):
    if status != 200:
        return 'denied' if status == 403 else 'unknown'
    if identity != 'fixture/lobby':
        return 'wrong-object'
    if not complete:
        return 'incomplete'
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
            if db.execute('pragma quick_check').fetchone() != ('ok',):
                return 'corrupt'
            last = db.execute('select max(seq) from receipts').fetchone()[0]
            version = db.execute('pragma user_version').fetchone()[0]
    except sqlite3.DatabaseError:
        return 'unreadable'
    if watermark is None or last is None:
        return 'unknown'
    if last < watermark:
        return 'stale'
    return 'observed' if version == expected_version else 'schema-review'


def apply_event(db, owner, epoch, key, *, available=True):
    if not available:
        raise ConnectionError('storage unavailable')
    with db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('select node, epoch from lease').fetchone() != (owner, epoch):
            raise PermissionError('ownership unknown')
        db.execute('insert or ignore into receipts(event) values (?)', (key,))
        return db.execute('select seq from receipts where event=?', (key,)).fetchone()[0]


class Storage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'lab.sqlite'
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.db.executescript("""
            pragma user_version=1;
            create table receipts(seq integer primary key, event text unique);
            create table lease(node text, epoch integer);
            insert into lease values('A',1);
        """)
        self.assertEqual(apply_event(self.db,'A',1,'first'),1)

    def test_snapshot(self):
        digest = sha256(self.path.read_bytes()).digest()
        for identity, mark, complete, version, status, expected in [
            ('fixture/lobby',1,True,1,200,'observed'),
            ('fixture/lobby',2,True,2,200,'stale'),
            ('fixture/lobby',1,False,2,200,'incomplete'),
            ('fixture/lobby',None,True,2,200,'unknown'),
            ('fixture/other',1,True,1,200,'wrong-object'),
            ('fixture/lobby',1,True,2,200,'schema-review'),
            ('fixture/lobby',1,True,1,403,'denied')
        ]:
            self.assertEqual(inspect(self.path,identity,mark,complete,version,status),expected)
        self.assertEqual(sha256(self.path.read_bytes()).digest(),digest)
        bad = self.path.with_name('bad.sqlite')
        bad.write_bytes(b'wrong format' * 40)
        self.assertEqual(inspect(bad,'fixture/lobby',1,True,1),'unreadable')

    def test_takeover_and_replay(self):
        # The caller never received the response to 'first'.
        with self.db:
            for node, changed in [('B',1),('C',0)]:
                result = self.db.execute('update lease set node=?,epoch=2 where epoch=1',(node,))
                self.assertEqual(result.rowcount,changed)
        with closing(sqlite3.connect(self.path)) as after:
            with self.assertRaises(PermissionError):
                apply_event(after,'A',1,'stale')
            with self.assertRaises(ConnectionError):
                apply_event(after,'B',2,'offline',available=False)
            self.assertEqual(apply_event(after,'B',2,'first'),1)
            self.assertEqual(apply_event(after,'B',2,'second'),2)
            with closing(sqlite3.connect(':memory:')) as snapshot:
                after.backup(snapshot)
                self.assertEqual(snapshot.execute('select event from receipts order by seq').fetchall(),
                                 [('first',),('second',)])
