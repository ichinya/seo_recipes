"""Disposable local model of two owners and an atomic destination reservation."""

import hashlib
import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory


def manifest(files):
    return {path: hashlib.sha256(data).hexdigest() for path, data in sorted(files.items())}


def snapshot(db, slot):
    with closing(sqlite3.connect(db)) as conn:
        owner = conn.execute("SELECT owner FROM slots WHERE name = ?", (slot,)).fetchone()
        files = dict(conn.execute("SELECT path, data FROM files WHERE slot = ?", (slot,)))
        return (owner[0] if owner else None, manifest(files))


def transfer(db, slot, owner, files, *, stop=False):
    # Each attempt uses a new connection. Check and write in the same transaction.
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute("SELECT owner FROM slots WHERE name = ?", (slot,)).fetchone()
        if existing:
            if existing[0] != owner:
                return "owner-conflict"
            saved = dict(conn.execute("SELECT path, data FROM files WHERE slot = ?", (slot,)))
            return "unchanged" if manifest(saved) == manifest(files) else "occupied"
        conn.execute("INSERT INTO slots VALUES (?, ?)", (slot, owner))
        for path, data in files.items():
            conn.execute("INSERT INTO files VALUES (?, ?, ?)", (slot, path, data))
            if stop:
                raise InterruptedError("fixture interrupted before commit")
        return "copied"


def experiment():
    a = {"public/index.html": b"A", "backup/site": b"snapshot-A"}
    b = {"public/index.html": b"B", "backup/site": b"snapshot-B"}
    other = {"public/index.html": b"A2", "backup/other": b"snapshot-A2"}
    with TemporaryDirectory() as tmp:
        db = Path(tmp) / "owners.sqlite"
        with closing(sqlite3.connect(db)) as conn:
            conn.executescript("""
                CREATE TABLE slots(name TEXT PRIMARY KEY, owner TEXT NOT NULL);
                CREATE TABLE files(slot TEXT, path TEXT, data BLOB, PRIMARY KEY(slot, path));
            """)
        transfer(db, "taken", "B", b)
        original_b = snapshot(db, "taken")
        conflict = transfer(db, "taken", "A", a)
        b_after_conflict = snapshot(db, "taken")
        normal = transfer(db, "normal", "A", a)
        try:
            transfer(db, "restart", "A", a, stop=True)
        except InterruptedError:
            pass
        rolled_back = snapshot(db, "restart") == (None, {})
        retry = transfer(db, "restart", "A", a)
        replay = transfer(db, "restart", "A", a)

        barrier = threading.Barrier(2, timeout=10)

        def compete(files):
            barrier.wait()
            return transfer(db, "shared", "A", files)

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(compete, (a, other)))
        winner = (a, other)[outcomes.index("copied")] if "copied" in outcomes else None
        return {
            "owner_conflict": conflict == "owner-conflict",
            "b_intact": original_b == ("B", manifest(b)) == b_after_conflict == snapshot(db, "taken"),
            "normal": normal == "copied" and snapshot(db, "normal") == ("A", manifest(a)),
            "rollback": rolled_back,
            "retry": (retry, replay) == ("copied", "unchanged") and snapshot(db, "restart") == ("A", manifest(a)),
            "concurrent": sorted(outcomes) == ["copied", "occupied"]
            and snapshot(db, "shared") == ("A", manifest(winner)),
        }


if __name__ == "__main__":
    print(json.dumps(experiment(), indent=2))
