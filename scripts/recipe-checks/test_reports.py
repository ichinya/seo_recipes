"""Aggregate independent sources; omit raw request fields from every public row."""
from collections import Counter
import json
import unittest


def traffic(rows):
    seen, groups = {}, Counter()
    for r in rows:
        key = (r['site'], r['source'], r['id'])
        if key in seen:
            if seen[key] != r:
                raise ValueError('conflicting event')
            continue
        seen[key] = r
        if r['site'] != 'demo' or r['route'] not in ('product', 'blog'):
            continue
        kind = ('verified' if r['proof'] == 'fresh' else 'claimed' if r['claimed'] else 'unknown')
        groups[kind, r['route'],r['status'],r['format'],r['cache']] += 1
    return [dict(identity=i, route=r, status=s, representation=f, cache=c, count=n)
            for (i,r,s,f,c),n in sorted(groups.items())]


def search_console_pair(gsc, ga4, *, linked=True, published=True, in_scope=True, end='2026-12-07'):
    """Both inputs are Search Console totals for the same dimensions and calendar."""
    if not linked or not published or not in_scope or end < '2026-05-18':
        return 'unavailable', None
    if gsc is None or ga4 is None or any(value is None for value in (*gsc, *ga4)):
        return 'unknown', None
    if gsc != ga4:
        return 'review', None
    clicks, impressions = gsc
    return 'matched', (clicks / impressions if impressions else None)


def delivery(rows):
    """Normalized complete sample, no extrapolation to a bill or to other delivery modes."""
    seen, groups = {}, Counter()
    for row in rows:
        if row['source'] != 'hosted':
            continue
        key = row.get('request')
        if not isinstance(key, str) or not key.strip():
            raise ValueError('stable request ID required')
        status, size = row.get('status'), row.get('bytes')
        value = row['variant'], status, size
        if key in seen:
            if seen[key] != value:
                raise ValueError('conflicting delivery')
            continue
        seen[key] = value
        groups['requests'] += 1
        if type(status) is not int or not 100 <= status <= 599:
            groups['unknown'] += 1
        elif status == 200:
            if type(size) is not int or size < 0:
                groups['unknown'] += 1
            elif size > 1024:
                groups['eligible'] += 1
        elif status >= 400:
            groups[f'{status//100}xx'] += 1
            groups['error_' + row['variant']] += 1
    return dict(groups)


def compare_usage(report, units, *, same_scope):
    """Same account, UTC interval and delivery metric. Never infer a price."""
    if same_scope is not True or type(units) is not int or units < 0:
        return 'unknown'
    low = report.get('eligible', 0)
    high = low + report.get('unknown', 0)
    if not low <= units <= high:
        return 'review'
    return 'matched' if low == high else 'unknown'


def image_corpus():
    cases = [('blue','blue', 'match'),('blue','red','conflict'),('default','red','placeholder'),
             (None,'blue','unknown'),('broken','red','unknown'),('decorative','','unknown'),
             ('lazy','red','unknown'),('blue','синий','unknown'),('blue','blue','conflict'),
             ('blue','blue','match')]
    for group in range(12):
        for i,(image,alt,gold) in enumerate(cases):
            dom = 'red' if i == 8 else alt
            yield dict(page=f'p{group}-{i}',image_id=f'i{group}-{i}',group=group,
                       viewport=[1280,720],split='control' if group<4 else 'evaluation',
                       image=image,alt=alt,dom=dom,json_ld=alt,gold=gold,
                       provenance='synthetic-by-construction')


def classify(x):
    if x['image']=='default':
        return 'placeholder'
    if x['image'] in (None,'broken','decorative','lazy') or not x['alt'].isascii():
        return 'unknown'
    return 'match' if x['dom']==x['json_ld']==x['image']==x['alt'] else 'conflict'


def review_queue(rows):
    # Exclude calibration pages and gold labels from the list sent to an editor.
    queue = []
    for row in rows:
        if row['split'] != 'evaluation':
            continue
        label = classify(row)
        if label == 'match':
            continue
        queue.append({key: row[key] for key in ('page', 'image_id', 'image', 'alt', 'dom', 'json_ld')}
                     | dict(reason=label, decision='review'))
    return queue


def summary(rows):
    matrix=Counter((x['gold'],classify(x)) for x in rows if x['split']=='evaluation')
    output={}
    for label in ('match','conflict','placeholder','unknown'):
        tp=matrix[label,label]
        predicted=sum(n for (a,b),n in matrix.items() if b==label)
        total=sum(n for (a,b),n in matrix.items() if a==label)
        output[label]=dict(count=total,fp=predicted-tp,precision=tp/predicted if predicted else None,
                           recall=tp/total if total else None,abstentions=matrix[label,'unknown'])
    return output


def reconcile(manifest, received, state):
    found,conflicts={},set()
    for row in received:
        key=row['id']
        if key not in manifest or (key in found and found[key]!=row):
            conflicts.add(key)
        else:
            found[key]=row
    missing=sorted(set(manifest)-found.keys())
    if conflicts:
        return 'review',missing
    if state in ('lost-ack','cancelled','expired'):
        return state,missing
    if state!='complete' or missing or any(row['status']!='ok' for row in found.values()):
        return 'partial',missing
    return 'ready',missing


class Reports(unittest.TestCase):
    def test_delivery(self):
        rows = [dict(request=str(i), source='hosted', status=status, bytes=size,
                     variant='small' if i < 4 else 'wide')
                for i, (status, size) in enumerate([(200, 1024), (200, 1025), (304, 5000),
                                                    (404, 2000), (503, None), (200, None), (200, 5000)])]
        rows += [dict(rows[0], source='binding', bytes=5000), dict(rows[0], source='wordpress')]
        self.assertEqual(delivery(rows + rows), dict(requests=7, eligible=2, unknown=1,
                                                    error_small=1, error_wide=1, **{'4xx':1, '5xx':1}))
        with self.assertRaises(ValueError):
            delivery(rows + [dict(rows[0], bytes=5000)])
        self.assertEqual(delivery([dict(rows[0], status='200')]), dict(requests=1, unknown=1))

    def test_delivery_usage_window(self):
        sample = dict(request='1', source='hosted', status=200, bytes=1025, variant='small')
        for bad in (None, '', '  ', 1):
            with self.assertRaises(ValueError):
                delivery([dict(sample, request=bad)])
        exact = delivery([sample, sample])
        bounded = delivery([sample, dict(sample, request='2', bytes=None)])
        self.assertEqual(compare_usage(exact, 1, same_scope=True), 'matched')
        for value in (None, True, 1.0, -1):
            self.assertEqual(compare_usage(exact, value, same_scope=True), 'unknown')
        self.assertEqual(compare_usage(exact, 1, same_scope=False), 'unknown')
        for count, result in enumerate(['review', 'unknown', 'unknown', 'review']):
            self.assertEqual(compare_usage(bounded, count, same_scope=True), result)

    def test_search_console(self):
        totals = (12, 300)
        for option in [dict(linked=False), dict(published=False), dict(in_scope=False),
                       dict(end='2026-05-17')]:
            self.assertEqual(search_console_pair(totals, totals, **option), ('unavailable', None))
        self.assertEqual(search_console_pair(totals, None), ('unknown', None))
        self.assertEqual(search_console_pair((None, 0), (None, 0)), ('unknown', None))
        self.assertEqual(search_console_pair(totals, (11, 280)), ('review', None))
        self.assertEqual(search_console_pair(totals, totals), ('matched', .04))
        self.assertEqual(search_console_pair((0, 0), (0, 0)), ('matched', None))

    def test_import(self):
        base=dict(site='demo',source='edge',proof='fresh',claimed=True,route='product',
                  status=200,format='html',cache='hit',uri='/private?token=sentinel',ip='192.0.2.1')
        rows=[base | {'id':str(i)} | delta for i,delta in enumerate([
            {},{},dict(proof='none',status=404),dict(proof='stale',format='markdown'),
            dict(proof='none',claimed=False,status=503),dict(site='other'),dict(route='admin')])]
        report=traffic(rows+rows)
        self.assertEqual(report,traffic(rows))
        self.assertEqual(sum(r['count'] for r in report),5)
        self.assertEqual(max(r['count'] for r in report),2)
        self.assertEqual({r['identity'] for r in report},{'verified','claimed','unknown'})
        self.assertNotRegex(json.dumps(report),'private|sentinel|192.0.2.1|admin|other')
        with self.assertRaises(ValueError):
            traffic([rows[0],rows[0]|{'status':403}])

    def test_labels(self):
        rows=list(image_corpus())
        self.assertEqual(len(rows),120)
        counts=summary(rows)
        self.assertEqual(sum(x['count'] for x in counts.values()),80)
        self.assertEqual(counts['unknown']['count'],40)
        queue = review_queue(rows)
        self.assertEqual(Counter(item['reason'] for item in queue),
                         dict(unknown=40, conflict=16, placeholder=8))
        self.assertEqual(len({item['page'] for item in queue}), len(queue))
        self.assertTrue(all('gold' not in item and item['decision'] == 'review' for item in queue))
        self.assertFalse({row['page'] for row in rows if row['split'] == 'control'}
                         & {item['page'] for item in queue})
        self.assertEqual(counts['conflict']['recall'],1)
        self.assertEqual(classify(rows[0]|{'image':None}),'unknown')

    def test_batch(self):
        ids=[f'demo-{i}' for i in range(20)]
        replies=[dict(id=k,status='ok',label='test') for k in ids[::-1]]
        self.assertEqual(reconcile(ids,replies+replies,'complete'),('ready',[]))
        self.assertEqual(reconcile(ids,replies[:-1],'complete'),('partial',['demo-0']))
        self.assertEqual(reconcile(ids,replies+[dict(replies[0],label='other')],'complete')[0],'review')
        self.assertEqual(reconcile(ids,replies+[dict(replies[0],id='outside')],'complete')[0],'review')
        for state in ('expired','lost-ack','cancelled'):
            self.assertEqual(reconcile(ids,[],state)[0],state)
            self.assertEqual(reconcile(ids,replies,state)[0],state)
        self.assertEqual(reconcile(ids,[dict(r,status='error') for r in replies],'complete')[0],'partial')


if __name__=='__main__':
    rows=list(image_corpus())
    print(json.dumps(dict(metrics=summary(rows), corpus=rows, review=review_queue(rows),
                          models='NOTRUN', usage={name: dict(status='NOTRUN', tokens=None, cost_usd=None)
                                  for name in ('clef', 'clef-2')}),ensure_ascii=False))
