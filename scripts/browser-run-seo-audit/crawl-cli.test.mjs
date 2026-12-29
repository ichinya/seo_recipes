import assert from 'node:assert/strict';
import { mkdtempSync, writeFileSync, readFileSync, existsSync, statSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { spawnSync } from 'node:child_process';
import test from 'node:test';

const config = JSON.parse(readFileSync(new URL('./crawl.config.example.json', import.meta.url), 'utf8'));
const fixture = JSON.parse(readFileSync(new URL('./crawl-2026-12-20.json', import.meta.url), 'utf8'));
const cli = fileURLToPath(new URL('./crawl-cli.mjs', import.meta.url));

function harness(t, mode = 'success') {
  const dir = mkdtempSync(join(tmpdir(), 'seo-crawl-cli-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const paths = Object.fromEntries(['config', 'state', 'calls', 'fixture', 'preload'].map(key => [key, join(dir, `${key}.${key === 'preload' ? 'mjs' : 'json'}`)]));
  writeFileSync(paths.config, JSON.stringify(config), { mode: 0o600 });
  writeFileSync(paths.fixture, JSON.stringify(fixture), { mode: 0o600 });
  // All child-process network calls are replaced before importing the real CLI.
  writeFileSync(paths.preload, `
    import { readFileSync, appendFileSync } from 'node:fs';
    const fixture = JSON.parse(readFileSync(process.env.SEO_TEST_FIXTURE, 'utf8'));
    globalThis.fetch = async (url, options) => {
      if (new URL(url).origin !== 'https://api.cloudflare.com') throw new Error('Unexpected origin');
      const state = JSON.parse(readFileSync(process.env.SEO_TEST_STATE, 'utf8'));
      appendFileSync(process.env.SEO_TEST_CALLS, JSON.stringify({ method: options.method, state: state.state, jobId: state.jobId }) + '\\n');
      if (options.method === 'POST') {
        if (state.state !== 'submission_started' || state.jobId !== null) throw new Error('No pre-submit checkpoint');
        if (process.env.SEO_TEST_MODE === 'ambiguous') throw new Error('fixture ambiguous transport');
        return Response.json({ success: true, result: fixture.jobId });
      }
      if (state.jobId !== fixture.jobId) throw new Error('Job not durably checkpointed');
      if (options.method === 'GET') return Response.json({ success: true, result: fixture.result });
      if (options.method === 'DELETE') return Response.json({ success: true });
      throw new Error('Unexpected method');
    };
  `, { mode: 0o600 });
  const run = command => spawnSync(process.execPath, ['--import', pathToFileURL(paths.preload).href, cli, command, paths.config, ...(command === 'plan' ? [] : [paths.state])], {
    encoding: 'utf8', timeout: 10_000,
    env: { SEO_CRAWL_ACCOUNT_ID: '00000000000000000000000000000000', SEO_CRAWL_API_TOKEN: 'fixture-not-a-credential',
      SEO_TEST_STATE: paths.state, SEO_TEST_CALLS: paths.calls, SEO_TEST_FIXTURE: paths.fixture, SEO_TEST_MODE: mode }
  });
  const calls = () => existsSync(paths.calls) ? readFileSync(paths.calls, 'utf8').trim().split('\n').map(line => JSON.parse(line)) : [];
  const state = () => JSON.parse(readFileSync(paths.state, 'utf8'));
  return { paths, run, calls, state };
}

test('real CLI plan does not create state or call API', t => {
  const h = harness(t);
  const result = h.run('plan');
  assert.equal(result.status, 0, result.stderr);
  assert.equal(JSON.parse(result.stdout).operation, 'plan_only');
  assert.equal(existsSync(h.paths.state), false);
  assert.deepEqual(h.calls(), []);
});
function assertPrivateCheckpoint(path) {
  if (process.platform !== 'win32') {
    assert.equal(statSync(path).mode & 0o777, 0o600);
    return;
  }
  // Windows inherits the directory ACL. File mode bits cannot express who can read the job.
  const script = `
    $ErrorActionPreference = 'Stop'
    $acl = [System.IO.File]::GetAccessControl($env:SEO_TEST_CHECKPOINT)
    $rules = $acl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier])
    $broadGroups = 'S-1-1-0','S-1-5-11','S-1-5-32-545','S-1-5-32-546'
    foreach ($rule in $rules) {
      if ($rule.AccessControlType -eq 'Allow' -and $rule.IdentityReference.Value -in $broadGroups -and
          ($rule.FileSystemRights -band [System.Security.AccessControl.FileSystemRights]::ReadData)) {
        throw 'Checkpoint grants broad read access'
      }
    }
  `;
  const shell = join(process.env.SystemRoot, 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe');
  const result = spawnSync(shell, ['-NoProfile', '-NonInteractive', '-Command', script], {
    env: { ...process.env, SEO_TEST_CHECKPOINT: path }, encoding: 'utf8', windowsHide: true, timeout: 15_000
  });
  assert.equal(result.status, 0, result.error?.message ?? result.stderr);
}
test('real CLI checkpoints before POST and GET and stores private complete state', t => {
  const h = harness(t);
  const result = h.run('start');
  assert.equal(result.status, 0, result.stderr);
  assert.deepEqual(h.calls().map(call => call.method), ['POST', 'GET', 'GET']);
  assert.equal(h.calls()[0].state, 'submission_started');
  assert.ok(h.calls().slice(1).every(call => call.jobId === fixture.jobId));
  assert.equal(h.state().lastRun.coverage, 'COMPLETE');
  assertPrivateCheckpoint(h.paths.state);
  assert.ok(!readFileSync(h.paths.state, 'utf8').includes('fixture-not-a-credential'));
});
test('real CLI rejects duplicate start before a second POST', t => {
  const h = harness(t);
  assert.equal(h.run('start').status, 0);
  assert.equal(h.run('start').status, 1);
  assert.equal(h.calls().filter(call => call.method === 'POST').length, 1);
});
test('real CLI resume reads only the stored job', t => {
  const h = harness(t);
  assert.equal(h.run('start').status, 0);
  const previous = h.calls().length;
  assert.equal(h.run('resume').status, 0);
  assert.ok(h.calls().slice(previous).every(call => call.method === 'GET' && call.jobId === fixture.jobId));
});
test('real CLI ambiguous submission remains unrepeated and cannot resume without job ID', t => {
  const h = harness(t, 'ambiguous');
  assert.equal(h.run('start').status, 2);
  assert.equal(h.state().state, 'submission_unknown');
  assert.equal(h.run('resume').status, 1);
  assert.equal(h.run('start').status, 1);
  assert.deepEqual(h.calls().map(call => call.method), ['POST']);
});
test('real CLI cancellation remains a request until a later resume', t => {
  const h = harness(t);
  assert.equal(h.run('start').status, 0);
  const previous = h.calls().length;
  assert.equal(h.run('cancel').status, 2);
  assert.deepEqual(h.calls().slice(previous).map(call => call.method), ['DELETE']);
  assert.equal(h.state().state, 'cancel_requested');
  assert.equal(h.state().jobId, fixture.jobId);
});
