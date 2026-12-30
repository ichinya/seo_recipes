"""Local JSONL, no billing or inference client."""
from hashlib import sha256
import json
import math
import sqlite3
import tempfile
from pathlib import Path
from test_reports import reconcile


def manifest(rows):
    by_id = {}
    for line in rows.splitlines():
        item = json.loads(line)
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
    if not ids or not receipt or state == 'lost-ack':
        return 'hold'
    status, _ = reconcile(ids, replies, state)
    if status != 'ready':
        return status
    if not attempts or any(type(cost) is not int or cost < 0 for cost in attempts):
        return 'billing-unknown'
    by_id = {row['id']: row.get('label') for row in replies}
    if any(label not in ('product', 'article') for label in by_id.values()):
        return 'review'
    packed = json.dumps(by_id, sort_keys=True)
    with db:
        db.execute('create table if not exists published (digest text primary key, '
                   'receipt text unique, results text, cost_microusd integer)')
        prior = db.execute('select * from published where digest=? or receipt=?',
                           (digest, receipt)).fetchall()
        entry = (digest, receipt, packed, sum(attempts))
        if prior:
            return 'replay' if prior == [entry] else 'review'
        db.execute('insert into published values (?,?,?,?)', entry)
    return 'published'


def dry_run(source, replies, path):
    digest = sha256(source.encode()).hexdigest()
    for mode in ('initial', 'restart'):
        db = sqlite3.connect(path)
        try:
            def commit(rows, state='complete', receipt='synthetic-1', costs=(2, 5)):
                return settle(db, source, receipt, state, rows, costs)

            assert commit(replies, receipt=None) == 'hold'
            assert commit(replies, 'cancelled') == 'cancelled'
            assert commit(replies, 'expired') == 'expired'
            assert commit(replies, costs=(2, None)) == 'billing-unknown'
            assert commit(replies[:-1]) == 'partial'
            assert commit(replies + replies) == ('published' if mode == 'initial' else 'replay')
            assert commit(replies, receipt='synthetic-2') == 'review'
            assert commit([dict(replies[0], label='article'), *replies[1:]]) == 'review'
            assert db.execute('select count(*),sum(cost_microusd) from published').fetchone() == (1, 7)
        finally:
            db.close()
    return dict(digest=digest, upload_key=digest+'-file', create_key=digest+'-batch',
                publications=1, synthetic_attempts_microusd=[2, 5])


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
