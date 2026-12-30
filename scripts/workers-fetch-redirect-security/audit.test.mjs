import test from 'node:test';
import assert from 'node:assert/strict';
import { auditRedirects } from './audit.mjs';

// Offline algorithm tests. These responses do not emulate Cloudflare's runtime,
// compatibility flags or redirect:'error'; those require a separate runtime probe.
const ORIGIN = 'https://audit.example.com';
const CANONICAL = 'https://www.example.com';
const allowedOrigins = [ORIGIN, CANONICAL];

function fixture(replies) {
  const calls = [];
  let cancelled = 0;
  let consumed = 0;
  const response = ({ status = 200, location, headers = {}, cancel } = {}) => ({
    status,
    headers: new Headers({ ...headers, ...(location === undefined ? {} : { location }) }),
    body: { async cancel() { cancelled++; await cancel?.(); } },
    async text() { consumed++; throw new Error('Body must not be consumed'); },
    async json() { consumed++; throw new Error('Body must not be consumed'); },
    async arrayBuffer() { consumed++; throw new Error('Body must not be consumed'); },
  });
  return {
    calls, response,
    get cancelled() { return cancelled; },
    get consumed() { return consumed; },
    async fetchImpl(url, init) {
      calls.push({ url, init });
      const reply = replies[calls.length - 1];
      assert.ok(reply, 'An unexpected extra network request was attempted');
      return typeof reply === 'function' ? reply(url, init, response) : response(reply);
    },
  };
}

for (const status of [301, 302, 303, 307, 308]) {
  test(`HTTP ${status}: manual GET follows one approved relative Location`, async () => {
    const mock = fixture([{ status, location: '../final?variant=1#section' }, { status: 200 }]);
    const result = await auditRedirects(`${ORIGIN}/docs/start`, { allowedOrigins, fetchImpl: mock.fetchImpl });
    assert.equal(result.stop, 'complete');
    assert.deepEqual(result.chain.map((row) => row.status), [status, 200]);
    assert.deepEqual(mock.calls.map((call) => call.url), [`${ORIGIN}/docs/start`, `${ORIGIN}/final?variant=1`]);
    assert.ok(mock.calls.every(({ init }) => init.method === 'GET' && init.redirect === 'manual'));
    assert.equal(mock.cancelled, 2);
    assert.equal(mock.consumed, 0);
  });
}

for (const [status, stop] of [[200, 'complete'], [204, 'complete'], [304, 'not-modified'], [404, 'http-error'], [503, 'http-error'], [300, 'http-error']]) {
  test(`HTTP ${status}: stop as ${stop}, even when Location is present`, async () => {
    const mock = fixture([{ status, location: `${CANONICAL}/unused` }]);
    const result = await auditRedirects(ORIGIN, { allowedOrigins, fetchImpl: mock.fetchImpl });
    assert.equal(result.stop, stop);
    assert.equal(mock.calls.length, 1);
    assert.deepEqual(result.chain, [{ url: `${ORIGIN}/[redacted]`, status }]);
    assert.equal(mock.cancelled, 1);
  });
}

test('HTTP -> HTTPS -> canonical audit normalizes default ports and retains query semantics', async () => {
  const mock = fixture([
    { status: 301, location: `${ORIGIN}:443/docs/next?version=2#heading` },
    { status: 308, location: `${CANONICAL}/article` },
    { status: 200 },
  ]);
  const result = await auditRedirects('http://AUDIT.example.com:80/start?version=1#top', {
    allowedOrigins: ['http://audit.example.com:80/', `${ORIGIN}:443`, CANONICAL], fetchImpl: mock.fetchImpl,
  });
  assert.equal(result.stop, 'complete');
  assert.deepEqual(mock.calls.map((call) => call.url), [
    'http://audit.example.com/start?version=1', `${ORIGIN}/docs/next?version=2`, `${CANONICAL}/article`,
  ]);
});

test('fresh fixed headers per hop exclude input credentials, body, referrer and response cookies', async () => {
  const check = (url, init, response) => {
    assert.equal(init.method, 'GET');
    assert.equal(init.credentials, 'omit');
    assert.equal(init.referrerPolicy, 'no-referrer');
    assert.deepEqual([...init.headers], [['accept', 'text/html,application/xhtml+xml']]);
    assert.ok(!('body' in init));
    assert.ok(!('referrer' in init));
    init.headers.set('authorization', 'Bearer MUTATED_PREVIOUS_HEADERS');
    return response({ status: url.endsWith('/start') ? 302 : 200, location: `${CANONICAL}/final`,
      headers: { 'set-cookie': 'session=DO_NOT_FORWARD' } });
  };
  const mock = fixture([check, check]);
  const result = await auditRedirects(`${ORIGIN}/start`, {
    allowedOrigins, fetchImpl: mock.fetchImpl, method: 'POST', body: 'PRIVATE_BODY',
    headers: { authorization: 'Bearer SECRET', cookie: 'PRIVATE_COOKIE', 'x-api-key': 'PRIVATE_KEY' },
    referrer: `${ORIGIN}/private?token=SECRET`,
  });
  assert.equal(result.stop, 'complete');
  assert.notEqual(mock.calls[0].init.headers, mock.calls[1].init.headers);
  assert.equal(mock.calls[0].init.signal, mock.calls[1].init.signal);
});

const forbiddenTargets = [
  'https://outside.example.com/path', 'https://audit.example.com.attacker.com/',
  'https://name:SECRET@audit.example.com/', 'https://@audit.example.com/',
  `${ORIGIN}:8443/path`, 'https://127.0.0.1/', 'https://127.1/',
  'https://2130706433/', 'https://0x7f000001/', 'https://0177.0.0.1/',
  'https://[::1]/', 'https://[2001:4860:4860::8888]/', 'https://localhost/',
  'https://host.localhost/', 'https://host.local/', 'https://host.internal/', 'https://host.home.arpa/',
  'https://audit.example.com./', 'file:///etc/passwd', 'data:text/plain,SECRET',
  'javascript:alert(1)', 'ftp://audit.example.com/', 'https://[broken',
  'https:/audit.example.com/', '//audit.example.com/relative-origin', '\\audit.example.com\\path',
];

test('invalid initial targets are blocked before any fetch', async () => {
  for (const start of [...forbiddenTargets, 'http://audit.example.com/', '/relative', '', null, 7]) {
    let calls = 0;
    const result = await auditRedirects(start, { allowedOrigins, fetchImpl: () => { calls++; } });
    assert.deepEqual(result, { stop: 'blocked', chain: [] }, `start: ${String(start)}`);
    assert.equal(calls, 0);
  }
});

test('invalid allowlist entries and budgets block the entire configuration before any fetch', async () => {
  const invalid = [
    {}, { allowedOrigins: [] }, { allowedOrigins: ORIGIN }, { allowedOrigins: [ORIGIN, null] },
    ...forbiddenTargets.filter((url) => !url.startsWith('https://outside.') && !url.includes('.attacker.com'))
      .map((url) => ({ allowedOrigins: [ORIGIN, url] })),
    ...[`${ORIGIN}/path`, `${ORIGIN}?secret=1`, `${ORIGIN}/#`, 'https://*.example.com']
      .map((url) => ({ allowedOrigins: [ORIGIN, url] })),
    ...[-1, 1.5, 21, Infinity, NaN, '2'].map((maxRedirects) => ({ allowedOrigins, maxRedirects })),
    ...[0, -1, 1.5, 60001, Infinity, NaN, '10'].map((timeoutMs) => ({ allowedOrigins, timeoutMs })),
  ];
  for (const options of invalid) {
    let calls = 0;
    const result = await auditRedirects(ORIGIN, { ...options, fetchImpl: () => { calls++; } });
    assert.deepEqual(result, { stop: 'blocked', chain: [] });
    assert.equal(calls, 0);
  }
  assert.deepEqual(await auditRedirects(ORIGIN, null), { stop: 'blocked', chain: [] });
  assert.deepEqual(await auditRedirects(ORIGIN, { allowedOrigins, fetchImpl: null }), { stop: 'blocked', chain: [] });
});

test('each forbidden Location is blocked before a second request', async () => {
  for (const location of forbiddenTargets.filter((url) => !url.startsWith('//'))) {
    const mock = fixture([{ status: 302, location }]);
    const result = await auditRedirects(ORIGIN, { allowedOrigins, fetchImpl: mock.fetchImpl });
    assert.equal(result.stop, 'blocked', location);
    assert.equal(mock.calls.length, 1);
    assert.equal(mock.cancelled, 1);
  }
});

test('HTTPS -> HTTP downgrade is blocked even with both origins allowed', async () => {
  const mock = fixture([{ status: 301, location: 'http://audit.example.com/downgrade' }]);
  const result = await auditRedirects(ORIGIN, {
    allowedOrigins: [ORIGIN, 'http://audit.example.com'], fetchImpl: mock.fetchImpl,
  });
  assert.equal(result.stop, 'blocked');
  assert.equal(mock.calls.length, 1);
});

test('protocol-relative Location is resolved and checked as an origin', async () => {
  const mock = fixture([{ status: 302, location: '//www.example.com/final' }, { status: 200 }]);
  const result = await auditRedirects(ORIGIN, { allowedOrigins, fetchImpl: mock.fetchImpl });
  assert.equal(result.stop, 'complete');
  assert.equal(mock.calls[1].url, `${CANONICAL}/final`);
});

test('loop detection ignores fragments but distinguishes query strings', async () => {
  for (const replies of [
    [{ status: 302, location: '#another' }],
    [{ status: 302, location: '/b#one' }, { status: 308, location: '/a#two' }],
  ]) {
    const mock = fixture(replies);
    const result = await auditRedirects(`${ORIGIN}/a#start`, { allowedOrigins, fetchImpl: mock.fetchImpl });
    assert.equal(result.stop, 'loop');
    assert.equal(mock.calls.length, replies.length);
  }
  const mock = fixture([{ status: 302, location: '?page=2#two' }, { status: 200 }]);
  const result = await auditRedirects(`${ORIGIN}/a?page=1`, { allowedOrigins, fetchImpl: mock.fetchImpl });
  assert.equal(result.stop, 'complete');
  assert.equal(mock.calls[1].url, `${ORIGIN}/a?page=2`);
});

test('redirect budgets permit at most maxRedirects + 1 requests', async () => {
  for (const maxRedirects of [0, 1, 5]) {
    const mock = fixture(Array.from({ length: maxRedirects + 1 }, (_, index) => ({ status: 301, location: `/hop-${index}` })));
    const result = await auditRedirects(ORIGIN, { allowedOrigins, maxRedirects, fetchImpl: mock.fetchImpl });
    assert.equal(result.stop, 'hop-limit');
    assert.equal(mock.calls.length, maxRedirects + 1);
    assert.equal(mock.cancelled, maxRedirects + 1);
  }
  const mock = fixture([{ status: 302, location: '/one' }, { status: 307, location: '/two' }, { status: 200 }]);
  assert.equal((await auditRedirects(ORIGIN, { allowedOrigins, maxRedirects: 2, fetchImpl: mock.fetchImpl })).stop, 'complete');
  assert.equal(mock.calls.length, 3);
});

test('missing or empty Location ends the chain without following', async () => {
  for (const location of [undefined, '', '   ']) {
    const mock = fixture([{ status: 302, location }]);
    const result = await auditRedirects(ORIGIN, { allowedOrigins, fetchImpl: mock.fetchImpl });
    assert.equal(result.stop, 'missing-location');
    assert.equal(mock.calls.length, 1);
  }
});

test('one deadline covers all hops, including a fetch that ignores abort', { timeout: 1000 }, async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const mock = fixture([
    (_url, _init, response) => {
      t.mock.timers.tick(6);
      return response({ status: 302, location: '/next' });
    },
    (_url, init) => {
      t.mock.timers.tick(4);
      assert.equal(init.signal.aborted, true);
      return new Promise(() => {});
    },
  ]);
  const result = await auditRedirects(ORIGIN, { allowedOrigins, timeoutMs: 10, fetchImpl: mock.fetchImpl });
  assert.equal(result.stop, 'timeout');
  assert.equal(mock.calls.length, 2);
  assert.equal(mock.calls[0].init.signal, mock.calls[1].init.signal);
  assert.equal(mock.cancelled, 1);
  assert.deepEqual(result.chain.map((row) => row.status), [302]);
});

test('the same deadline also bounds stream cancellation', { timeout: 1000 }, async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const mock = fixture([{ status: 302, location: '/never-requested', cancel: () => {
    t.mock.timers.tick(10);
    return new Promise(() => {});
  } }]);
  const result = await auditRedirects(ORIGIN, { allowedOrigins, timeoutMs: 10, fetchImpl: mock.fetchImpl });
  assert.equal(result.stop, 'timeout');
  assert.equal(mock.calls.length, 1);
  assert.equal(mock.cancelled, 1);
});

test('late responses after timeout still have their streams cancelled', { timeout: 1000 }, async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  let finish;
  const mock = fixture([() => {
    t.mock.timers.tick(10);
    return new Promise((resolve) => { finish = resolve; });
  }]);
  const result = await auditRedirects(ORIGIN, { allowedOrigins, timeoutMs: 10, fetchImpl: mock.fetchImpl });
  assert.equal(result.stop, 'timeout');
  finish(mock.response());
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(mock.cancelled, 1);
});

test('fetch and cancellation failures return a bounded report without raw errors', async () => {
  for (const reply of [
    () => { throw new Error('https://name:SECRET@audit.example.com/private?token=SECRET'); },
    { status: 200, cancel: () => { throw new Error('SECRET_COOKIE'); } },
  ]) {
    const mock = fixture([reply]);
    const result = await auditRedirects(ORIGIN, { allowedOrigins, fetchImpl: mock.fetchImpl });
    assert.equal(result.stop, 'network-error');
    assert.equal(mock.calls.length, 1);
    assert.ok(!JSON.stringify(result).includes('SECRET'));
  }
});

test('reports omit pathname, query, fragment, userinfo and unsafe Location text', async () => {
  const mock = fixture([
    { status: 301, location: `${CANONICAL}/reset/PATH_SECRET?token=QUERY_SECRET#HASH_SECRET` },
    { status: 302, location: 'https://USER_SECRET:PASS_SECRET@audit.example.com/PATH_SECRET?QUERY_SECRET#HASH_SECRET' },
  ]);
  const result = await auditRedirects(`${ORIGIN}/PATH_SECRET?token=QUERY_SECRET#HASH_SECRET`, {
    allowedOrigins, fetchImpl: mock.fetchImpl,
  });
  assert.equal(result.stop, 'blocked');
  assert.deepEqual(result.chain, [
    { url: `${ORIGIN}/[redacted]`, status: 301, location: `${CANONICAL}/[redacted]` },
    { url: `${CANONICAL}/[redacted]`, status: 302, location: `${ORIGIN}/[redacted]` },
  ]);
  assert.ok(!JSON.stringify(result).includes('SECRET'));
  assert.equal(mock.calls.length, 2);
});
