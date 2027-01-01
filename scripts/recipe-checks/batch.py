"""Local JSONL, no billing or inference client."""
from hashlib import sha256
import json
import math
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from test_reports import reconcile


def manifest(rows):
    def unique_fields(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError('duplicate JSON field')
        return fields

    by_id = {}
    for line in rows.splitlines():
        item = json.loads(line, object_pairs_hook=unique_fields)
        if not isinstance(item, dict) or not isinstance(item.get('id'), str) or not item['id'].strip():
            raise ValueError('missing item ID')
        if item['id'] in by_id:
            raise ValueError('duplicate input')
        by_id[item['id']] = sha256(line.encode()).hexdigest()
    return by_id


def qualify(zdr, retention, cost_bound):
    return (zdr is False and retention == 'approved' and type(cost_bound) in (int, float)
            and cost_bound > 0 and math.isfinite(cost_bound))


@contextmanager
def journal(path):
    """Each delivery opens a fresh connection. Commit the page and publication together."""
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('begin immediate')
        db.execute('create table if not exists jobs (job text primary key, digest text unique, '
                   'receipt text unique, state text, items text, attempts text)')
        db.execute('create table if not exists published (digest text primary key, '
                   'receipt text unique, results text, cost_microusd integer, attempts text)')
        yield db


def reserve(path, job, source, *, zdr, retention, cost_bound):
    """Only the first reservation may submit. A crash before receipt needs reconciliation."""
    if not qualify(zdr, retention, cost_bound) or not isinstance(job, str) or not job.strip():
        return 'denied'
    if not manifest(source):
        return 'denied'
    digest = sha256(source.encode()).hexdigest()
    with journal(path) as db:
        prior = db.execute('select job, digest, state from jobs where job=? or digest=?',
                           (job, digest)).fetchall()
        if not prior:
            if db.execute('select 1 from published where digest=?', (digest,)).fetchone():
                return 'review'
            db.execute("insert into jobs values (?,?,null,'hold','{}',null)", (job, digest))
            return 'reserved'
        if len(prior) != 1 or prior[0][:2] != (job, digest):
            return 'review'
        return prior[0][2]


def acknowledge(path, job, source, receipt):
    """Bind a receipt only after the caller has verified the job with the provider."""
    if not isinstance(receipt, str) or not receipt.strip():
        return 'hold'
    digest = sha256(source.encode()).hexdigest()
    with journal(path) as db:
        prior = db.execute('select job, digest, receipt, state from jobs where job=? or receipt=?',
                           (job, receipt)).fetchall()
        if len(prior) != 1 or prior[0][:2] != (job, digest):
            return 'review'
        if prior[0][2] is not None:
            return prior[0][3] if prior[0][2] == receipt else 'review'
        if db.execute('select 1 from published where receipt=?', (receipt,)).fetchone():
            return 'review'
        db.execute("update jobs set receipt=?, state='pending' where job=?", (receipt, job))
        return 'pending'


def valid_reply(row):
    if not isinstance(row, dict) or not isinstance(row.get('id'), str):
        return False
    if row.get('status') == 'error':
        return row.keys() == {'id', 'status'}
    return (row.keys() == {'id', 'status', 'label'} and row['status'] == 'ok'
            and row['label'] in ('product', 'article'))


def merge_costs(saved, attempts):
    """Positions identify attempts. A missing amount may be filled but never renumbered."""
    if attempts is None:
        return saved
    if (not isinstance(attempts, (list, tuple)) or not attempts
            or any(v is not None and (type(v) is not int or v < 0) for v in attempts)):
        if saved is not None:
            raise ValueError('invalid revision')
        return None
    merged = list(attempts)
    if saved is not None:
        for i, (old, new) in enumerate(zip(saved, attempts, strict=True)):
            if old is not None:
                if new is not None and new != old:
                    raise ValueError('changed cost')
                merged[i] = old
    if sum(v for v in merged if v is not None) > 2**63 - 1:
        if saved is not None:
            raise ValueError('cost overflow')
        return None
    return merged


def settle(path, source, receipt, state, replies, attempts=None):
    """Merge a normalized page. Only terminal, verified costs cover all attempts."""
    digest = sha256(source.encode()).hexdigest()
    ids = manifest(source)
    with journal(path) as db:
        job = db.execute('select receipt, state, items, attempts from jobs where digest=?',
                         (digest,)).fetchone()
        if not job:
            return 'hold'
        bound_receipt, previous, saved_items, saved_costs = job
        if not bound_receipt or not isinstance(receipt, str) or not receipt.strip():
            return 'hold'
        if receipt != bound_receipt or previous == 'review':
            return 'review'

        def conflict():
            # Quarantine the job without saving any part of a contradictory page.
            db.execute("update jobs set state='review' where digest=?", (digest,))
            return 'review'

        if state not in ('pending', 'complete', 'cancelled', 'expired', 'failed'):
            return conflict()
        if previous != 'pending' and state != previous:
            return previous if state == 'pending' else conflict()
        if not isinstance(replies, (list, tuple)) or not all(map(valid_reply, replies)):
            return conflict()
        items = json.loads(saved_items)
        rows = [*items.values(), *replies]
        status, _ = reconcile(ids, rows, state)
        if status == 'review':
            return conflict()
        items.update((row['id'], row) for row in replies)
        costs = json.loads(saved_costs) if saved_costs else None
        if state != 'pending':
            try:
                costs = merge_costs(costs, attempts)
            except ValueError:
                return conflict()
        packed_costs = json.dumps(costs) if costs else None
        db.execute('update jobs set state=?, items=?, attempts=? where digest=?',
                   (state, json.dumps(items, sort_keys=True), packed_costs, digest))
        if state in ('cancelled', 'expired', 'failed'):
            return state
        if status != 'ready':
            return status
        if costs is None or None in costs:
            return 'billing-unknown'
        labels = {key: row['label'] for key, row in items.items()}
        entry = (digest, receipt, json.dumps(labels, sort_keys=True), sum(costs), packed_costs)
        prior = db.execute('select * from published where digest=? or receipt=?',
                           (digest, receipt)).fetchall()
        if prior:
            return 'replay' if prior == [entry] else conflict()
        db.execute('insert into published values (?,?,?,?,?)', entry)
        return 'published'


def dry_run(source, replies, path):
    digest = sha256(source.encode()).hexdigest()
    policy = dict(zdr=False, retention='approved', cost_bound=1)
    assert reserve(path, 'demo', source, **policy) == 'reserved'
    lost_ack = reserve(path, 'demo', source, **policy)
    assert lost_ack == 'hold'
    receipt = 'synthetic-1'
    assert acknowledge(path, 'demo', source, receipt) == 'pending'
    assert settle(path, source, receipt, 'complete', replies[:-1]) == 'partial'
    with journal(path) as db:
        saved = json.loads(db.execute('select items from jobs').fetchone()[0])
        missing = sorted(manifest(source).keys() - saved.keys())
        assert missing == [replies[-1]['id']]
    billing = settle(path, source, receipt, 'complete', replies[-1:], (2, None))
    assert billing == 'billing-unknown'
    with journal(path) as db:
        assert db.execute('select count(*) from published').fetchone() == (0,)

    def deliver(rows):
        return settle(path, source, receipt, 'complete', rows, (2, 5))

    # Two independent delivery paths race to publish the same complete result.
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted(pool.map(deliver, [replies, replies[::-1] + replies]))
    assert outcomes == ['published', 'replay']
    with journal(path) as db:
        assert db.execute('select count(*),sum(cost_microusd) from published').fetchone() == (1, 7)
    return dict(digest=digest, upload_key=digest+'-file', create_key=digest+'-batch',
                lost_ack=lost_ack, missing_after_restart=missing, before_costs=billing,
                concurrent=outcomes, publications=1, synthetic_attempts_microusd=[2, 5])


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without -O to enable the offline checks')
    source = '\n'.join(json.dumps(dict(id=f'demo-{i}', model='fixture-v1',
                          title=f'Product {i}'), sort_keys=True) for i in range(20))
    ids = manifest(source)
    assert len(ids) == 20
    assert not qualify(True, 'approved', 1)
    assert not qualify(False, 'unknown', 1)
    assert not qualify(False, 'approved', None)
    assert not qualify(None, 'approved', 1)
    for bad in (True, 0, -1, float('inf'), float('nan'), 'unknown'):
        assert not qualify(False, 'approved', bad)
    assert qualify(False, 'approved', 1)
    replies = [dict(id=key,status='ok',label='product') for key in reversed(ids)]
    with tempfile.TemporaryDirectory() as tmp:
        ledger = dry_run(source, replies, Path(tmp) / 'ledger.sqlite')
        print(json.dumps(dict(jsonl=source, manifest=ids, unique=len(ids), ledger=ledger,
                              billed=None, live='NOTRUN')))
