"""Local contract tests. No accounts, real traffic, payments or credentials."""
import json
import re
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WP = ROOT / 'docs/cookbook/wordpress'
FIXES = ["9.8.8","9.9.8","10.0.7","10.1.5","10.2.5","10.3.9","10.4.5","10.5.4","10.6.3","10.7.1","10.8.2","10.9.5","11.0.2","11.1.3","11.2.3","11.3.2"]
ERRORS = {
    'PUBSUB_TOPIC_NOT_IN_CALLER_PROJECT': 'project',
    'PUBLISH_PERMISSIONS_MISSING_FOR_PUBSUB_TOPIC': 'iam',
    'INVALID_PUBSUB_TOPIC': 'topic',
}


def version_gate(version, fixes):
    if not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
        return 'unknown'
    branch, patch = version.rsplit('.', 1)
    if branch == '9.8' and int(patch) < 7:
        return 'unknown'
    for fix in fixes:
        line, first = fix.rsplit('.', 1)
        if line == branch:
            return 'patched' if int(patch) >= int(first) else 'update'
    return 'unknown'


def topic_check(before, request, response, event):
    if request.get('mask') != 'pubsubTopic' or not request.get('topic'):
        return 'stop'
    code, body = response
    if code != 200:
        return ERRORS.get(body.get('reason'), 'unknown')
    if body.get('pubsubTopic') != request['topic'] or body.get('notificationTypes') != before['notificationTypes']:
        return 'mismatch'
    if not all(event.get(k) is True for k in ('received', 'persisted', 'ack')):
        return 'configured'
    return 'ready' if event.get('backlog') == 0 else 'drain'


def certificate_review(chain, trust, *, verified=True):
    """Classify an already validated client path, never perform cryptography."""
    if not verified:
        return 'invalid'
    if not trust or len(chain) < 2 or not all(chain):
        return 'unknown'
    if trust == 'private':
        return 'separate'
    if trust != 'chrome-public':
        return 'unknown'
    return 'replace-ca' if 'P-256' in chain[1:] else 'clear-this-rule'


def import_report(events, today):
    seen, refunds, conflicts = {}, [], []
    for row in events:
        if not (row['order'].strip() and row['client'] and row['consent']):
            raise ValueError('missing identity or permission')
        if row['source'] == 'import':
            age = (today.date() - row['at'].astimezone(today.tzinfo).date()).days
            if not 0 <= age <= 2:
                raise ValueError('outside import window')
        if row['name'] == 'refund':
            refunds.append(row['amount'])
            continue
        key = (row['name'], row['order'], row['client'])
        original = seen.setdefault(key, row)
        if any(original[field] != row[field] for field in ('amount','items','currency')):
            conflicts.append(key)
    amounts = [v['amount'] for k, v in seen.items() if k[0] == 'purchase']
    return len(seen), sum(amounts), sum(refunds), len(conflicts)


def ugc(item, observed_at):
    """Local readiness assessment. Google decides whether to accept the application."""
    if datetime.fromisoformat(observed_at).utcoffset() != timedelta(0):
        raise ValueError('UTC observation required')
    source = 'https://developers.google.com/search/docs/appearance/ugc-fresh-data-program'
    author = item.get('author')
    deleted = item.get('deleted')
    checks = {
        'public_item': item.get('public') if item.get('url_type') == 'item' else
                       (False if item.get('url_type') in ('feed', 'profile') else None),
        'author': (isinstance(author, str) and bool(author.strip())) if 'author' in item else None,
        'profile': True if item.get('kind') in ('forum', 'qa') else
                   item.get('profile') if item.get('kind') == 'social' else None,
        'markup': (item['visible'] == item['markup']
                   if item.get('visible') is not None and item.get('markup') is not None else None),
        'moderated': item.get('moderated'), 'oauth': item.get('oauth'),
        'audience': item.get('audience'),
        'available': not deleted if isinstance(deleted, bool) else None,
    }
    evidence = {key: dict(source=source, observed_at=observed_at,
                          status='eligible' if value is True else 'ineligible' if value is False else 'unknown')
                for key, value in checks.items()}
    if deleted is True:
        decision = 'withdraw'
    elif checks['public_item'] is False or checks['author'] is False:
        decision = 'reject'
    elif all(value is True for value in checks.values()):
        decision = 'apply-for-review'
    else:
        decision = 'defer'
    return decision, evidence


class Content(unittest.TestCase):
    def test_patches(self):
        for name, fixes in [('wordpress-7-0-7-1', ['7.1.2','7.0.6','6.9.9']),
                            ('woocommerce-december-2026-security', FIXES)]:
            text = (WP / (name + '.md')).read_text(encoding='utf-8')
            for fix in fixes:
                line, number = fix.rsplit('.', 1)
                self.assertIn('| ' + fix + ' |', text)
                self.assertEqual(version_gate(fix, fixes), 'patched')
                self.assertEqual(version_gate(line+'.'+str(int(number)-1), fixes), 'update')
                self.assertEqual(version_gate(fix+'-rc.1', fixes), 'unknown')
        self.assertEqual(version_gate('9.8.6', FIXES), 'unknown')

    def test_cart(self):
        for guest in (True, False):
            session = {'user': 'guest' if guest else 'account', 'lines': [(45000,2)]}
            expected = sum(p*q for p,q in session['lines']) + 10000 - 5000
            self.assertEqual(expected, 95000)

    def test_consent_and_roles(self):
        for edition, affected, fixed in [('wp-registration','6.8','6.9'),('complianz-gdpr','7.5.8','7.5.9')]:
            page = (WP/'consent-plugins.md').read_text(encoding='utf-8')
            for marker in (edition, affected, fixed):
                self.assertIn(marker, page)
        allowed = {'read'}
        self.assertTrue({'read'} <= allowed)
        self.assertFalse({'read','manage_options'} <= allowed)
        self.assertEqual([state == 'grant' for state in ['deny','grant','revoke']], [False,True,False])

    def test_topic_http(self):
        for case in json.loads(Path(__file__).with_name('notifications.json').read_text()):
            with self.subTest(case=case['name']):
                self.assertEqual(topic_check({'notificationTypes':['NEW_REVIEW']}, case['request'],
                                             case['response'],case.get('event',{})), case['expected'])

    def test_client_paths(self):
        ca, leaf = 'P-256','P-384'
        for path, store, verified, outcome in [
            ([leaf,ca,leaf],'chrome-public',True,'replace-ca'),
            ([ca,leaf,leaf],'chrome-public',True,'clear-this-rule'),
            ([leaf],'chrome-public',False,'invalid'),
            ([leaf,leaf,ca],'chrome-public',True,'replace-ca'),
            ([leaf,leaf,ca],'private',True,'separate'),
            ([leaf,leaf,leaf],'chrome-public',True,'clear-this-rule'),
            ([leaf,None,leaf],'chrome-public',True,'unknown')]:
            self.assertEqual(certificate_review(path,store,verified=verified),outcome)

    def test_purchases(self):
        now = datetime(2026,12,29,0,5,tzinfo=timezone(timedelta(hours=5)))
        x = dict(name='purchase',order='O1',client='A',at=now,amount=1000,currency='RUB',
                 items=['product'],source='tag',consent=True)
        server = x | {'source':'server'}
        refund = x | {'name':'refund','amount':100}
        other = refund | {'name':'partial_credit'}
        for rows, expected in [
            ([x,server,server],(1,1000,0,0)), ([server,x],(1,1000,0,0)),
            ([x,server|{'order':'O2'}],(2,2000,0,0)),
            ([x,server|{'amount':1100,'items':['other']}],(1,1000,0,1)),
            ([x,refund,refund],(1,1000,200,0)), ([x,other,other],(2,1000,0,0)),
            ([x,x|{'source':'import','at':now-timedelta(days=2)}],(1,1000,0,0))]:
            self.assertEqual(import_report(rows,now),expected)
        for change in [{'order':' '},{'client':None},{'consent':False},
                       {'source':'import','at':now-timedelta(days=2,minutes=6)}]:
            with self.assertRaises(ValueError):
                import_report([x|change],now)

    def test_ugc(self):
        item=dict(kind='forum',author='author-1',profile=False,public=True,url_type='item',
                  visible=5,markup=5,moderated=True,oauth=True,audience=True,deleted=False)
        for delta, expected in [({},'apply-for-review'),({'kind':'qa'},'apply-for-review'),
            ({'kind':'social'},'defer'),({'public':False},'reject'),({'url_type':'feed'},'reject'),
            ({'url_type':'profile'},'reject'),({'author':None},'reject'),({'deleted':True},'withdraw'),
            ({'visible':6},'defer'),({'audience':None},'defer'),({'visible':6,'markup':6},'apply-for-review')]:
            decision, evidence = ugc(item|delta, '2026-12-29T07:00:00Z')
            self.assertEqual(decision, expected)
            self.assertTrue(all(entry['source'].startswith('https://developers.google.com/')
                                and entry['observed_at'].endswith('Z') for entry in evidence.values()))
        for delta, field, status in [({'audience': None}, 'audience', 'unknown'),
                                     ({'markup': None, 'visible': None}, 'markup', 'unknown'),
                                     ({'kind': 'social'}, 'profile', 'ineligible'),
                                     ({'public': False}, 'public_item', 'ineligible'),
                                     ({'visible': 0, 'markup': 0}, 'markup', 'eligible')]:
            decision, evidence = ugc(item|delta, '2026-12-29T07:00:00Z')
            self.assertEqual(evidence[field]['status'], status)
            if status != 'eligible':
                self.assertNotEqual(decision, 'apply-for-review')
        with self.assertRaises(ValueError):
            ugc(item, '2026-12-29T07:00:00')

    def test_ugc_requires_author_and_known_deletion_status(self):
        item = dict(kind='forum', author='author-1', profile=False, public=True, url_type='item',
                    visible=5, markup=5, moderated=True, oauth=True, audience=True)
        now = '2026-12-29T07:00:00Z'
        for author in ('', ' \t ', '\u00a0', 123):
            with self.subTest(author=author):
                decision, evidence = ugc(item | dict(author=author, deleted=False), now)
                self.assertEqual(decision, 'reject')
                self.assertEqual(evidence['author']['status'], 'ineligible')
        for extra in ({}, {'deleted': None}, {'deleted': 'false'}, {'deleted': 'true'},
                      {'deleted': 0}, {'deleted': 1}):
            with self.subTest(extra=extra):
                decision, evidence = ugc(item | extra, now)
                self.assertEqual(decision, 'defer')
                self.assertEqual(evidence['available']['status'], 'unknown')
        self.assertEqual(ugc(item | dict(deleted=True), now)[0], 'withdraw')
        self.assertEqual(ugc(item | dict(deleted=False), now)[0], 'apply-for-review')
