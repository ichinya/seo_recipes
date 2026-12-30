import assert from 'node:assert/strict';
import { readFileSync, mkdtempSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { resolveSqlAccount, migrateSqlFlags, reviewObservabilityAccess, prepareSqlRequest, createSqlCollector } from './sql-observability.mjs';

const cli = fileURLToPath(new URL('./sql-observability-cli.mjs', import.meta.url));
const fixturePath = fileURLToPath(new URL('./sql-observability-2026-12-22.json', import.meta.url));
const fixture = JSON.parse(readFileSync(fixturePath, 'utf8'));
const copy = value => structuredClone(value);
const A = 'a'.repeat(32), B = 'b'.repeat(32), Z1 = '1'.repeat(32), Z2 = '2'.repeat(32), Z3 = '3'.repeat(32);
globalThis.fetch = () => { throw new Error('External network forbidden'); };
const query = changes => ({ ...copy(fixture.baseQuery), ...copy(changes ?? {}) });
const plan = (changes, principal = fixture.profiles.accountA) => prepareSqlRequest(query(changes), copy(principal));
const datasets = flags => ({ command: 'datasets', context: { configuredAccountId: A }, flags });
const access = changes => reviewObservabilityAccess({ principal: copy(fixture.profiles.observabilityRead), operation: 'logpushJobs.read', accountId: A, zoneInventory: copy(fixture.baseQuery.zoneInventory), ...changes });

test('environment overrides configured account for ordinary SQL API commands', () => {
  assert.equal(resolveSqlAccount({ envAccountId: B, configuredAccountId: A }).accountId, B);
  assert.equal(resolveSqlAccount({ configuredAccountId: A }).source, 'configuration');
});
for (const value of ['', null, 2, 'A'.repeat(32), 'a'.repeat(31), '../accounts/a']) test(`invalid explicit account does not fall back: ${JSON.stringify(value)}`, () => {
  assert.equal(resolveSqlAccount({ envAccountId: value, configuredAccountId: A }).state, 'BLOCKED');
});
test('only a complete sole-account inventory selects an account automatically', () => {
  assert.equal(resolveSqlAccount({ accountsComplete: true, accessibleAccounts: [A] }).accountId, A);
  assert.equal(resolveSqlAccount({ accountsComplete: false, accessibleAccounts: [A] }).state, 'UNKNOWN');
  assert.equal(resolveSqlAccount({ accountsComplete: true, accessibleAccounts: [A, A] }).state, 'UNKNOWN');
});
test('multi-account CI fails instead of choosing the first account', () => {
  assert.equal(resolveSqlAccount({ accountsComplete: true, accessibleAccounts: [A, B] }).reason, 'account_choice_required');
  assert.equal(resolveSqlAccount({ accountsComplete: true, accessibleAccounts: [] }).state, 'BLOCKED');
});
test('scope-account only asserts the already-resolved account', () => {
  assert.equal(migrateSqlFlags('query', { scopeAccount: B }, A).state, 'BLOCKED');
  assert.deepEqual(migrateSqlFlags('query', { scopeAccount: A }, A).warnings, ['scope_account_deprecated_assertion']);
  assert.equal(plan({ flags: { scopeAccount: A } }).accountId, A);
});
test('removed datasets flag is never converted into silent account selection', () => {
  assert.equal(migrateSqlFlags('datasets', { accountTag: B }, A).reason, 'account_tag_removed');
});
test('old attribute spelling migrates with a warning and conflict detection', () => {
  const migrated = migrateSqlFlags('datasets', { includeCustomAttributes: true }, A);
  assert.equal(migrated.includeAttributes, true); assert.equal(migrated.warnings.length, 1);
  assert.equal(migrateSqlFlags('datasets', { includeAttributes: false, includeCustomAttributes: true }, A).state, 'BLOCKED');
  assert.equal(migrateSqlFlags('datasets', { includeAttributes: 'true' }, A).state, 'BLOCKED');
});
test('unknown CLI flags and commands cannot produce an API request', () => {
  assert.equal(migrateSqlFlags('delete', {}, A).state, 'BLOCKED');
  assert.equal(migrateSqlFlags('query', { accountTag: B }, A).state, 'BLOCKED');
  assert.equal(migrateSqlFlags('datasets', { scopeZone: Z1 }, A).state, 'BLOCKED');
});
test('request builder fixes account path, JSON scope and inclusive time_range', () => {
  const result = plan({ flags: { scopeZone: Z1 } });
  assert.equal(result.method, 'POST');
  assert.equal(result.url, `https://api.cloudflare.com/client/v4/accounts/${A}/analytics/sql`);
  assert.deepEqual(result.body.scope, { zoneTag: Z1 });
  assert.deepEqual(result.body.time_range, fixture.baseQuery.window);
  assert.doesNotMatch(result.body.query, /WHERE|accountTag|zoneTag|timestamp/);
});
test('introspection uses account path and current include_attributes spelling', () => {
  const result = prepareSqlRequest({ ...datasets({ includeAttributes: true }), datasetName: 'events.httpRequests' }, fixture.profiles.accountA);
  assert.equal(result.method, 'GET'); assert.equal(result.body, null);
  assert.equal(result.url, `https://api.cloudflare.com/client/v4/accounts/${A}/analytics/sql/introspection?include_columns=true&include_attributes=true&dataset_name=events.httpRequests`);
});
test('data-backed attribute discovery requires an approved nonempty dataset', () => {
  assert.equal(prepareSqlRequest(datasets({ includeAttributes: true }), fixture.profiles.accountA).reason, 'attributes_require_dataset');
  for (const datasetName of ['', 'events.httpRequests&account_tag=other', 'events.other']) assert.equal(prepareSqlRequest({ ...datasets({ includeAttributes: true }), datasetName }, fixture.profiles.accountA).state, 'BLOCKED');
});
test('data-backed attributes require their own scoped permission evidence', () => {
  const principal = copy(fixture.profiles.accountA);
  principal.queryAccessEvidence = principal.queryAccessEvidence.filter(row => !row.queryId.startsWith('attributes:'));
  assert.equal(prepareSqlRequest({ ...datasets({ includeAttributes: true }), datasetName: 'events.httpRequests' }, principal).reason, 'attributes_data_permissions_unconfirmed');
  assert.equal(prepareSqlRequest(datasets({}), principal).state, 'READY');
});
test('fixed SQL templates reject arbitrary SQL, tenancy additions and mutation names', () => {
  assert.equal(plan({ query: 'SELECT COUNT(*) FROM events.httpRequests WHERE accountTag = $other' }).state, 'BLOCKED');
  assert.equal(plan({ queryId: 'delete-dashboard' }).state, 'BLOCKED');
  assert.equal(plan({ command: 'delete' }).state, 'BLOCKED');
  assert.equal(plan({ url: 'https://other.example.test/' }).url, `https://api.cloudflare.com/client/v4/accounts/${A}/analytics/sql`);
});
test('account ID equal to an Images account hash is not guessed or repaired', () => {
  assert.equal(plan({ context: { configuredAccountId: 'fixture-images-hash' } }).state, 'BLOCKED');
});
for (const window of [null, { start: '2026-12-21T00:00:00Z' }, { start: '2026-12-21T01:00:00Z', end: '2026-12-21T00:00:00Z' }, { start: '2026-02-30T00:00:00Z', end: '2026-03-03T00:00:00Z' }]) test(`invalid or unbounded window is blocked: ${JSON.stringify(window)}`, () => {
  assert.equal(plan({ window }).state, 'BLOCKED');
});
test('zone ownership must be known, unique and in the effective account', () => {
  assert.equal(plan({ flags: { scopeZone: Z3 } }).reason, 'zone_account_mismatch');
  assert.equal(plan({ flags: { scopeZone: Z1 }, zoneInventory: { complete: false, zones: [] } }).state, 'UNKNOWN');
  const zones = copy(fixture.baseQuery.zoneInventory.zones);
  zones.push(copy(zones[0]));
  assert.equal(plan({ flags: { scopeZone: Z1 }, zoneInventory: { complete: true, zones } }).state, 'UNKNOWN');
});
test('zone token cannot read the account or another owned zone', () => {
  assert.equal(plan({}, fixture.profiles.zoneA).state, 'BLOCKED');
  assert.equal(plan({ flags: { scopeZone: Z2 } }, fixture.profiles.zoneA).state, 'BLOCKED');
  assert.equal(plan({ flags: { scopeZone: Z1 } }, fixture.profiles.zoneA).state, 'READY');
});
test('base Analytics Read does not manufacture product/field qualification', () => {
  const principal = copy(fixture.profiles.accountA); delete principal.queryAccessEvidence;
  assert.equal(plan({}, principal).reason, 'dataset_field_permissions_unconfirmed');
  principal.queryAccessEvidence = [{ accountId: B, queryId: 'http-status-count-v1', state: 'CONFIRMED' }];
  assert.equal(plan({}, principal).state, 'UNKNOWN');
});
test('dataset/field evidence from one zone cannot qualify a sibling or account query', () => {
  const principal = copy(fixture.profiles.accountA);
  principal.queryAccessEvidence = principal.queryAccessEvidence.filter(row => row.zoneId === Z1);
  assert.equal(plan({ flags: { scopeZone: Z1 } }, principal).state, 'READY');
  assert.equal(plan({ flags: { scopeZone: Z2 } }, principal).state, 'UNKNOWN');
  assert.equal(plan({}, principal).state, 'UNKNOWN');
  delete principal.queryAccessEvidence[0].zoneId;
  assert.equal(plan({ flags: { scopeZone: Z1 } }, principal).state, 'UNKNOWN');
});
test('Observability role alone does not establish a SQL permission mapping', () => {
  assert.equal(plan({}, fixture.profiles.observabilityRead).state, 'UNKNOWN');
  assert.equal(plan({}, fixture.profiles.observabilityWrite).state, 'UNKNOWN');
  assert.equal(plan({ flags: { scopeZone: Z1 } }, fixture.profiles.zoneObservability).state, 'BLOCKED');
});

for (const sample of fixture.sqlCases) test(`executable SQL corpus: ${sample.id}`, async () => {
  let calls = 0;
  const input = query(sample.changes); const before = copy(input);
  const collector = createSqlCollector({ principal: fixture.profiles[sample.profile], token: 'fixture-not-a-real-credential', transport: async request => {
    calls++; assert.equal(request.redirect, 'error'); return copy(sample.response);
  } });
  const report = await collector.collect(input);
  assert.equal(report.state, sample.expectedState);
  assert.equal(calls, ['BLOCKED', 'UNKNOWN'].includes(sample.expectedState) ? 0 : 1);
  if (report.state !== 'DATA' && report.state !== 'EMPTY') assert.equal(report.rows, null);
  assert.equal(report.providerQualification, 'NOT_RUN'); assert.deepEqual(input, before);
});
for (const sample of fixture.permissionCases) test(`normalized permission corpus: ${sample.id}`, () => {
  const result = access({ principal: fixture.profiles[sample.profile], operation: sample.operation, zoneId: sample.zoneId ?? null });
  assert.equal(result.state, sample.expectedState); assert.equal(result.providerQualification, 'NOT_RUN');
});
test('Dashboards is a member role, never an API token permission', () => {
  const principal = copy(fixture.profiles.dashboardsMember); principal.kind = 'api_token';
  assert.equal(access({ principal, operation: 'dashboards.create' }).reason, 'dashboards_member_only');
});
test('Read plus Write grants stay additive; Read cannot remove deletion access', () => {
  const principal = copy(fixture.profiles.observabilityRead);
  principal.grants.push(copy(fixture.profiles.observabilityWrite.grants[0]));
  assert.equal(access({ principal, operation: 'logpushJobs.delete' }).state, 'ALLOWED_IN_MODEL');
});
test('account Observability cannot be represented as limited to one zone', () => {
  const principal = copy(fixture.profiles.observabilityRead); principal.grants[0].zoneIds = [Z1];
  assert.equal(access({ principal, operation: 'zoneObservability.read', zoneId: Z1 }).reason, 'account_role_cannot_be_zone_limited');
});
test('role evaluator rejects a foreign zone even for account-scoped Observability', () => {
  assert.equal(access({ operation: 'zoneObservability.read', zoneId: Z3 }).state, 'BLOCKED');
  assert.equal(access({ accountId: B }).state, 'DENIED_IN_MODEL');
});
test('incomplete or unknown assignments cannot prove deny or least privilege', () => {
  const principal = copy(fixture.profiles.observabilityRead); principal.inventoryComplete = false;
  assert.equal(access({ principal, operation: 'logpushJobs.delete' }).state, 'UNKNOWN');
  principal.inventoryComplete = true; principal.grants.push({ accountId: A, role: 'future-role' });
  assert.equal(access({ principal, operation: 'logpushJobs.delete' }).state, 'UNKNOWN');
});
test('DNS edits and worker deployment are outside the executable allowlist', () => {
  for (const operation of ['dns.update', 'workers.deploy', 'sql.execute', 'admin.*']) assert.equal(access({ principal: fixture.profiles.observabilityWrite, operation }).state, 'BLOCKED');
});
test('parallel A/B requests keep their own credentials, headers, body and partitions', async () => {
  const seen = []; let release;
  const barrier = new Promise(resolve => { release = resolve; });
  const transport = async request => {
    seen.push(request); if (seen.length === 2) release(); await barrier;
    const account = request.url.includes(`/accounts/${A}/`) ? 'a' : 'b';
    assert.equal(request.headers.Authorization, `Bearer fixture-private-${account}`);
    assert.equal(Object.isFrozen(request.headers), true);
    return { status: 200, json: { data: [{ status: 200, requests: account === 'a' ? 1 : 2 }], rows: 1 } };
  };
  const left = createSqlCollector({ principal: fixture.profiles.accountA, token: 'fixture-private-a', transport });
  const right = createSqlCollector({ principal: fixture.profiles.accountB, token: 'fixture-private-b', transport });
  const reports = await Promise.all([left.collect(query()), right.collect(query({ context: { envAccountId: B, configuredAccountId: A } }))]);
  assert.deepEqual(reports.map(row => row.accountId), [A, B]); assert.ok(reports.every(row => row.state === 'DATA'));
  assert.notEqual(seen[0].headers, seen[1].headers); assert.notEqual(reports[0].cacheKey, reports[1].cacheKey);
  assert.doesNotMatch(JSON.stringify(reports), /fixture-private|Authorization/);
});
test('credential inventory is copied and cannot be changed by later callers', async () => {
  const principal = copy(fixture.profiles.accountA);
  const collector = createSqlCollector({ principal, token: 'fixture-private', transport: async () => ({ status: 200, json: { data: [], rows: 0 } }) });
  principal.grants[0].accountId = B;
  assert.equal((await collector.collect(query())).state, 'EMPTY');
  assert.equal((await collector.collect(query({ context: { envAccountId: B } }))).state, 'BLOCKED');
});
test('partition changes for profile, credential revision, scope, query and window', () => {
  const baseline = plan().cacheKey;
  const principal = copy(fixture.profiles.accountA);
  const keys = [baseline, plan({ flags: { scopeZone: Z1 } }).cacheKey, plan({ queryId: 'http-total-count-v1' }).cacheKey,
    plan({ window: { ...fixture.baseQuery.window, end: '2026-12-21T02:00:00Z' } }).cacheKey];
  principal.profile = 'fixture-other-profile'; keys.push(plan({}, principal).cacheKey);
  principal.revision = 'fixture-r2'; keys.push(plan({}, principal).cacheKey);
  assert.equal(new Set(keys).size, keys.length);
  assert.equal(plan({ flags: { scopeAccount: A } }).cacheKey, baseline);
  assert.notEqual(prepareSqlRequest({ ...datasets({ includeAttributes: true }), datasetName: 'events.httpRequests' }, fixture.profiles.accountA).cacheKey, prepareSqlRequest(datasets({}), fixture.profiles.accountA).cacheKey);
});
test('transport errors and provider error bodies cannot echo credentials', async () => {
  const token = 'fixture-private-do-not-report'; let calls = 0;
  const collector = createSqlCollector({ principal: fixture.profiles.accountA, token, transport: async () => { calls++; throw new Error(`Authorization: Bearer ${token}`); } });
  const report = await collector.collect(query());
  assert.equal(report.state, 'TRANSPORT_ERROR'); assert.equal(report.rows, null); assert.equal(calls, 1);
  assert.doesNotMatch(JSON.stringify(report), /fixture-private|Authorization/);
  const rejected = createSqlCollector({ principal: fixture.profiles.accountA, token, transport: async () => ({ status: 403, json: { message: token, data: [], rows: 0 } }) });
  assert.doesNotMatch(JSON.stringify(await rejected.collect(query())), /fixture-private/);
});
test('no default network, malformed credentials or implicit global credential source', () => {
  assert.throws(() => createSqlCollector({ principal: fixture.profiles.accountA, token: 'fixture' }), /Invalid isolated/);
  assert.throws(() => createSqlCollector({ principal: fixture.profiles.accountA, token: 'fixture\nheader', transport: async () => ({}) }), /Invalid isolated/);
});
for (const [status, state] of [[401, 'ACCESS_DENIED'], [422, 'QUERY_REJECTED'], [429, 'RATE_LIMITED'], [500, 'HTTP_ERROR'], [302, 'HTTP_ERROR']]) test(`HTTP ${status} is not empty success or a retry in another account`, async () => {
  let calls = 0;
  const collector = createSqlCollector({ principal: fixture.profiles.accountA, token: 'fixture', transport: async () => { calls++; return { status, json: { data: [], rows: 0 } }; } });
  const report = await collector.collect(query()); assert.equal(report.state, state); assert.equal(report.rows, null); assert.equal(calls, 1);
});
test('truncated rows, missing data and non-finite counts stay invalid', async () => {
  for (const json of [{ rows: 0 }, { data: [], rows: 1 }, { data: [{ status: 200, requests: null }], rows: 1 }, { data: [{ status: 200, requests: -1 }], rows: 1 }]) {
    const collector = createSqlCollector({ principal: fixture.profiles.accountA, token: 'fixture', transport: async () => ({ status: 200, json }) });
    assert.equal((await collector.collect(query())).state, 'INVALID_RESPONSE');
  }
});
test('weighted fractional COUNT and a valid zero aggregate are data, not missing rows', async () => {
  for (const requests of [0, 1.5]) {
    const collector = createSqlCollector({ principal: fixture.profiles.accountA, token: 'fixture', transport: async () => ({ status: 200, json: { data: [{ requests }], rows: 1 } }) });
    const report = await collector.collect(query({ queryId: 'http-total-count-v1' }));
    assert.equal(report.state, 'DATA'); assert.equal(report.rows, 1);
  }
});
test('introspection reports schema count without exposing raw metadata', async () => {
  const collector = createSqlCollector({ principal: fixture.profiles.accountA, token: 'fixture', transport: async () => ({ status: 200, json: { datasets: [{ name: 'events.httpRequests', description: 'fixture-private-description' }] } }) });
  const result = await collector.collect(datasets({})); assert.equal(result.datasetCount, 1); assert.equal(result.state, 'DATA');
  assert.doesNotMatch(JSON.stringify(result), /fixture-private-description/);
});
test('CLI executes the local corpus without network or environment credentials', () => {
  const run = spawnSync(process.execPath, [cli, fixturePath], { encoding: 'utf8', env: { ...process.env, CLOUDFLARE_API_TOKEN: 'fixture-env-never-read' } });
  assert.equal(run.status, 0, run.stderr); const report = JSON.parse(run.stdout);
  assert.equal(report.sql.length, fixture.sqlCases.length); assert.equal(report.permissions.length, fixture.permissionCases.length);
  assert.deepEqual(report.sql.map(row => row.state), fixture.sqlCases.map(row => row.expectedState));
  assert.equal(report.warp.transport, 'AVAILABLE'); assert.equal(report.warp.conditionalAccess, 'DENIED');
  assert.equal(report.providerQualification, 'NOT_RUN'); assert.doesNotMatch(run.stdout + run.stderr, /fixture-env-never-read|offline-fixture-/);
});
test('CLI rejects malformed and oversized input without echoing its contents', () => {
  const directory = mkdtempSync(join(tmpdir(), 'cf-sql-fixture-')); const path = join(directory, 'input.json');
  try {
    for (const input of ['{"fixture-private-secret":', 'x'.repeat(4_194_305)]) {
      writeFileSync(path, input);
      const run = spawnSync(process.execPath, [cli, path], { encoding: 'utf8' });
      assert.equal(run.status, 1);
      assert.equal(run.stdout, '');
      assert.match(run.stderr, /^Expected one offline synthetic SQL\/Observability JSON file/);
      assert.doesNotMatch(run.stderr, /MODULE_NOT_FOUND|fixture-private-secret|xxxxxx/);
    }
  } finally { rmSync(directory, { recursive: true, force: true }); }
});
