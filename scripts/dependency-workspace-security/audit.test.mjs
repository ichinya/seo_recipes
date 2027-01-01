import { strict as assert } from 'node:assert'
import { mkdtemp, readdir, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { Worker } from 'node:worker_threads'
import { checkManifest, classify, inventory, manifestDeclarations, reviewWorkspace, snapshot } from './audit.mjs'

test('Vite+ advisories have different lower bounds', () => {
  for (const [version, affected] of [
    ['0.0.9', []], ['0.1.0', [162118]], ['0.2.1', [162118]],
    ['0.2.2', [162118, 162119]], ['1.1.9', [162118, 162119]],
    ['1.2.0', [162118, 162119, 162180]], ['1.11.0', [162118, 162119, 162180]],
    ['1.11.1', [162118]], ['1.11.10', [162118]], ['1.12.0', []],
  ]) {
    const rows = classify('vite-plus', version)
    assert.deepEqual(rows.filter(c => c.status === 'AFFECTED').map(c => c.cve),
      affected.map(id => 'CVE-2026-' + id), version)
  }
  assert.deepEqual(classify('vite', '8.4.6'), [])
})

test('npm tar inventory distinguishes unrelated names and prereleases', () => {
  for (const [version, status] of [
    ['7.5.0', 'BELOW_RANGE'], ['8.0.0', 'AFFECTED'], ['8.1.4', 'AFFECTED'],
    ['8.1.5', 'AT_OR_ABOVE_FIX'], ['8.1.10', 'AT_OR_ABOVE_FIX'],
    ['8.1.5-rc.1', 'UNKNOWN'], [null, 'UNKNOWN'], ['^8.1.5', 'UNKNOWN'],
  ]) assert.deepEqual(classify('tar', version), [{ cve: 'CVE-2026-162048', status }])
  assert.deepEqual(classify('tar-stream', '8.0.0'), [])
})

test('nested and aliased installs retain separate locations', () => {
  const rows = inventory({ lockfileVersion: 3, packages: {
    '': { name: 'project' },
    'node_modules/tar': { version: '8.1.5' },
    'node_modules/lib/node_modules/tar': { version: '8.1.4' },
    'node_modules/alias': { name: 'vite-plus', version: '1.11.0' },
  } })
  assert.deepEqual(rows.map(r => r.checks[0].status), ['AT_OR_ABOVE_FIX', 'AFFECTED', 'AFFECTED'])
  assert.equal(new Set(rows.map(r => r.location)).size, 3)
  for (const lock of [{}, { lockfileVersion: 1 }, { lockfileVersion: 3, packages: {} }]) {
    assert.throws(() => inventory(lock), /incomplete npm lock/)
  }
})

test('manifest aliases match exact package names with or without a version', () => {
  const result = manifestDeclarations({
    dependencies: { archive: 'npm:tar', unrelated: 'npm:tar-stream@3', vite: '^8' },
    devDependencies: { cli: 'npm:vite-plus', similar: 'npm:vite-plus-extra' },
    peerDependencies: { pinned: 'npm:tar@8.1.5', scoped: 'npm:@other/tar' },
    optionalDependencies: { ranged: 'npm:vite-plus@^1.11.1', tar: '8.1.5' },
  })
  assert.deepEqual(result, [
    { section: 'dependencies', name: 'archive' },
    { section: 'devDependencies', name: 'cli' },
    { section: 'peerDependencies', name: 'pinned' },
    { section: 'optionalDependencies', name: 'ranged' },
    { section: 'optionalDependencies', name: 'tar' },
  ])
})

test('a patched global CLI does not grant trust to a workspace', () => {
  const reviewed = {
    globalVp: '1.12.0', npmEnvironment: 'external-allowlist',
    configScope: 'per-project', cacheScope: 'per-project', trustedRevision: true, pnp: 'absent',
    registry: 'approved-external', manager: 'independently-pinned', isolated: true,
  }
  assert.deepEqual(reviewWorkspace(reviewed), [])
  assert.deepEqual(reviewWorkspace({ ...reviewed, pnp: 'reviewed-in-project' }), [])
  for (const [key, value, reason] of [
    ['globalVp', '1.11.1', 'VP'], ['globalVp', '1.12.0-rc.1', 'VP'],
    ['npmEnvironment', 'inherited', 'ENVIRONMENT'], ['npmEnvironment', undefined, 'ENVIRONMENT'],
    ['configScope', 'shared', 'CONFIG'], ['cacheScope', 'another-project', 'CACHE'],
    ['manager', undefined, 'MANAGER'], ['registry', 'unknown', 'REGISTRY'],
    ['globalVp', '1.11.0', 'VP'], ['globalVp', undefined, 'VP'],
    ['trustedRevision', false, 'REVISION'], ['pnp', 'ancestor', 'PNP'],
    ['pnp', 'unreviewed', 'PNP'], ['registry', 'project', 'REGISTRY'],
    ['manager', 'project-only-integrity', 'MANAGER'], ['isolated', false, 'ISOLATION'],
  ]) assert.deepEqual(reviewWorkspace({ ...reviewed, [key]: value }), [reason])
  assert.equal(reviewWorkspace({}).length, 9)
})

test('glob versions are evaluated at every location, regardless of a root override', () => {
  const rows = inventory({ lockfileVersion: 3, packages: {
    '': { name: 'site' },
    'node_modules/glob': { version: '15.0.17' },
    'node_modules/lib/node_modules/glob': { version: '10.4.0' },
    'node_modules/list': { name: 'glob', version: '15.0.4' },
    'node_modules/glob-parent': { version: '10.4.0' },
  } })
  assert.deepEqual(rows.map(row => row.checks[0].status), ['AT_OR_ABOVE_FIX', 'AFFECTED', 'AFFECTED'])
  for (const [v, status] of [['10.3.99', 'BELOW_RANGE'], ['15.0.5', 'AT_OR_ABOVE_FIX'],
    ['15.0.5-beta', 'UNKNOWN']]) {
    assert.deepEqual(classify('glob', v).find(c => c.cve === 'CVE-2026-162270'),
      { cve: 'CVE-2026-162270', status })
  }
  assert.deepEqual(manifestDeclarations({ dependencies: {
    glob: '^15', list: 'npm:glob@10', other: 'npm:glob-parent',
  } }).map(r => r.name), ['glob', 'list'])
})

test('new glob exclusion advisory has independent lower and fixed bounds', () => {
  for (const [version, affected] of [
    ['9.1.9', []], ['9.2.0', [162268]], ['10.3.99', [162268]],
    ['10.4.0', [162270, 162268]], ['15.0.4', [162270, 162268]],
    ['15.0.5', [162268]], ['15.0.13', [162268]], ['15.0.14', []], ['15.0.20', []],
  ]) assert.deepEqual(classify('glob', version).filter(c => c.status === 'AFFECTED').map(c => c.cve),
    affected.map(id => 'CVE-2026-' + id), version)
})

test('minimatch and its scoped engine have distinct ranges and aliases', () => {
  for (const [name, before, first, last, fixed] of [
    ['minimatch', '10.99.99', '11.0.0', '11.0.22', '11.0.23'],
    ['@isaacs/nonrecursive-glob-match', '1.0.0', '1.0.1', '1.1.10', '1.1.11'],
  ]) {
    for (const [version, status] of [[before, 'BELOW_RANGE'], [first, 'AFFECTED'],
      [last, 'AFFECTED'], [fixed, 'AT_OR_ABOVE_FIX'], [fixed + '-rc.1', 'UNKNOWN'],
      [undefined, 'UNKNOWN'], ['npm:' + name + '@' + fixed, 'UNKNOWN']]) {
      assert.deepEqual(classify(name, version), [{ cve: 'CVE-2026-162208', status }])
    }
  }
  assert.deepEqual(classify('nonrecursive-glob-match', '1.1.10'), [])
  const rows = inventory({ lockfileVersion: 3, packages: {
    '': { name: 'site' },
    'node_modules/minimatch': { version: '11.0.31' },
    'node_modules/filelist/node_modules/minimatch': { version: '5.1.9' },
    'node_modules/cache-engine': { name: '@isaacs/nonrecursive-glob-match', version: '1.1.10' },
    'node_modules/unknown': { name: 'minimatch' },
  } })
  assert.deepEqual(rows.map(r => r.checks[0].status),
    ['AT_OR_ABOVE_FIX', 'BELOW_RANGE', 'AFFECTED', 'UNKNOWN'])
  assert.deepEqual(manifestDeclarations({ dependencies: {
    match: 'npm:minimatch@11.0.22', engine: 'npm:@isaacs/nonrecursive-glob-match@1.1.10',
    unversioned: 'npm:@isaacs/nonrecursive-glob-match', websocket: 'npm:ws',
    similar: 'npm:@isaacs/nonrecursive-glob-match-extra', unscoped: 'npm:nonrecursive-glob-match',
  } }).map(r => r.name), ['match', 'engine', 'unversioned', 'websocket'])
})

test('ws fixes are checked in every supported branch, not against one global minimum', () => {
  for (const [first, last, fixed, later] of [
    ['2.0.0', '5.2.9', '5.2.10', '5.3.0'],
    ['6.0.0', '6.2.8', '6.2.9', '6.3.0'],
    ['7.0.0', '7.5.15', '7.5.16', '7.6.0'],
    ['8.0.0', '8.23.3', '8.23.4', '8.24.0'],
  ]) {
    for (const [version, status] of [[first, 'AFFECTED'], [last, 'AFFECTED'],
      [fixed, 'AT_OR_ABOVE_FIX'], [later, 'AT_OR_ABOVE_FIX']]) {
      assert.deepEqual(classify('ws', version), [{ cve: 'CVE-2026-162250', status }], version)
    }
  }
  for (const version of ['8.23.4-rc.1', '^8.23.4', null, 'latest']) {
    assert.deepEqual(classify('ws', version), [{ cve: 'CVE-2026-162250', status: 'UNKNOWN' }])
  }
  assert.deepEqual(classify('ws', '1.9.9'), [{ cve: 'CVE-2026-162250', status: 'BELOW_RANGE' }])
  const rows = inventory({ lockfileVersion: 2, packages: {
    '': {}, 'node_modules/ws': { version: '8.23.4' },
    'node_modules/lib/node_modules/ws': { version: '7.5.15' },
    'node_modules/socket': { name: 'ws', version: '6.2.9' },
  } })
  assert.deepEqual(rows.map(r => r.checks[0].status), ['AT_OR_ABOVE_FIX', 'AFFECTED', 'AT_OR_ABOVE_FIX'])
})

test('literal output set catches missing siblings, extra children and duplicates', () => {
  const required = ['assets[old]', 'assets/about.html', 'sitemap.xml']
  assert.deepEqual(checkManifest(required, [...required].reverse()), {
    missing: [], unexpected: [], repeated: [],
  })
  assert.deepEqual(checkManifest(required, ['assets[old]', 'assets[old]/draft.html',
    'sitemap.xml', 'sitemap.xml']), {
    missing: ['assets/about.html'], unexpected: ['assets[old]/draft.html'], repeated: ['sitemap.xml'],
  })
  assert.deepEqual(checkManifest(required, []).missing, [...required].sort())
  for (const paths of [[], ['x', 'x'], ['../x'], [null], null]) {
    assert.throws(() => checkManifest(paths, required), /Invalid/)
  }
})

test('repository snapshot does not authorize global vp or a checkout', () => {
  const report = snapshot()
  assert.equal(report.manifests.length, 5)
  assert.equal(report.locks.length, 3)
  assert.equal(report.globalVp, 'UNKNOWN')
  assert.equal(report.workspaceTrust, 'NOT_EVALUATED')
  for (const manifest of report.manifests) assert.deepEqual(manifest.declarations, [], manifest.path)
  for (const { path, rows } of report.locks) {
    for (const row of rows) {
      for (const c of row.checks) assert.ok(!['AFFECTED', 'UNKNOWN'].includes(c.status), path + ' ' + c.cve)
    }
  }
})

test('read and decode failures close streams, discard staging and allow a fresh job', { timeout: 15000 }, async t => {
  const root = await mkdtemp(join(tmpdir(), 'seo-stream-'))
  let worker
  t.after(async () => {
    await worker?.terminate()
    await rm(root, { force: true, recursive: true })
  })
  worker = new Worker(new URL('./stream-worker.mjs', import.meta.url), {
    workerData: { root }, env: {}, execArgv: [],
  })
  const reports = []
  worker.on('message', row => reports.push(row))
  const exit = await new Promise((resolve, reject) => {
    worker.once('error', reject)
    worker.once('exit', resolve)
  })
  assert.equal(exit, 0)
  assert.deepEqual(reports, ['REJECTED', 'REJECTED', 'COMPLETE'].map(outcome => ({
    outcome, closed: true, remaining: 0,
  })))
  assert.deepEqual(await readdir(root), [])
})
