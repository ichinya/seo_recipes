import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { setTimeout as waitWithSignal } from 'node:timers/promises';
import test from 'node:test';
import { DEVICE_GRANT, enableDeviceFlowCopy, prepareDeviceRequest, describeAuthorizationContext, pollDeviceGrant } from './device-authorization.mjs';
import { replayScenario } from './device-authorization-cli.mjs';

const fixture = JSON.parse(readFileSync(new URL('./device-2026-12-21.json', import.meta.url), 'utf8'));
globalThis.fetch = () => { throw new Error('Network forbidden'); };
const success = { status: 200, body: { access_token: 'synthetic-opaque-token', token_type: 'Bearer' } };
const request = change => { const input = structuredClone(fixture.request); change?.(input); return prepareDeviceRequest(input); };
const context = change => { const input = structuredClone(fixture.context); change?.(input); return describeAuthorizationContext(input); };

async function run({ replies = [success], device = {}, override = {}, elapsed = 0, onWait } = {}) {
  let time = 0;
  const calls = [];
  const prompts = [];
  const events = [];
  const response = { ...fixture.deviceResponse, ...device };
  const result = await pollDeviceGrant({
    deviceResponse: response, clientId: fixture.request.clientId,
    tokenEndpoint: fixture.request.metadata.token_endpoint,
    now: () => time, wait: async ms => { time += ms; onWait?.(response); },
    onPrompt: value => prompts.push(value), onEvent: value => events.push(value),
    transport: async call => {
      const reply = replies[calls.length];
      calls.push({ ...call, at: time });
      time += elapsed;
      if (reply instanceof Error) throw reply;
      return reply;
    }, ...override,
  });
  return { result, calls, prompts, events };
}

for (const scenario of fixture.scenarios) test('device fixture: ' + scenario.id, async () => {
  const actual = await replayScenario(fixture, scenario);
  assert.equal(actual.state, scenario.expected.state);
  assert.deepEqual(actual.pollsAt, scenario.expected.pollsAt);
  assert.equal(actual.liveQualification, 'NOTRUN');
});

test('enable copy preserves app, policies, grant settings and unknown nested options', () => {
  const original = { name: 'fixture', policies: [{ id: 'existing' }], oauth_configuration: { grant: { session_duration: '1h' }, device_authorization: { futureOption: true } } };
  const before = structuredClone(original);
  const copy = enableDeviceFlowCopy(original);
  assert.deepEqual(original, before);
  assert.deepEqual(copy.policies, original.policies);
  assert.deepEqual(copy.oauth_configuration.grant, original.oauth_configuration.grant);
  assert.deepEqual(copy.oauth_configuration.device_authorization, { futureOption: true, enabled: true });
  copy.policies[0].id = 'changed';
  assert.equal(original.policies[0].id, 'existing');
});
for (const malformed of [null, [], { oauth_configuration: null }, { oauth_configuration: { device_authorization: 'true' } }]) test('malformed app cannot be silently replaced: ' + JSON.stringify(malformed), () => {
  assert.throws(() => enableDeviceFlowCopy(malformed), TypeError);
});
test('device request uses registered public client and resource, without callback or secret', () => {
  const value = request();
  assert.equal(value.method, 'POST');
  assert.equal(value.redirect, 'error');
  assert.deepEqual(Object.fromEntries(new URLSearchParams(value.body)), { client_id: 'fixture-public-client', resource: 'https://app.example.test/' });
});
test('MCP server is supported independently from MCP portal', () => assert.equal(request(input => { input.application.kind = 'mcp_server'; }).method, 'POST'));
for (const kind of ['mcp_portal', 'saas', 'unknown']) test('unsupported device application: ' + kind, () => assert.throws(() => request(input => { input.application.kind = kind; })));
for (const [label, change] of [
  ['org metadata does not enable app', input => { input.application.oauth_configuration.device_authorization.enabled = false; }],
  ['missing app flag', input => { delete input.application.oauth_configuration.device_authorization; }],
  ['OAuth disabled', input => { input.application.oauth_configuration.enabled = false; }],
  ['wrong issuer', input => { input.metadata.issuer = 'https://other.example.test/'; }],
  ['missing grant', input => { input.metadata.grant_types_supported = []; }],
  ['unapproved endpoint', input => { input.metadata.token_endpoint = 'https://other.example.test/token'; }],
  ['HTTP endpoint', input => { input.metadata.device_authorization_endpoint = 'http://auth.example.test/device'; }],
  ['credential URL', input => { input.metadata.token_endpoint = 'https://user:pass@auth.example.test/token'; }],
  ['URL fragment', input => { input.metadata.token_endpoint += '#fragment'; }],
  ['resource mismatch', input => { input.resource = 'https://other.example.test/'; }],
  ['not an origin', input => { input.endpointOrigins = ['https://auth.example.test/path']; }],
]) test('request rejects ' + label, () => assert.throws(() => request(change)));

test('browser allow is context evidence; remote CLI posture remains unverified', () => {
  assert.deepEqual(context(), { state: 'MATCHED_CONTEXT', issues: [], observedDecision: 'allow', policyReplayed: false, remoteCliPostureVerified: false, liveQualification: 'NOTRUN' });
});
test('browser denial is preserved even if remote CLI posture passes', () => {
  const report = context(input => { input.evaluation.decision = 'deny'; input.remoteCli.posture = 'pass'; });
  assert.equal(report.state, 'MATCHED_CONTEXT');
  assert.equal(report.observedDecision, 'deny');
});
for (const [label, change] of [
  ['CLI context', input => { input.evaluation.contextId = input.remoteCli.contextId; }],
  ['wrong source', input => { input.evaluation.contextSource = 'remote_cli'; }],
  ['wrong app', input => { input.evaluation.applicationId = 'other'; }],
  ['wrong resource', input => { input.evaluation.resource = 'https://other.example.test/'; }],
  ['wrong client', input => { input.evaluation.clientId = 'other'; }],
  ['wrong policy revision', input => { input.evaluation.policyRevision = 'other'; }],
  ['missing decision', input => { delete input.evaluation.decision; }],
  ['missing browser', input => { delete input.approvingBrowser; }],
]) test('authorization evidence incomplete: ' + label, () => assert.equal(context(change).state, 'INCOMPLETE_CONTEXT'));

test('omitted interval defaults to five seconds before first poll', async () => {
  const { calls } = await run({ device: { interval: undefined } });
  assert.equal(calls[0].at, 5000);
});
test('poll has exact grant, same client and private code; no callback, no redirect follow', async () => {
  const { calls } = await run();
  assert.deepEqual(Object.fromEntries(new URLSearchParams(calls[0].body)), { client_id: fixture.request.clientId, grant_type: DEVICE_GRANT, device_code: fixture.deviceResponse.device_code });
  assert.equal(calls[0].redirect, 'error');
  assert.equal(calls[0].timeoutMs, 55000);
});
test('caller mutation cannot change the pending private device code', async () => {
  const { calls } = await run({ onWait: response => { response.device_code = 'wrong-session'; } });
  assert.equal(new URLSearchParams(calls[0].body).get('device_code'), fixture.deviceResponse.device_code);
});
test('prompt always includes user code with complete URI but excludes private code', async () => {
  const { prompts, events } = await run();
  assert.equal(prompts[0].user_code, 'TEST-ONLY');
  assert.ok(prompts[0].verification_uri_complete);
  const audit = JSON.stringify({ prompts, events });
  assert.equal(audit.includes(fixture.deviceResponse.device_code), false);
  assert.equal(audit.includes(success.body.access_token), false);
});
test('opaque token is returned only to caller, missing token expiry stays unknown', async () => {
  const { result } = await run();
  assert.deepEqual(result.token, { accessToken: 'synthetic-opaque-token', tokenType: 'Bearer', expiresAtMs: null });
});
test('token lifetime starts when response is received, distinct from device code expiry', async () => {
  const { result } = await run({ elapsed: 2000, replies: [{ status: 200, body: { ...success.body, expires_in: 900 } }] });
  assert.equal(result.token.expiresAtMs, 907000);
});
test('late successful response cannot revive an expired device session', async () => {
  const { result } = await run({ device: { expires_in: 6 }, elapsed: 1000 });
  assert.equal(result.state, 'EXPIRED');
  assert.equal(Object.hasOwn(result, 'token'), false);
});
test('response latency does not shorten next wait', async () => {
  const { calls } = await run({ elapsed: 2000, replies: [{ status: 400, body: { error: 'authorization_pending' } }, success] });
  assert.deepEqual(calls.map(call => call.at), [5000, 12000]);
});
for (const [label, reply, expected] of [
  ['unknown OAuth error', { status: 400, body: { error: 'invalid_grant' } }, 'OAUTH_ERROR'],
  ['prototype-like OAuth error', { status: 400, body: { error: '__proto__' } }, 'OAUTH_ERROR'],
  ['pending on HTTP 503', { status: 503, body: { error: 'authorization_pending' } }, 'HTTP_ERROR'],
  ['redirect', { status: 302, body: {} }, 'HTTP_ERROR'],
  ['ambiguous response', { status: 400, body: { error: 'authorization_pending', access_token: 'private' } }, 'INVALID_RESPONSE'],
  ['no token', { status: 200, body: { token_type: 'Bearer' } }, 'INVALID_RESPONSE'],
  ['not bearer', { status: 200, body: { ...success.body, token_type: 'Unknown' } }, 'INVALID_RESPONSE'],
  ['negative lifetime', { status: 200, body: { ...success.body, expires_in: -1 } }, 'INVALID_RESPONSE'],
  ['non-object body', { status: 200, body: null }, 'INVALID_RESPONSE'],
]) test('terminal response: ' + label, async () => {
  const { result, calls } = await run({ replies: [reply, success] });
  assert.equal(result.state, expected);
  assert.equal(calls.length, 1);
  assert.equal(Object.hasOwn(result, 'token'), false);
});
test('transport error stops without copying sensitive error messages', async () => {
  const { result, events } = await run({ replies: [new Error('synthetic-secret-error')] });
  assert.equal(result.state, 'TRANSPORT_ERROR');
  assert.equal(JSON.stringify({ result, events }).includes('synthetic-secret-error'), false);
});
test('poll bound is a distinct local limit, not a false token expiry', async () => {
  const { result, calls } = await run({ replies: [{ status: 400, body: { error: 'authorization_pending' } }], override: { maxPolls: 1 } });
  assert.equal(result.state, 'POLL_LIMIT');
  assert.equal(calls.length, 1);
});
test('already cancelled session displays no code and sends no poll', async () => {
  const controller = new AbortController(); controller.abort();
  const { result, calls, prompts } = await run({ override: { signal: controller.signal } });
  assert.equal(result.state, 'CANCELLED');
  assert.equal(calls.length, 0);
  assert.equal(prompts.length, 0);
});
test('cancellation during wait prevents the next request', async () => {
  const controller = new AbortController();
  const { result, calls } = await run({ override: { signal: controller.signal }, onWait: () => controller.abort() });
  assert.equal(result.state, 'CANCELLED'); assert.equal(calls.length, 0);
});
test('real abort-aware timer rejection emits cancellation instead of throwing', async () => {
  const controller = new AbortController();
  const { result, calls, events } = await run({ override: {
    signal: controller.signal,
    wait: ms => { setImmediate(() => controller.abort()); return waitWithSignal(ms, undefined, { signal: controller.signal }); },
  } });
  assert.equal(result.state, 'CANCELLED');
  assert.equal(calls.length, 0);
  assert.equal(events.at(-1).state, 'CANCELLED');
});
test('failed wait is a separate terminal result without leaking its message', async () => {
  const { result, calls, events } = await run({ override: { wait: async () => { throw new Error('synthetic-private-wait-error'); } } });
  assert.equal(result.state, 'WAIT_ERROR');
  assert.equal(calls.length, 0);
  assert.equal(JSON.stringify({ result, events }).includes('synthetic-private-wait-error'), false);
});
for (const device of [{ interval: 0 }, { interval: '5' }, { expires_in: -1 }, { expires_in: null }, { interval: Number.MAX_SAFE_INTEGER }, { device_code: '' }, { verification_uri: 'http://auth.example.test/' }, { verification_uri_complete: 'https://other.example.test/' }]) test('invalid device response: ' + JSON.stringify(device), async () => {
  await assert.rejects(run({ device }));
});
test('early wait resolution cannot create a fast polling loop', async () => {
  await assert.rejects(run({ override: { wait: async () => {} } }), /Wait returned/);
});
test('backward clock is rejected', async () => {
  let calls = 0;
  await assert.rejects(run({ override: { now: () => calls++ === 0 ? 10000 : 9999 } }), /monotonic/);
});
test('missing transport never falls back to global fetch', async () => {
  await assert.rejects(run({ override: { transport: undefined } }), /Explicit transport/);
});
test('actual CLI produces secret-free offline evidence with all scenarios', () => {
  const cli = fileURLToPath(new URL('./device-authorization-cli.mjs', import.meta.url));
  const output = spawnSync(process.execPath, [cli], { encoding: 'utf8' });
  assert.equal(output.status, 0, output.stderr);
  const report = JSON.parse(output.stdout);
  assert.equal(report.reports.length, fixture.scenarios.length);
  assert.equal(report.liveQualification, 'NOTRUN');
  assert.equal(output.stdout.includes(fixture.deviceResponse.device_code), false);
  assert.equal(output.stdout.includes(success.body.access_token), false);
});
