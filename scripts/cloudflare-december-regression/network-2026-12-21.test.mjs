import assert from 'node:assert/strict';
import { readFileSync, writeFileSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { execFileSync, spawnSync } from 'node:child_process';
import { createServer, request } from 'node:https';
import test from 'node:test';
import { standardHostname, effectiveMatchType, selectHostnameRoute, reviewHostnameConnection, reviewAlternativePaths, inspectPublicCertificate, reviewRegionalSnapshot, reviewRegionalSwitch } from './network-2026-12-21.mjs';

const fixture = JSON.parse(readFileSync(new URL('./network-2026-12-21.json', import.meta.url), 'utf8'));
globalThis.fetch = () => { throw new Error('External network forbidden'); };
const copy = value => structuredClone(value);
const route = (hostname, change = () => {}) => { const inventory = copy(fixture.routeInventory); change(inventory); return selectHostnameRoute(hostname, inventory); };
function connection(change = () => {}, expectedDecision = 'allow') {
  const input = { target: copy(fixture.target), inventory: copy(fixture.routeInventory), ...copy(fixture.hostnameCases.find(row => row.expectedDecision === expectedDecision)) };
  change(input); return reviewHostnameConnection(input);
}
const alternatives = change => { const input = copy(fixture.alternativePaths); change?.(input); return reviewAlternativePaths(input); };
const regional = change => { const input = copy(fixture.regionalSwitch); change?.(input); return reviewRegionalSwitch(input); };
const regionalPlan = { ...fixture.regionalSwitch.plan, regionKey: 'fixture-region-b', phase: 'active', after: fixture.regionalSwitch.plan.changedAt };

for (const name of ['ssh.internal.local', 'bastion', '_ssh.internal.local', 'xn--bcher-kva.internal.local']) test(`standard hostname accepted: ${name}`, () => assert.equal(standardHostname(name), true));
for (const name of ['SSH.internal.local', 'ssh.internal.local.', '*.internal.local', 'bücher.internal.local', '127.0.0.1', '2001:db8::1', 'xn--a.local', 'https://ssh.internal.local', 'a..local', 'a'.repeat(64)+'.local']) test(`nonstandard hostname is not silently rewritten: ${name}`, () => assert.equal(standardHostname(name), false));
test('create omission defaults suffix; PATCH omission retains existing exact', () => {
  assert.equal(effectiveMatchType({}, { operation: 'create' }), 'suffix');
  assert.equal(effectiveMatchType({ hostname: 'other.local' }, { operation: 'patch', previous: 'exact' }), 'exact');
  assert.equal(effectiveMatchType({ match_type: 'suffix' }, { operation: 'patch', previous: 'exact' }), 'suffix');
  assert.equal(effectiveMatchType({}, { operation: 'patch' }), 'UNKNOWN');
  assert.equal(effectiveMatchType({ match_type: null }, { operation: 'create' }), 'UNKNOWN');
});
for (const [hostname, id] of [
  ['internal.local', 'route-parent'], ['ssh.internal.local', 'route-ssh'], ['x.ssh.internal.local', 'route-parent'],
  ['ops.internal.local', 'route-ops'], ['api.ops.internal.local', 'route-api'], ['x.api.ops.internal.local', 'route-ops']
]) test(`route precedence: ${hostname}`, () => {
  const selected = route(hostname);
  assert.equal(selected.state, 'SELECTED'); assert.equal(selected.selected.id, id);
  assert.equal(selected.authorization, 'NOT_EVALUATED');
});
test('suffix is a DNS label boundary and never a substring match', () => {
  for (const host of ['notinternal.local', 'internal.local.example', 'ssh.internal.local.example']) assert.equal(route(host).state, 'NO_ROUTE');
});
test('route order does not change precedence', () => {
  assert.deepEqual(route('api.ops.internal.local', input => input.routes.reverse()), route('api.ops.internal.local'));
});
test('legacy suffix requires evidence, unlike a missing API field', () => {
  assert.equal(route('x.ssh.internal.local', input => { delete input.routes[2].match_type; input.routes[2].confirmedLegacySuffix = true; }).selected.id, 'route-ssh');
  assert.equal(route('ssh.internal.local', input => { delete input.routes[2].match_type; }).state, 'UNKNOWN');
});
test('same hostname exact plus suffix is an invalid inventory, not a supported tie', () => {
  const result = route('ssh.internal.local', input => { input.routes.push({ ...input.routes[2], id: 'other-route', match_type: 'suffix' }); });
  assert.equal(result.state, 'UNKNOWN'); assert.ok(result.issues.includes('duplicate_route_id_or_hostname'));
});
test('incomplete or unknown route export cannot predict a route', () => {
  assert.equal(route('ssh.internal.local', input => { input.complete = false; }).state, 'UNKNOWN');
  assert.equal(route('ssh.internal.local', input => { input.routes[0].match_type = 'future-type'; }).state, 'UNKNOWN');
});
test('empty complete inventory means no route, not a configured target', () => {
  assert.equal(route('ssh.internal.local', input => { input.routes = []; }).state, 'NO_ROUTE');
});
test('hostname allow and deny need separately correlated Access evidence', () => {
  assert.equal(connection().verdict, 'PASS');
  assert.equal(connection(() => {}, 'deny').verdict, 'PASS');
  assert.equal(connection(input => { delete input.observation.access; }).verdict, 'UNKNOWN');
});
test('a saved target without a matching route is not reachable', () => {
  const result = connection(input => { input.inventory.routes = []; });
  assert.equal(result.verdict, 'FAIL'); assert.ok(result.failures.includes('hostname_has_no_route'));
});
test('old connection cannot qualify a route or policy change', () => {
  assert.equal(connection(input => { input.observation.newConnection = false; }).verdict, 'UNKNOWN');
  assert.equal(connection(input => { input.observation.startedAt = '2026-12-20T23:59:59Z'; }).verdict, 'UNKNOWN');
});
test('route observation from another connector is not the selected path', () => {
  assert.equal(connection(input => { input.observation.connectorId = 'tunnel-a'; }).verdict, 'UNKNOWN');
});
for (const field of ['connectionId', 'targetId', 'applicationId', 'policyRevision', 'protocol', 'port']) test(`unrelated Access ${field} never proves enforcement`, () => {
  assert.equal(connection(input => { input.observation.access[field] = field === 'port' ? 23 : 'other'; }).verdict, 'UNKNOWN');
});
test('confirmed deny plus connected application is contradictory', () => {
  assert.equal(connection(input => { input.observation.outcome = 'connected'; }, 'deny').verdict, 'FAIL');
});
for (const [kind, destination] of [['ipv4', '192.0.2.10'], ['ipv6', '2001:db8::10']]) test(`hostname target never matches ${kind}`, () => {
  const result = connection(input => { input.observation.kind = kind; input.observation.destination = destination; });
  assert.equal(result.hostnameTargetMatch, 'NO_MATCH'); assert.equal(result.verdict, 'SEPARATE_CONTROL_REQUIRED');
});
test('Local Domain Fallback and sibling hostname need separate controls', () => {
  assert.equal(connection(input => { input.observation.dnsViaGateway = false; }).hostnameTargetMatch, 'NO_MATCH');
  assert.equal(connection(input => { input.observation.destination = 'db.internal.local'; }).hostnameTargetMatch, 'NO_MATCH');
});
test('legacy IP target hostname label is not a DNS hostname target', () => {
  assert.equal(connection(input => { input.target.type = 'ip'; }).verdict, 'UNKNOWN');
});
test('all enumerated IPv4, IPv6 and Local DNS controls have independent evidence', () => {
  assert.equal(alternatives().verdict, 'PASS'); assert.equal(alternatives().paths.length, 3);
});
test('missing IPv6 or an incomplete inventory remains unknown', () => {
  assert.equal(alternatives(input => { input.observations = input.observations.filter(row => row.kind !== 'ipv6'); }).verdict, 'UNKNOWN');
  assert.equal(alternatives(input => { input.inventoryComplete = false; }).verdict, 'UNKNOWN');
});
test('unprotected direct IP cannot be hidden behind a good hostname result', () => {
  assert.equal(alternatives(input => { input.observations[0].outcome = 'connected'; input.observations[0].access.decision = 'allow'; }).verdict, 'FAIL');
});
test('403/denied without a matching IP target event stays unknown', () => {
  assert.equal(alternatives(input => { delete input.observations[0].access; }).verdict, 'UNKNOWN');
  assert.equal(alternatives(input => { input.observations[0].access.targetType = 'hostname'; }).verdict, 'UNKNOWN');
});
test('timeout alone cannot confirm CIDR route removal', () => {
  assert.equal(alternatives(input => { delete input.observations[1].routeTest; input.observations[1].outcome = 'timeout'; }).verdict, 'UNKNOWN');
});
test('Local DNS observation must refer to the current resolved IP and path', () => {
  assert.equal(alternatives(input => { input.observations[2].resolvedIp = '192.0.2.11'; }).verdict, 'UNKNOWN');
  assert.equal(alternatives(input => { input.observations[2].dnsViaGateway = true; }).verdict, 'UNKNOWN');
});
test('duplicate path evidence and stale inventory cannot increase coverage', () => {
  assert.equal(alternatives(input => { input.observations.push(copy(input.observations[0])); }).verdict, 'UNKNOWN');
  assert.equal(alternatives(input => { input.observations[1].routeTest.inventoryRevision = 'old'; }).verdict, 'UNKNOWN');
});

test('prepared region, newly established connections and rollback are separate', () => {
  const result = regional();
  assert.equal(result.verdict, 'PASS');
  assert.deepEqual(Object.values(result.phases).map(phase => phase.verdict), ['PASS', 'PASS', 'PASS']);
  assert.equal(result.action, 'REPORT_ONLY'); assert.equal(result.geographicEnforcement, 'NOT_MEASURED');
  assert.equal(result.providerQualification, 'NOTRUN');
});
test('system trust cannot stand in for an application-specific trust store', () => {
  const result = regional(input => { input.before.trustStores = input.before.trustStores.filter(row => row.storeId !== 'browser-private-store'); });
  assert.equal(result.verdict, 'UNKNOWN');
});
test('untrusted destination certificate prevents qualification', () => {
  assert.equal(regional(input => { input.before.trustStores.find(row => row.certificateId === 'cert-b').trusted = false; }).verdict, 'FAIL');
});
test('Selected is not evidence that the active region is using its certificate', () => {
  assert.equal(regional(input => { input.after.certificates.find(row => row.id === 'cert-b').status = 'selected'; }).verdict, 'UNKNOWN');
});
test('an in-use expired certificate is detected even if a probe says HTTP200', () => {
  assert.equal(regional(input => { input.after.certificates.find(row => row.id === 'cert-b').notAfter = '2026-12-21T01:00:00Z'; }).verdict, 'FAIL');
});
test('certificate region and private-key scope are independent of connection success', () => {
  assert.equal(regional(input => { input.after.certificates.find(row => row.id === 'cert-b').regionKey = 'fixture-region-a'; }).verdict, 'FAIL');
  assert.equal(regional(input => { input.after.certificates.find(row => row.id === 'cert-b').keyScope = 'global'; }).verdict, 'FAIL');
});
test('inactive region cannot have its certificate confirmed In-use', () => {
  assert.equal(regional(input => { input.before.certificates.find(row => row.id === 'cert-b').status = 'in_use'; }).verdict, 'FAIL');
});
test('TLS inspection off is not equivalent to healthy regional inspection', () => {
  assert.equal(regional(input => { input.after.settings.find(row => row.regionKey === 'fixture-region-b').tlsEnabled = false; }).verdict, 'FAIL');
});
test('unentitled destination cannot pass even with prepared certificate fixtures', () => {
  assert.equal(regional(input => { input.before.availableRegionKeys = ['fixture-region-a', 'EARTH']; }).verdict, 'FAIL');
});
test('old or missing new-connection evidence leaves failover unknown', () => {
  assert.equal(regional(input => { input.after.probes[0].startedAt = '2026-12-21T00:59:59Z'; }).verdict, 'UNKNOWN');
  assert.equal(regional(input => { input.after.probes = []; }).verdict, 'UNKNOWN');
  assert.equal(regional(input => { input.rollback.probes[0].connectionId = input.after.probes[0].connectionId; }).verdict, 'UNKNOWN');
});
test('TLS success and HTTP200 without inspection evidence is insufficient', () => {
  assert.equal(regional(input => { delete input.after.probes[0].inspectionObserved; }).verdict, 'UNKNOWN');
  assert.equal(regional(input => { input.after.probes[0].certificateId = 'cert-a'; }).verdict, 'UNKNOWN');
});
test('future or stale trust observations cannot qualify pre-distribution', () => {
  assert.equal(regional(input => { input.before.trustStores.find(row => row.certificateId === 'cert-b').observedAt = '2026-12-21T01:01:00Z'; }).verdict, 'UNKNOWN');
  assert.equal(regional(input => { input.before.trustStores.find(row => row.certificateId === 'cert-b').observedAt = '2026-12-20T00:00:00Z'; }).verdict, 'UNKNOWN');
});
test('duplicate certificate or probe is ambiguous evidence', () => {
  assert.equal(regional(input => { input.after.certificates.push(copy(input.after.certificates.find(row => row.id === 'cert-b'))); }).verdict, 'UNKNOWN');
  assert.equal(regional(input => { input.after.probes.push(copy(input.after.probes[0])); }).verdict, 'UNKNOWN');
});
test('the previous region certificate must remain available for rollback', () => {
  const result = regional(input => { input.after.settings.find(row => row.regionKey === 'fixture-region-a').certificateId = 'replacement-not-qualified'; });
  assert.equal(result.verdict, 'UNKNOWN'); assert.ok(result.unknown.includes('rollback_certificate_not_retained'));
  assert.equal(regional(input => { input.after.certificates = input.after.certificates.filter(row => row.id !== 'cert-a'); }).verdict, 'UNKNOWN');
});
test('reversed switch/rollback time is not a successful sequence', () => {
  assert.equal(regional(input => { input.plan.rollbackAt = input.plan.changedAt; }).verdict, 'UNKNOWN');
});
test('Earth requires explicit wider policy and never preserves a regional-key claim', () => {
  const snapshot = copy(fixture.regionalSwitch.after);
  snapshot.activeRegionKey = 'EARTH';
  for (const cert of snapshot.certificates) cert.status = cert.id === 'cert-earth' ? 'in_use' : 'selected';
  for (const probe of snapshot.probes) probe.certificateId = 'cert-earth';
  const plan = { ...regionalPlan, regionKey: 'EARTH' };
  assert.equal(reviewRegionalSnapshot(snapshot, plan).verdict, 'FAIL');
  plan.allowedRegionKeys = [...plan.allowedRegionKeys, 'EARTH'];
  assert.equal(reviewRegionalSnapshot(snapshot, plan).verdict, 'FAIL');
  plan.requireRegionalKey = false;
  const result = reviewRegionalSnapshot(snapshot, plan);
  assert.equal(result.verdict, 'PASS'); assert.equal(result.scope, 'EARTH_UNRESTRICTED');
});
test('missing or malformed evidence never passes vacuously', () => {
  assert.equal(reviewAlternativePaths({ requiredPaths: [], observations: [] }).verdict, 'UNKNOWN');
  assert.equal(reviewRegionalSwitch(null).verdict, 'UNKNOWN');
  assert.equal(regional(input => { input.plan.requiredStoreIds = []; }).verdict, 'UNKNOWN');
  assert.equal(regional(input => { input.before.settings = {}; }).verdict, 'UNKNOWN');
  assert.equal(inspectPublicCertificate('not-a-certificate', '2026-12-21T00:00:00Z').verdict, 'UNKNOWN');
});
test('read-only report leaves original evidence unchanged', () => {
  const before = JSON.stringify(fixture);
  for (const hostname of fixture.routeQueries) selectHostnameRoute(hostname, fixture.routeInventory);
  reviewAlternativePaths(fixture.alternativePaths); reviewRegionalSwitch(fixture.regionalSwitch);
  assert.equal(JSON.stringify(fixture), before);
});

test('local TLS trust, hostname verification, switch and rollback use real certificates', async t => {
  const openssl = spawnSync('openssl', ['version'], { encoding: 'utf8', timeout: 5000 });
  if (openssl.status !== 0 || !/^OpenSSL 3\./.test(openssl.stdout)) { t.skip('OpenSSL 3 required; local TLS qualification NOTRUN'); return; }
  const dir = mkdtempSync(join(tmpdir(), 'seo-regional-tls-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const command = args => execFileSync('openssl', args, { cwd: dir, stdio: 'pipe', timeout: 10000 });
  writeFileSync(join(dir, 'leaf.ext'), 'basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\nsubjectAltName=DNS:service.example.test\n', { mode: 0o600 });
  const certificates = {};
  for (const region of ['a', 'b']) {
    command(['req', '-x509', '-newkey', 'rsa:2048', '-noenc', '-subj', `/CN=fixture-region-${region}`, '-days', '2', '-addext', 'basicConstraints=critical,CA:TRUE', '-addext', 'keyUsage=critical,keyCertSign,cRLSign', '-keyout', `${region}-ca.key`, '-out', `${region}-ca.pem`]);
    command(['req', '-new', '-newkey', 'rsa:2048', '-noenc', '-subj', '/CN=service.example.test', '-keyout', `${region}-leaf.key`, '-out', `${region}-leaf.csr`]);
    command(['x509', '-req', '-in', `${region}-leaf.csr`, '-CA', `${region}-ca.pem`, '-CAkey', `${region}-ca.key`, '-set_serial', '1', '-days', '2', '-extfile', 'leaf.ext', '-out', `${region}-leaf.pem`]);
    certificates[region] = { ca: readFileSync(join(dir, `${region}-ca.pem`)), key: readFileSync(join(dir, `${region}-leaf.key`)), cert: readFileSync(join(dir, `${region}-leaf.pem`)) };
  }
  const servers = [];
  t.after(async () => { for (const server of servers) { server.closeAllConnections(); await new Promise(resolve => server.close(resolve)); } });
  async function server(region) {
    const instance = createServer(certificates[region], (req, res) => {
      assert.equal(req.method, 'GET'); assert.equal(req.url, '/health');
      res.writeHead(200, { 'Content-Type': 'text/plain' }); res.end(`fixture-region-${region}`);
    });
    await new Promise((resolve, reject) => { instance.once('error', reject); instance.listen(0, '127.0.0.1', resolve); });
    servers.push(instance); return instance.address().port;
  }
  async function probe(port, ca, servername = 'service.example.test') {
    return new Promise((resolve, reject) => {
      const req = request({ hostname: '127.0.0.1', port, path: '/health', method: 'GET', servername, ca, rejectUnauthorized: true, agent: false }, res => {
        let body = ''; res.setEncoding('utf8');
        res.on('data', chunk => { body += chunk; if (body.length > 1024) req.destroy(new Error('Fixture body limit')); });
        res.on('end', () => resolve({ status: res.statusCode, body, verified: res.socket?.authorized === true }));
      });
      const timer = setTimeout(() => req.destroy(new Error('Fixture request deadline')), 3000);
      req.once('close', () => clearTimeout(timer)); req.once('error', reject); req.end();
    });
  }
  const a = await server('a'), b = await server('b');
  const now = new Date().toISOString();
  const parsed = inspectPublicCertificate(certificates.a.ca.toString(), now);
  assert.equal(parsed.verdict, 'PASS'); assert.equal(parsed.ca, true); assert.equal(parsed.region, 'NOT_IN_CERTIFICATE_EVIDENCE');
  assert.equal(inspectPublicCertificate(certificates.a.cert.toString(), now).verdict, 'FAIL');
  assert.equal(inspectPublicCertificate(certificates.a.ca.toString(), '2099-01-01T00:00:00Z').validAt, false);
  assert.deepEqual(await probe(a, certificates.a.ca), { status: 200, body: 'fixture-region-a', verified: true });
  await assert.rejects(probe(b, certificates.a.ca), error => ['UNABLE_TO_VERIFY_LEAF_SIGNATURE', 'UNABLE_TO_GET_ISSUER_CERT_LOCALLY', 'SELF_SIGNED_CERT_IN_CHAIN'].includes(error.code));
  const both = [certificates.a.ca, certificates.b.ca];
  assert.equal((await probe(b, both)).body, 'fixture-region-b');
  assert.equal((await probe(a, both)).body, 'fixture-region-a');
  await assert.rejects(probe(b, both, 'wrong.example.test'), error => error.code === 'ERR_TLS_CERT_ALTNAME_INVALID');
});
