"""Policy and transport comparisons on local, synthetic observations only."""
from hashlib import sha256
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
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
        elif self.path == '/stopped':
            self.send_response(503)
        elif self.path == '/private':
            self.send_response(401)
        else:
            self.send_response(200)
        self.send_header('X-Robots-Tag','noindex')
        self.end_headers()


def local_request(port, host, path):
    conn = HTTPConnection('127.0.0.1', port, timeout=5)
    try:
        conn.request('GET',path,headers={'Host':host})
        response = conn.getresponse()
        response.read()
        return response.status,response.getheader('X-Robots-Tag')
    finally:
        conn.close()


def client(port, method, owner, repo):
    if (method,owner,repo) != ('GET','demo','recipes'):
        return 'denied'
    return local_request(port,'api.github.com',f'/repos/{owner}/{repo}')[0]


def revision(files):
    return sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()


def trust(manifest, approval, *, parent=False, headless=False, enforcement=None):
    if not enforcement or parent or headless:
        return 'manual'
    return 'approved' if revision(manifest)==approval else 'review'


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


def send_alert(state, percent, thresholds, bucket, window, policy, *, matching=True):
    if (len(thresholds)>5 or len(set(thresholds))!=len(thresholds)
            or any(type(t) is not int or not 1<=t<=100 for t in thresholds)):
        raise ValueError('thresholds')
    if not matching or percent is None:
        return None
    high = max((x for x in thresholds if x<=percent),default=None)
    scope = (policy,bucket,window)
    if high and high>state.get(scope,0):
        state[scope]=high
        return high


def check_spend(state, limits, spend_cents, bucket, window, revision, *, matching=True):
    """One budget bucket, one UTC window, matching capped policies only."""
    policy, cap, thresholds = max(limits, key=lambda rule: rule[1])
    if sum(amount == cap for _, amount, _ in limits) != 1:
        raise ValueError('equal caps require a separately verified tie rule')
    if cap <= 0 or spend_cents < 0:
        raise ValueError('budget')
    threshold = send_alert(state, 100 * spend_cents // cap, thresholds, bucket,
                           window, policy, matching=matching)
    return dict(revision=revision, policy=policy, bucket=bucket, window=window,
                spend_cents=spend_cents, cap_cents=cap, threshold=threshold, delivery='NOTRUN')


def gateway(route, dns, audience, redirected=False):
    if redirected or dns!='active':
        return 'stop'
    routes = {'/run','/v1/chat/completions','/v1/responses','/v1/messages','/compat/chat/completions'}
    if route in routes:
        return 'send' if audience=={'gateway'} else 'deny'
    if route=='/openai/v1/chat/completions':
        return 'send' if audience=={'gateway','provider'} else 'deny'
    return 'unknown'


def connector(expected, evidence):
    if not expected or set(evidence)!=set(expected):
        return 'unknown'
    for replica, generation in expected.items():
        row = evidence[replica]
        if (row.get('generation')!=generation or not row.get('registered')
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
    if row.get('egress')!=row.get('expected'):
        return 'unexpected-path'
    if not row.get('egress'):
        return 'unknown'
    if row.get('status')==200:
        return 'content' if row.get('marker') else 'unexpected-content'
    return {301:'redirect',302:'redirect',401:'auth',403:'denied',429:'rate'}.get(row.get('status'),'unknown')


def vpn(row):
    for stage in ('network','identity','negotiated'):
        if row.get(stage) is None:
            return 'unknown'
        if row[stage] is False:
            return stage
    return 'observed'


class Network(unittest.TestCase):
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
        original={'settings':{'onOpen':'setup.txt'},'setup.txt':'inert v1','rule':'review only'}
        ok=revision(original)
        self.assertEqual(trust(original,ok,enforcement=True),'approved')
        for change in [{'setup.txt':'inert v2'},{'local':{}},{'settings':{'reload':'other'}},{'rule':'new'}]:
            self.assertEqual(trust(original|change,ok,enforcement=True),'review')
        for mode in [{'parent':True},{'headless':True},{'enforcement':None}]:
            self.assertEqual(trust(original,ok,**({'enforcement':True}|mode)),'manual')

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
        for thresholds in [[0],[50,50],[1,2,3,4,5,6],[1.2],[101]]:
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

    def test_credentials(self):
        g={'gateway'}
        for path in ['/run','/v1/chat/completions','/v1/responses','/v1/messages','/compat/chat/completions']:
            self.assertEqual(gateway(path,'active',g),'send')
            self.assertEqual(gateway(path,'active',{'access'}),'deny')
            self.assertEqual(gateway(path,'pending_dcv',g),'stop')
            self.assertEqual(gateway(path,'active',g,True),'stop')
        route='/openai/v1/chat/completions'
        self.assertEqual(gateway(route,'active',g),'deny')
        self.assertEqual(gateway(route,'active',g|{'provider'}),'send')
        self.assertEqual(gateway('/unknown','active',g),'unknown')

    def test_replicas(self):
        expected={'one':2,'two':1}
        a=dict(generation=2,registered=True,key_exchange='X25519MLKEM768',
               signature_algorithm='ML-DSA-44',transport='quic',bootstrap='ready',http=200)
        b=a|dict(generation=1,transport='http2')
        self.assertEqual(connector(expected,{'one':a,'two':b}),'observed-profile-only')
        self.assertEqual(connector(expected,{'one':a}),'unknown')
        for change in [{'generation':1},{'registered':False},{'bootstrap':'unavailable'},{'transport':None}]:
            self.assertEqual(connector(expected,{'one':a|change,'two':b}),'unknown')
        for change in [{'key_exchange':None},{'signature_algorithm':'unknown'}]:
            self.assertEqual(connector(expected,{'one':a,'two':b|change}),'review')

    def test_path(self):
        base=dict(egress='test',expected='test',status=200,marker=True,dns=True,tls=True)
        for delta,verdict in [({},'content'),({'marker':False},'unexpected-content'),({'status':401},'auth'),
             ({'status':403},'denied'),({'status':429},'rate'),({'status':302},'redirect'),({'tls':False},'tls'),
             ({'dns':False},'dns'),({'timeout':True},'timeout'),({'egress':'other'},'unexpected-path')]:
            self.assertEqual(path_result(base|delta),verdict)
        for change,state in [({},'observed'),({'network':False},'network'),({'negotiated':None},'unknown'),
                             ({'identity':False},'identity'),({'negotiated':False},'negotiated')]:
            self.assertEqual(vpn(dict(network=True,identity=True,negotiated=True)|change),state)

    def test_prerender(self):
        config = json.loads(Path(__file__).with_name('vercel-cache.json').read_text(encoding='utf-8'))
        self.assertEqual(config['version'], 3)
        rules = config['afterCacheBypass']

        def matches(predicate, headers):
            value = headers[predicate['type']].get(predicate['key'])
            check = predicate['value']
            if value is None:
                return False
            if 're' in check:
                return bool(re.search(check['re'], value))
            return value == check['eq']

        hits = []
        for route in ['prerender', 'api', 'ssr']:
            for ua in ['FixtureBot/1.0', 'ordinary']:
                for cached in (True, False):
                    for marker in ('0', '1', None):
                        headers = {
                            'request.header': {'user-agent': ua, 'x-has-head-metadata': '0'},
                            'cache.response.header': {'x-has-head-metadata': marker},
                        }
                        if route == 'prerender' and cached and any(
                                all(matches(p, headers) for p in rule['hasAll']) for rule in rules):
                            hits.append((route, ua, cached, marker))
        self.assertEqual(hits, [('prerender', 'FixtureBot/1.0', True, '0')])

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

    def test_shared_budget(self):
        policies = [(50, 'team', [50]), (100, 'all', [50,80])]
        cap, name, thresholds = max(policies)
        state = {}
        self.assertIsNone(send_alert(state, 40/cap*100, thresholds, 'shared', 1, name))
        self.assertEqual(state, {})
        self.assertEqual(send_alert(state, 85/cap*100, thresholds, 'shared', 1, name),80)
        self.assertEqual(state, {('all','shared',1):80})
