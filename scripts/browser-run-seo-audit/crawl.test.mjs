import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { prepareCrawl, createCrawlClient, collectCrawl, retryAfterMs } from './crawl.mjs';

const config = JSON.parse(readFileSync(new URL('./crawl.config.example.json', import.meta.url), 'utf8'));
const fixture = JSON.parse(readFileSync(new URL('./crawl-2026-12-20.json', import.meta.url), 'utf8'));
const plan = prepareCrawl(config);
globalThis.fetch = () => { throw new Error('Uninjected network request forbidden'); };
const fixedNow = Date.parse('2026-12-20T00:00:00Z');

function api(sequence) {
  const calls = [];
  const client = createCrawlClient({ accountId: '00000000000000000000000000000000', apiToken: 'fixture-not-a-credential', now: () => fixedNow,
    fetchImpl: async (url, options) => {
      calls.push({ url, options });
      const step = sequence.shift();
      if (step instanceof Error) throw step;
      if (step instanceof Response) return step;
      assert.notEqual(step, undefined, 'unexpected extra API request');
      return Response.json({ success: true, result: step });
    },
  });
  return { client, calls };
}
function completed(mutate = () => {}) {
  const result = structuredClone(fixture.result);
  mutate(result);
  return result;
}
async function collectWith(result, options = {}) {
  const mock = api([{ id: fixture.jobId, status: result.status }, result]);
  const report = await collectCrawl(mock.client, options.plan ?? plan, fixture.jobId, { now: () => fixedNow, sleep: async () => {} });
  return { report, ...mock };
}

test('owned crawl request preserves search intent and bounded scope', () => {
  assert.equal(plan.request.ownedZoneCrawl, true);
  assert.deepEqual(plan.request.crawlPurposes, ['search']);
  assert.equal(plan.request.contentUse, 'reference');
  assert.deepEqual(plan.request.options, { includeExternalLinks: false, includeSubdomains: false });
  assert.equal(plan.request.limit, 10);
  assert.equal(plan.request.formats.includes('json'), false);
  assert.equal(Object.hasOwn(plan.request, 'concurrency'), false);
  assert.equal(Object.hasOwn(plan.request, 'userAgent'), false);
});
test('standard baseline uses explicit false without changing other request fields', () => {
  const standard = prepareCrawl({ ...config, ownedZoneCrawl: false });
  assert.deepEqual({ ...standard.request, ownedZoneCrawl: true }, plan.request);
});
for (const [name, change] of [
  ['foreign start', { url: 'https://foreign.example/' }],
  ['query input', { url: 'https://site.example/?private=fixture' }],
  ['fragment input', { url: 'https://site.example/#fixture' }],
  ['IP origin', { approvedOrigin: 'https://127.0.0.1', url: 'https://127.0.0.1/' }],
  ['string boolean', { ownedZoneCrawl: 'true' }],
  ['unknown concurrency override', { concurrency: 10 }],
  ['private cookies', { cookies: [] }],
  ['page limit beyond local pilot', { limit: 101 }],
  ['too many result pages', { maxResultPages: 21 }],
  ['zero polling delay', { pollIntervalMs: 0 }],
]) test(`invalid plan rejected before network: ${name}`, () => assert.throws(() => prepareCrawl({ ...config, ...change })));

test('one POST uses fixed account API and sends owned flag; no origin request', async () => {
  const mock = api([fixture.jobId]);
  assert.deepEqual(await mock.client.start(plan), { state: 'created', jobId: fixture.jobId });
  assert.equal(mock.calls.length, 1);
  const { url, options } = mock.calls[0];
  assert.equal(url, 'https://api.cloudflare.com/client/v4/accounts/00000000000000000000000000000000/browser-run/crawl');
  assert.equal(options.method, 'POST');
  assert.equal(options.redirect, 'error');
  assert.deepEqual(JSON.parse(options.body), plan.request);
});
test('foreign ownership400 is rejected without resubmitting standard mode', async () => {
  const mock = api([new Response('provider private diagnostic', { status: 400 })]);
  const result = await mock.client.start(plan);
  assert.equal(result.state, 'rejected');
  assert.equal(mock.calls.length, 1);
  assert.ok(!JSON.stringify(result).includes('private'));
});
for (const [status, seconds] of [[429, '30'], [503, '3600']]) test(`POST${status} preserves Retry-After and never silently retries`, async () => {
  const mock = api([new Response('private response', { status, headers: { 'Retry-After': seconds } })]);
  const result = await mock.client.start(plan);
  assert.equal(result.state, 'submission_unknown');
  assert.equal(result.retryAfterMs, Number(seconds) * 1000);
  assert.equal(mock.calls.length, 1);
});
test('POST transport ambiguity never creates a second job', async () => {
  const mock = api([new Error('secret-url=DO_NOT_COPY')]);
  const result = await mock.client.start(plan);
  assert.equal(result.state, 'submission_unknown');
  assert.equal(mock.calls.length, 1);
  assert.ok(!JSON.stringify(result).includes('DO_NOT_COPY'));
});
test('invalid success envelope or oversized response is not a known job', async () => {
  for (const response of [Response.json({ result: fixture.jobId }), new Response('x'.repeat(2048), { status: 200 })]) {
    const mock = api([response]);
    const result = await mock.client.start({ ...plan, limits: { ...plan.limits, maxResponseBytes: 1024 } });
    assert.equal(result.state, 'submission_unknown');
  }
});
test('HTTP-date Retry-After parses without replacing missing/invalid with zero', () => {
  assert.equal(retryAfterMs('Sun, 20 Dec 2026 00:01:00 GMT', fixedNow), 60000);
  assert.equal(retryAfterMs('0', fixedNow), 0);
  assert.equal(retryAfterMs(null, fixedNow), null);
  assert.equal(retryAfterMs('not-a-time', fixedNow), null);
});

test('collect existing job reads all records and never POSTs or returns HTML', async () => {
  const { report, calls } = await collectWith(completed());
  assert.equal(report.state, 'collected');
  assert.equal(report.coverage, 'COMPLETE');
  assert.equal(report.remoteMayBeRunning, false);
  assert.equal(report.records.length, 2);
  assert.equal(report.browserSecondsUsed, 4.5);
  assert.equal(report.seoVerdict, 'NOT_EVALUATED');
  assert.ok(calls.every(call => call.options.method === 'GET'));
  assert.ok(!calls.some(call => new URL(call.url).searchParams.has('status')));
  assert.ok(!JSON.stringify(report).includes('fixture-public-content'));
});
test('all pages are read once and raw query data are redacted', async () => {
  const first = completed(x => { x.records = x.records.slice(0, 1); x.cursor = 'next&cursor'; });
  const second = completed(x => {
    x.records = x.records.slice(1);
    x.records[0].url += '?key=DO_NOT_COPY';
    x.records[0].metadata.url += '#DO_NOT_COPY';
  });
  const mock = api([{ id: fixture.jobId, status: 'completed' }, first, second]);
  const report = await collectCrawl(mock.client, plan, fixture.jobId, { now: () => fixedNow });
  assert.equal(report.coverage, 'COMPLETE');
  assert.equal(report.records.length, 2);
  assert.equal(new URL(mock.calls[2].url).searchParams.get('cursor'), 'next&cursor');
  assert.ok(!JSON.stringify(report).includes('DO_NOT_COPY'));
});
for (const [name, mutate, reason] of [
  ['missing cursor and fewer records', x => { x.total = 3; }, 'record_count_mismatch'],
  ['duplicate original URLs', x => { x.records[1] = structuredClone(x.records[0]); }, 'duplicate_record_url'],
  ['invalid record', x => { x.records[0].url = 'javascript:alert(1)'; }, 'invalid_record'],
  ['unknown counts', x => { delete x.finished; }, 'job_counts_unknown'],
  ['wrong job identity', x => { x.id = 'foreign-job'; }, 'job_changed_or_invalid_records'],
]) test(`incomplete result: ${name}`, async () => {
  const { report } = await collectWith(completed(mutate));
  assert.equal(report.coverage, 'PARTIAL');
  assert.ok(report.issues.includes(reason), JSON.stringify(report));
});
test('cursor loop terminates with partial coverage', async () => {
  const first = completed(x => { x.records = x.records.slice(0, 1); x.cursor = 1; });
  const second = completed(x => { x.records = x.records.slice(1); x.cursor = 1; });
  const mock = api([{ id: fixture.jobId, status: 'completed' }, first, second]);
  const report = await collectCrawl(mock.client, plan, fixture.jobId, { now: () => fixedNow });
  assert.ok(report.issues.includes('cursor_loop'));
  assert.equal(report.coverage, 'PARTIAL');
});
for (const sample of fixture.skippedCountCases) test(`skipped counters: ${sample.case}`, async () => {
  const { report } = await collectWith(completed(result => {
    result.total = sample.total; result.finished = sample.finished; result.skipped = sample.skipped;
    if (sample.includeSkippedRecord) result.records.push({ url: 'https://site.example/excluded/', status: 'skipped' });
  }));
  assert.equal(report.coverage, sample.coverage);
  assert.equal(report.skipped, 1);
  if (!sample.includeSkippedRecord) assert.ok(report.issues.includes('record_count_mismatch'));
  assert.equal(report.seoVerdict, 'NOT_EVALUATED');
});
test('skipped counter must be known, valid and consistent with row states', async () => {
  for (const skipped of [undefined, -1, '0', 0.5, Number.MAX_SAFE_INTEGER]) {
    const { report } = await collectWith(completed(result => { result.skipped = skipped; }));
    assert.equal(report.coverage, 'PARTIAL');
    assert.ok(report.issues.includes('job_counts_unknown'));
  }
  const { report } = await collectWith(completed(result => { result.records[1].status = 'skipped'; }));
  assert.ok(report.issues.includes('skipped_count_mismatch'));
});
test('skipped counter changes between result pages invalidate coverage', async () => {
  const first = completed(result => { result.records = result.records.slice(0, 1); result.cursor = 1; });
  const second = completed(result => { result.records = result.records.slice(1); result.skipped = 1; });
  const mock = api([{ id: fixture.jobId, status: 'completed' }, first, second]);
  const report = await collectCrawl(mock.client, plan, fixture.jobId, { now: () => fixedNow });
  assert.equal(report.coverage, 'PARTIAL');
  assert.ok(report.issues.includes('job_counts_changed'));
});
for (const [outcome, state, status] of [['robots_disallowed', 'disallowed', null], ['crawl_purpose_disallowed', 'disallowed', null], ['content_use_disallowed', 'disallowed', null], ['timeout', 'errored', null], ['page_error', 'errored', 429], ['page_error', 'errored', 503]]) test(`URL outcome retained: ${outcome}/${status}`, async () => {
  const { report } = await collectWith(completed(x => {
    x.records[0] = { url: 'https://site.example/', status: state, outcome, metadata: { status } };
  }));
  assert.equal(report.records[0].state, state);
  assert.equal(report.records[0].outcome, outcome);
  assert.equal(report.records[0].httpStatus, status);
  if (state === 'errored') assert.equal(report.state, 'requires_review');
  assert.equal(report.seoVerdict, 'NOT_EVALUATED');
});
test('unknown outcome is preserved as unknown, not success', async () => {
  const { report } = await collectWith(completed(x => { delete x.records[0].outcome; }));
  assert.equal(report.state, 'requires_review');
  assert.equal(report.records[0].outcome, 'unknown');
});
test('other hostname remains outside approved origin without invented fast-crawl claim', async () => {
  const { report } = await collectWith(completed(x => { x.records[0].url = 'https://foreign.example/'; }));
  assert.equal(report.records[0].approvedOrigin, false);
  assert.equal(Object.hasOwn(report.records[0], 'ownedZoneVerified'), false);
});
test('local record budget does not fabricate complete coverage', async () => {
  const { report } = await collectWith(completed(), { plan: { ...plan, limits: { ...plan.limits, maxRecords: 1 } } });
  assert.equal(report.coverage, 'PARTIAL');
  assert.ok(report.issues.includes('local_record_limit'));
});
test('running job checkpoint remains resumable after local poll budget', async () => {
  const mock = api(Array.from({ length: 5 }, () => ({ id: fixture.jobId, status: 'running' })));
  let time = fixedNow;
  const report = await collectCrawl(mock.client, plan, fixture.jobId, { now: () => time, sleep: async ms => { time += ms; } });
  assert.equal(report.state, 'resume_required');
  assert.equal(report.remoteMayBeRunning, true);
  assert.ok(report.issues.includes('poll_budget_exhausted'));
  assert.equal(mock.calls.length, 5);
});
test('insufficient remaining time stops before a tight polling loop', async () => {
  const mock = api([{ id: fixture.jobId, status: 'running' }]);
  const report = await collectCrawl(mock.client, { ...plan, limits: { ...plan.limits, maxElapsedMs: 1000 } }, fixture.jobId, { now: () => fixedNow });
  assert.ok(report.issues.includes('local_deadline'));
  assert.equal(mock.calls.length, 1);
});
test('GET rate limit returns a pause instead of hammering the API', async () => {
  const mock = api([new Response('', { status: 429, headers: { 'Retry-After': '60' } })]);
  const report = await collectCrawl(mock.client, plan, fixture.jobId, { now: () => fixedNow });
  assert.equal(report.retryAfterMs, 60000);
  assert.equal(report.remoteMayBeRunning, true);
  assert.equal(mock.calls.length, 1);
});
for (const status of ['cancelled_due_to_limits', 'cancelled_due_to_timeout', 'cancelled_by_user', 'errored']) test(`terminal ${status} never passes as a completed audit`, async () => {
  const { report } = await collectWith(completed(x => { x.status = status; }));
  assert.equal(report.state, 'requires_review');
  assert.equal(report.remoteMayBeRunning, false);
});
test('unknown job status cannot be assumed terminal', async () => {
  const mock = api([{ id: fixture.jobId, status: 'new-state' }]);
  const report = await collectCrawl(mock.client, plan, fixture.jobId, { now: () => fixedNow });
  assert.equal(report.remoteMayBeRunning, true);
  assert.ok(report.issues.includes('job_identity_or_status_unknown'));
});
test('cancellation is one explicit DELETE and remains a request, not final proof', async () => {
  const mock = api([{}]);
  assert.equal((await mock.client.cancel(plan, fixture.jobId)).state, 'cancel_requested');
  assert.equal(mock.calls.length, 1);
  assert.equal(mock.calls[0].options.method, 'DELETE');
});
test('job IDs cannot redirect the credential-bearing API call', async () => {
  const mock = api([]);
  await assert.rejects(mock.client.read(plan, '../../foreign', {}));
  assert.equal(mock.calls.length, 0);
});
