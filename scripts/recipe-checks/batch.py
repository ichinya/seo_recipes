"""Local JSONL, no billing or inference client."""
from hashlib import sha256
import json
import math
import sqlite3
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from test_reports import reconcile


def manifest(rows):
    by_id = {}
    for line in rows.splitlines():
        item = json.loads(line)
        if not isinstance(item.get('id'), str) or not item['id'].strip():
            raise ValueError('missing item ID')
        if item['id'] in by_id:
            raise ValueError('duplicate input')
        by_id[item['id']] = sha256(line.encode()).hexdigest()
    return by_id


def qualify(zdr, retention, cost_bound):
    return (zdr is False and retention == 'approved' and type(cost_bound) in (int, float)
            and cost_bound > 0 and math.isfinite(cost_bound))


def settle(db, source, receipt, state, replies, attempts):
    """Atomic local publication. Caller has already verified the provider's receipt."""
    digest = sha256(source.encode()).hexdigest()
    ids = manifest(source)
    if not ids or not isinstance(receipt, str) or not receipt.strip() or state == 'lost-ack':
        return 'hold'
    status, _ = reconcile(ids, replies, state)
    if status != 'ready':
        return status
    if (not isinstance(attempts, (list, tuple)) or not attempts
            or any(type(cost) is not int or cost < 0 for cost in attempts)
            or sum(attempts) > 2**63 - 1):
        return 'billing-unknown'
    by_id = {row['id']: row.get('label') for row in replies}
    if any(label not in ('product', 'article') for label in by_id.values()):
        return 'review'
    packed = json.dumps(by_id, sort_keys=True)
    with db:
        # Serialize poll and webhook writers before the lookup in this dedicated database.
        db.execute('begin immediate')
        db.execute('create table if not exists published (digest text primary key, '
                   'receipt text unique, results text, cost_microusd integer, attempts text)')
        prior = db.execute('select * from published where digest=? or receipt=?',
                           (digest, receipt)).fetchall()
        entry = (digest, receipt, packed, sum(attempts), json.dumps(attempts))
        if prior:
            return 'replay' if prior == [entry] else 'review'
        db.execute('insert into published values (?,?,?,?,?)', entry)
    return 'published'


def dry_run(source, replies, path):
    digest = sha256(source.encode()).hexdigest()
    # Test the non-publishable states before a good receipt exists.
    db = sqlite3.connect(path)
    try:
        for state, result in [('lost-ack', 'hold'), ('expired', 'expired'), ('cancelled', 'cancelled')]:
            assert settle(db, source, 'synthetic-1', state, replies, (2, 5)) == result
        assert settle(db, source, None, 'complete', replies, (2, 5)) == 'hold'
        assert settle(db, source, 'synthetic-1', 'complete', replies, (None,)) == 'billing-unknown'
        assert settle(db, source, 'synthetic-1', 'complete', replies[:-1], (2, 5)) == 'partial'
        assert db.total_changes == 0
    finally:
        db.close()

    def deliver(rows):
        db = sqlite3.connect(path)
        try:
            return settle(db, source, 'synthetic-1', 'complete', rows, (2, 5))
        finally:
            db.close()

    # Two independent delivery paths race to publish the same complete result.
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted(pool.map(deliver, [replies, replies[::-1] + replies]))
    assert outcomes == ['published', 'replay']
    for rows in [replies, replies[::-1]]:
        db = sqlite3.connect(path)
        try:
            def commit(rows, state='complete', receipt='synthetic-1', costs=(2, 5)):
                return settle(db, source, receipt, state, rows, costs)

            assert commit(rows + rows) == 'replay'
            assert commit(rows, costs=(1, 6)) == 'review'
            assert commit(rows, costs=(2**63,)) == 'billing-unknown'
            assert commit(rows, receipt='   ') == 'hold'
            assert commit(replies, receipt='synthetic-2') == 'review'
            assert commit([dict(replies[0], label='article'), *replies[1:]]) == 'review'
            assert db.execute('select count(*),sum(cost_microusd) from published').fetchone() == (1, 7)
        finally:
            db.close()
    return dict(digest=digest, upload_key=digest+'-file', create_key=digest+'-batch',
                concurrent=outcomes, publications=1, synthetic_attempts_microusd=[2, 5])


if __name__ == '__main__':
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
