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
        self.assertEqual(counts['conflict']['recall'],1)
        self.assertEqual(classify(rows[0]|{'image':None}),'unknown')

    def test_batch(self):
        ids=[f'demo-{i}' for i in range(20)]
        replies=[dict(id=k,status='ok',label='test') for k in ids[::-1]]
        self.assertEqual(reconcile(ids,replies+replies,'complete'),('ready',[]))
        self.assertEqual(reconcile(ids,replies[:-1],'complete'),('partial',['demo-0']))
        self.assertEqual(reconcile(ids,replies+[dict(replies[0],label='other')],'complete')[0],'review')
        for state in ('expired','lost-ack','cancelled'):
            self.assertEqual(reconcile(ids,[],state)[0],state)
        self.assertEqual(reconcile(ids,[dict(r,status='error') for r in replies],'complete')[0],'partial')


if __name__=='__main__':
    rows=list(image_corpus())
    print(json.dumps(dict(metrics=summary(rows), corpus=rows, models='NOTRUN'),ensure_ascii=False))
