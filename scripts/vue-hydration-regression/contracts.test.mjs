import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { qualify } from './contracts.mjs';

const fixtures = JSON.parse(readFileSync(new URL('./fixtures.json', import.meta.url), 'utf8'));
const evidence = (scenario = 'input-before-hydration') => ({
  ...structuredClone(fixtures.baseline), scenario,
  observation: structuredClone(fixtures.scenarios.find(row => row.id === scenario).observation),
});

test('fixture collection is explicitly synthetic and live qualification is NOTRUN', () => {
  assert.equal(fixtures.kind, 'synthetic-contract-fixtures');
  assert.equal(fixtures.qualification, 'NOTRUN');
  assert.equal(new Set(fixtures.profiles.map(row => row.id)).size, 6);
  for (const profile of fixtures.profiles) assert.equal(profile.qualification, 'NOTRUN');
});

test('only explicit profile and scenario names can qualify', () => {
  for (const key of ['constructor', 'toString', '__proto__', ['input-before-hydration'], {}]) {
    assert.equal(qualify({ ...evidence(), scenario: key, observation: {} }), 'UNKNOWN');
    assert.equal(qualify({ ...evidence(), profile: key }), 'UNKNOWN');
  }
});

for (const scenario of fixtures.scenarios) {
  test(scenario.id + ': complete observations satisfy the contract', () => {
    assert.equal(qualify(evidence(scenario.id)), 'PASS');
  });
  test(scenario.id + ': one missing observation prevents PASS', () => {
    const item = evidence(scenario.id);
    delete item.observation[Object.keys(item.observation)[0]];
    assert.equal(qualify(item), 'UNKNOWN');
  });
}
for (const row of fixtures.negative_cases) {
  test(row.id, () => {
    const item = evidence(row.scenario);
    Object.assign(item.observation, row.changes);
    assert.equal(qualify(item), 'FAIL');
  });
}
for (const profile of fixtures.profiles) {
  test(profile.id + ': exact matching package versions', () => {
    const item = evidence();
    item.profile = profile.id;
    item.mode = 'vdom';
    for (const name of Object.keys(item.packages)) item.packages[name] = profile.vue;
    assert.equal(qualify(item), 'PASS');
  });
}

test('partial package upgrade is rejected', () => {
  const item = evidence(); item.packages['@vue/server-renderer'] = '3.6.0-rc.19';
  assert.equal(qualify(item), 'INVALID_PROFILE');
});
test('missing package evidence is unknown', () => {
  const item = evidence(); delete item.packages['@vue/compiler-sfc'];
  assert.equal(qualify(item), 'UNKNOWN');
});
test('missing lockfile evidence is unknown', () => {
  const item = evidence(); delete item.lockfile_id;
  assert.equal(qualify(item), 'UNKNOWN');
});
test('route not implemented is NOTRUN', () => {
  assert.equal(qualify({ ...evidence(), executed: false }), 'NOTRUN');
});
test('Vapor and interop in stable are not a successful runtime test', () => {
  for (const mode of ['vapor', 'vapor-to-vdom', 'vdom-to-vapor']) {
    assert.equal(qualify({ ...evidence(), profile: 'stable-candidate', mode }), 'N/A');
  }
});
test('missing hydration evidence is unknown', () => {
  assert.equal(qualify({ ...evidence(), hydrated: false }), 'UNKNOWN');
});
test('console warning absence does not replace DOM evidence', () => {
  const item = evidence(); delete item.after;
  assert.equal(qualify(item), 'UNKNOWN');
});
test('console mismatch fails even with matching snapshots', () => {
  assert.equal(qualify({ ...evidence(), errors: ['hydration mismatch'] }), 'FAIL');
});
test('canonical changed by hydration fails', () => {
  const item = evidence(); item.after.canonical = 'https://other.example.test/';
  assert.equal(qualify(item), 'FAIL');
});
test('consistently wrong canonical is still wrong', () => {
  const item = evidence(); item.before.canonical = item.after.canonical = 'https://other.example.test/';
  assert.equal(qualify(item), 'FAIL');
});
test('missing SEO evidence is unknown', () => {
  const item = evidence(); delete item.before.robots;
  assert.equal(qualify(item), 'UNKNOWN');
});
test('identical soft 404 is not a valid fixture response', () => {
  const item = evidence(); item.before.status = item.after.status = 404;
  assert.equal(qualify(item), 'FAIL');
});
test('duplicate IDs fail even if present before hydration', () => {
  const item = evidence(); item.before.duplicate_ids = item.after.duplicate_ids = ['duplicate'];
  assert.equal(qualify(item), 'FAIL');
});
test('unsupported profile cannot infer success', () => {
  assert.equal(qualify({ ...evidence(), profile: 'future' }), 'UNKNOWN');
  assert.equal(qualify(null), 'UNKNOWN');
});
