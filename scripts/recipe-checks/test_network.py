"""Policy and transport comparisons on local, synthetic observations only."""
from hashlib import sha256
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from contextlib import ExitStack
from threading import Thread
import json
from pathlib import Path
import re
import unittest


def preview(approved, candidate, env):
    return approved == candidate and bool(approved) and set(env) <= {'PUBLIC_CANARY'}


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        host = self.headers['Host'].split(':')[0]
        self.server.requests.append((host, self.path))
        if host not in ('demo.test','api.github.com'):
            self.send_error(404)
            return
        if host == 'api.github.com':
            self.send_response(200 if self.path == '/repos/demo/recipes' else 403)
        elif self.path == '/replica':
            self.send_response(200)
            self.send_header('X-Replica', self.server.replica)
            self.end_headers()
            return
        elif self.path == '/stopped':
            self.send_response(503)
        elif self.path == '/private':
            self.send_response(401)
        else:
            self.send_response(200)
        self.send_header('X-Robots-Tag','noindex')
        self.end_headers()


def local_request(port, host, path, header='X-Robots-Tag'):
    conn = HTTPConnection('127.0.0.1', port, timeout=5)
    try:
        conn.request('GET',path,headers={'Host':host})
        response = conn.getresponse()
        response.read()
        return response.status,response.getheader(header)
    finally:
        conn.close()


def client(port, method, owner, repo):
    if (method,owner,repo) != ('GET','demo','recipes'):
        return 'denied'
    return local_request(port,'api.github.com',f'/repos/{owner}/{repo}')[0]


def revision(files):
    return sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()


def trust(manifest, approval, *, parent=False, headless=False, enforcement=None, source_known=True):
    """Check inert data again after each change. Never load a target as code."""
    if enforcement is not True or not source_known or parent or headless:
        return 'manual'
    if any(item.get('target') not in manifest['files'] for item in manifest['hooks']):
        return 'manual'
    return 'approved' if revision(manifest) == approval else 'review'


def release(previous, new, *, paused, approved):
    if paused:
        return 'hold'
    if previous.get('signer')!=new.get('signer') or not approved:
        return 'manual'
    return 'allow' if revision(new)==approved else 'review'


def binding(actual, desired, ready, public, *, busy=False):
    if busy or actual is None:
        return 'read-again'
    if not ready or not public:
        return 'hold'
    if desired == 'omit' or actual == desired:
        return 'keep'
    if desired is None and not actual:
        return 'keep'
    return 'unlink' if actual else 'link'


def validate_thresholds(thresholds):
    if (len(thresholds) > 5 or any(type(t) is not int or not 1 <= t <= 100 for t in thresholds)
            or len(set(thresholds)) != len(thresholds)):
        raise ValueError('thresholds')


def send_alert(state, percent, thresholds, bucket, window, policy, *, matching=True):
    validate_thresholds(thresholds)
    if not matching or percent is None:
        return None
    high = max((x for x in thresholds if x<=percent),default=None)
    scope = (policy,bucket,window)
    if high and high>state.get(scope,0):
        state[scope]=high
        return high


def check_spend(state, limits, spend_cents, bucket, window, revision, *, matching=True):
    """One budget bucket, one UTC window, matching capped policies only."""
    if type(spend_cents) is not int or spend_cents < 0 or not limits:
        raise ValueError('budget')
    for _, amount, alerts in limits:
        if type(amount) is not int or amount <= 0:
            raise ValueError('budget')
        validate_thresholds(alerts)
    policy, cap, thresholds = max(limits, key=lambda rule: rule[1])
    if sum(amount == cap for _, amount, _ in limits) != 1:
        raise ValueError('equal caps require a separately verified tie rule')
    threshold = send_alert(state, 100 * spend_cents // cap, thresholds, bucket,
                           window, policy, matching=matching)
    return dict(revision=revision, policy=policy, bucket=bucket, window=window,
                spend_cents=spend_cents, cap_cents=cap, threshold=threshold, delivery='NOTRUN')


def connector(expected, evidence):
    if not expected or set(evidence)!=set(expected):
        return 'unknown'
    for replica, generation in expected.items():
        row = evidence[replica]
        if (generation is None or row.get('generation')!=generation or row.get('registered') is not True
                or row.get('transport') not in ('quic','http2') or row.get('bootstrap')!='ready'):
            return 'unknown'
        if row.get('key_exchange')!='X25519MLKEM768' or row.get('signature_algorithm')!='ML-DSA-44':
            return 'review'
    return 'observed-profile-only'


def path_result(row):
    if row.get('dns') is False:
        return 'dns'
    if row.get('timeout'):
        return 'timeout'
    if row.get('tls') is False:
        return 'tls'
    if row.get('dns') is not True or row.get('tls') is not True:
        return 'unknown'
    if not row.get('egress') or not row.get('expected'):
        return 'unknown'
    if row.get('egress')!=row.get('expected'):
        return 'unexpected-path'
    if row.get('status')==200:
        if row.get('marker') is False:
            return 'unexpected-content'
        return 'content' if row.get('marker') is True else 'unknown'
    return {301:'redirect',302:'redirect',401:'auth',403:'denied',429:'rate'}.get(row.get('status'),'unknown')


def vpn(row):
    for stage in ('network','identity','negotiated'):
        if type(row.get(stage)) is not bool:
            return 'unknown'
        if row[stage] is False:
            return stage
    return 'observed'


class Network(unittest.TestCase):
    def test_preview_replicas(self):
        # Two independent HTTP listeners. The client chooses the replica, not Coolify.
        with ExitStack() as cleanup:
            servers = []
            for name in ('A', 'B'):
                server = cleanup.enter_context(HTTPServer(('127.0.0.1', 0), Fixture))
                server.requests = []
                server.replica = name
                thread = Thread(target=server.serve_forever, args=(.02,), daemon=True)
                thread.start()
                cleanup.callback(thread.join, 2)
                cleanup.callback(server.shutdown)
                servers.append(server)

            def read(index):
                return local_request(servers[index].server_port, 'demo.test', '/replica', 'X-Replica')

            self.assertEqual([read(i % 2) for i in range(20)], [(200, 'A'), (200, 'B')] * 10)
            servers[0].shutdown()
            servers[0].server_close()
            with self.assertRaises(OSError):
                read(0)
            self.assertEqual(read(1), (200, 'B'))

    def test_preview_and_local_http_mock(self):
        with HTTPServer(('127.0.0.1',0),Fixture) as server:
            server.requests=[]
            thread=Thread(target=server.serve_forever,args=(.02,),daemon=True)
            thread.start()
            try:
                port=server.server_port
                for host,path,status in [('unknown.test','/',404),('demo.test','/stopped',503),
                                         ('demo.test','/private',401),('demo.test','/',200)]:
                    result,header=local_request(port,host,path)
                    self.assertEqual(result,status)
                    if status==200:
                        self.assertEqual(header,'noindex')
                self.assertEqual(client(port,'GET','demo','recipes'),200)
                for args in [('POST','demo','recipes'),('GET','other','recipes'),('GET','demo','private')]:
                    self.assertEqual(client(port,*args),'denied')
                self.assertEqual(server.requests[-1],('api.github.com','/repos/demo/recipes'))
                self.assertEqual(len(server.requests),5)
            finally:
                server.shutdown()
                thread.join()
        self.assertTrue(preview('a','a',{'PUBLIC_CANARY':'preview'}))
        self.assertFalse(preview('a','b',{}))
        self.assertFalse(preview('a','a',{'PROD':'dummy'}))

    def test_dependency_gate(self):
        for version,want in [('3.16.1','update'),('3.17.0','fixed-here'),('dev','review')]:
            decision = 'review'
            if re.fullmatch(r'3\.\d+\.\d+',version):
                decision='fixed-here' if tuple(map(int,version.split('.')))>=(3,17,0) else 'update'
            self.assertEqual(decision,want)

    def test_workspace_approval(self):
        hook = dict(event='onOpen', target='setup.txt')
        original = dict(hooks=[hook], files={'setup.txt': 'inert v1'}, rule='review only')
        approved = revision(original)
        self.assertEqual(trust(original, approved, enforcement=True), 'approved')
        for change in [dict(files={'setup.txt': 'inert v2'}), dict(local={}),
                       dict(hooks=[hook, dict(event='onReload', target='setup.txt')]),
                       dict(rule='new'), dict(client_version='changed')]:
            with self.subTest(change=change):
                self.assertEqual(trust(original | change, approved, enforcement=True), 'review')
        for mode in [dict(parent=True), dict(headless=True), dict(enforcement=None),
                     dict(enforcement='unknown'), dict(source_known=False)]:
            self.assertEqual(trust(original, approved, **({'enforcement': True} | mode)), 'manual')
        unresolved = original | dict(files={})
        self.assertEqual(trust(unresolved, revision(unresolved), enforcement=True), 'manual')

    def test_artifact_approval(self):
        a=dict(source='reviewed',files={'worker.js':'digest'},signer='known',target='lab',tools='1.2.0')
        for changes,verdict in [({},'allow'),({'files':{}},'review'),({'target':'other'},'review'),
                               ({'tools':'other'},'review'),({'signer':'new'},'manual')]:
            self.assertEqual(release(a,a|changes,paused=False,approved=revision(a)),verdict)
        self.assertEqual(release(a,a,paused=True,approved=revision(a)),'hold')

    def test_reconcile(self):
        for current,want,next_step in [('A','B','unlink'),('','B','link'),('B','B','keep'),
            ('B',None,'unlink'),('B','omit','keep'),(None,'B','read-again'),('B','A','unlink')]:
            self.assertEqual(binding(current,want,True,True),next_step)
        self.assertEqual(binding('A','B',True,False),'hold')
        self.assertEqual(binding('A','B',False,True),'hold')
        self.assertEqual(binding('A','B',True,True,busy=True),'read-again')

    def test_spend(self):
        state={}
        def alert(value, bucket='a', window=1, **kw):
            return send_alert(state,value,[50,80],bucket,window,'policy',**kw)
        self.assertIsNone(alert(40))
        self.assertIsNone(alert(85,matching=False))
        self.assertEqual(alert(85),80)
        self.assertIsNone(alert(85))
        self.assertIsNone(alert(50))
        self.assertEqual(alert(50,bucket='b'),50)
        self.assertEqual(alert(50,window=2),50)
        for thresholds in [[0],[50,50],[1,2,3,4,5,6],[1.2],[101],[True]]:
            with self.assertRaises(ValueError):
                send_alert({},80,thresholds,'a',1,'p')

    def test_shared_budget(self):
        state = {}
        # The lower cap would already have triggered at 40 USD.
        limits = [('team-a', 5000, [50]), ('team-b', 10000, [50, 80])]
        def check(value, *, day='2026-12-29', matching=True):
            return check_spend(state, limits, value, 'team', day, 'v1', matching=matching)
        self.assertIsNone(check(4000)['threshold'])
        self.assertIsNone(check(8500, matching=False)['threshold'])
        self.assertEqual(state, {})
        self.assertEqual(check(8500), dict(revision='v1', policy='team-b', bucket='team',
            window='2026-12-29', spend_cents=8500, cap_cents=10000, threshold=80,
            delivery='NOTRUN'))
        limits.reverse()
        self.assertIsNone(check(8500)['threshold'])
        self.assertEqual(check(5000, day='2026-12-30')['threshold'], 50)
        self.assertEqual(check_spend(state, limits, 5000, 'other', '2026-12-29', 'v1')['threshold'], 50)
        with self.assertRaises(ValueError):
            check_spend({}, limits + [('tie', 10000, [90])], 8500, 'team', '2026-12-29', 'v1')

    def test_replicas(self):
        expected={'one':2,'two':1}
        a=dict(generation=2,registered=True,key_exchange='X25519MLKEM768',
               signature_algorithm='ML-DSA-44',transport='quic',bootstrap='ready',http=200)
        b=a|dict(generation=1,transport='http2')
        self.assertEqual(connector(expected,{'one':a,'two':b}),'observed-profile-only')
        self.assertEqual(connector(expected,{'one':a}),'unknown')
        for change in [{'generation':1},{'registered':False},{'registered':'unknown'},
                       {'bootstrap':'unavailable'},{'transport':None}]:
            self.assertEqual(connector(expected,{'one':a|change,'two':b}),'unknown')
        for change in [{'key_exchange':None},{'signature_algorithm':'unknown'}]:
            self.assertEqual(connector(expected,{'one':a,'two':b|change}),'review')

    def test_path(self):
        base=dict(egress='test',expected='test',status=200,marker=True,dns=True,tls=True)
        for delta,verdict in [({},'content'),({'marker':False},'unexpected-content'),({'status':401},'auth'),
             ({'status':403},'denied'),({'status':429},'rate'),({'status':302},'redirect'),({'tls':False},'tls'),
             ({'dns':False},'dns'),({'timeout':True},'timeout'),({'egress':'other'},'unexpected-path')]:
            self.assertEqual(path_result(base|delta),verdict)
        for field in base:
            with self.subTest(missing=field):
                self.assertEqual(path_result({k:v for k,v in base.items() if k != field}), 'unknown')
        # A browser's local mDNS candidate cannot replace a server observation.
        self.assertEqual(path_result(base | dict(egress=None, candidate='fixture.local')), 'unknown')

    def test_vpn(self):
        for change,state in [({},'observed'),({'network':False},'network'),({'negotiated':None},'unknown'),
                             ({'negotiated':'unknown'},'unknown'),({'identity':1},'unknown'),
                             ({'identity':False},'identity'),({'negotiated':False},'negotiated')]:
            self.assertEqual(vpn(dict(network=True,identity=True,negotiated=True)|change),state)

    def test_prerender(self):
        config = json.loads(Path(__file__).with_name('vercel-cache.json').read_text(encoding='utf-8'))
        self.assertEqual(config['version'], 3)
        rules = config['afterCacheBypass']

        def matches(predicate, headers):
            source = {k.lower(): v for k, v in headers[predicate['type']].items()}
            value = source.get(predicate['key'].lower())
            check = predicate['value']
            if value is None:
                return False
            if 're' in check:
                return bool(re.search(check['re'], value, re.IGNORECASE))
            return value.casefold() == check['eq'].casefold()

        hits = []
        for route in ['prerender', 'api', 'ssr']:
            for ua in ['FixtureBot/1.0', 'fixturebot/1.0', 'ordinary']:
                for cached in ('fresh', 'stale', None):
                    for marker in ('0', '1', None):
                        headers = {
                            'request.header': {'User-Agent': ua, 'x-has-head-metadata': '0'},
                            'cache.response.header': {'x-has-head-metadata': marker},
                        }
                        if route == 'prerender' and cached and any(
                                all(matches(p, headers) for p in rule['hasAll']) for rule in rules):
                            hits.append((route, ua, cached, marker))
        self.assertEqual(hits, [('prerender', ua, cached, '0')
                                for ua in ('FixtureBot/1.0', 'fixturebot/1.0')
                                for cached in ('fresh', 'stale')])

    def test_expired_and_untrusted(self):
        self.assertEqual(binding('',None,True,True),'keep')
        data = dict(signer='vendor', scope='registry', rollout=5, expires=40,
                    routes=['demo.example'], bindings=['counter'], config='known')
        approval = revision(data)

        def evaluate(candidate, now, suspended, fresh=True):
            if not fresh or candidate['expires'] <= now:
                return 'manual'
            return release(data, candidate, paused=candidate['signer'] in suspended, approved=approval)

        self.assertEqual(evaluate(data, 10, {'other'}), 'allow')
        self.assertEqual(evaluate(data, 10, {'vendor'}), 'hold')
        self.assertEqual(evaluate(data, 40, set()), 'manual')
        self.assertEqual(evaluate(data, 10, set(), fresh=False), 'manual')
        for change in [{'scope':'all'}, {'routes':[]}, {'bindings':[]}, {'rollout':100},
                       {'config':'changed'}, {'force':True}]:
            self.assertEqual(evaluate(data|change,10,set()),'review')
        self.assertEqual(evaluate(data, 20, set()), 'allow')

    def test_spend_policy_scope(self):
        state = {}
        for policy in ('team', 'all'):
            limits = [(policy, 10000, [1, 25, 50, 80, 100])]
            for cents, expected in [(99, None), (100, 1), (8500, 80), (8500, None), (10000, 100)]:
                report = check_spend(state, limits, cents, 'shared', '2026-12-30', 'v1')
                self.assertEqual(report['threshold'], expected)
        self.assertEqual(len(state), 2)

    def test_invalid_budget_does_not_change_state(self):
        state = {}
        for cap, thresholds in [(0, [50]), (True, [50]), (2500, [50, 50])]:
            with self.assertRaises(ValueError):
                check_spend(state, [('a', cap, thresholds), ('b', 5000, [50])],
                            4000, 'shared', '2026-12-30', 'v1')
        self.assertEqual(state, {})
