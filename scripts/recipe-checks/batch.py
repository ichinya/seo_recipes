"""Local JSONL, no billing or inference client."""
from hashlib import sha256
import json
import math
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
    ledger = {}
    replies = [dict(id=key,status='ok',label='product') for key in reversed(ids)]
    for page in [replies[:-1], replies, replies + replies]:
        outcome, missing = reconcile(ids, page, 'complete')
        if outcome == 'ready':
            for result in page:
                ledger.setdefault(result['id'],result['label'])
        else:
            assert missing and not ledger
    assert len(ledger) == len(ids)
    print(json.dumps(dict(jsonl=source, manifest=ids, unique=len(ledger), billed=None, live='NOTRUN')))
