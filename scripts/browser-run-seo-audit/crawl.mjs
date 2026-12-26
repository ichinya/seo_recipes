import { describeUrl, prepareConfig } from './audit.mjs';

const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const text = value => typeof value === 'string' && value.length > 0;
const jobIdPattern = /^[a-zA-Z0-9][a-zA-Z0-9-]{0,127}$/;
const jobStates = new Set(['running', 'completed', 'errored', 'cancelled_due_to_timeout', 'cancelled_due_to_limits', 'cancelled_by_user']);
const recordStates = new Set(['queued', 'completed', 'disallowed', 'skipped', 'errored', 'cancelled']);
const outcomes = new Set(['success', 'robots_disallowed', 'crawl_purpose_disallowed', 'content_use_disallowed', 'connection_error', 'timeout', 'browser_unavailable', 'format_generation_error', 'unsupported_content_type', 'unclassified_error', 'page_error', 'too_large']);

function integer(value, min, max, label) {
  if (!Number.isSafeInteger(value) || value < min || value > max) throw new Error(`Invalid ${label}`);
  return value;
}

/** Local pilot bounds are intentionally smaller than the service limits.
 * approvedOrigin is operator authorization, not evidence of account ownership.
 * Cloudflare performs the active-zone/account check when the job is submitted.
 */
export function prepareCrawl(input) {
  if (!object(input)) throw new Error('Crawl config must be an object');
  const allowed = new Set(['url', 'approvedOrigin', 'ownedZoneCrawl', 'limit', 'depth', 'render', 'source', 'maxAge', 'maxPolls', 'pollIntervalMs', 'maxResultPages', 'maxRecords', 'maxResponseBytes', 'requestTimeoutMs', 'maxElapsedMs']);
  if (Object.keys(input).some(key => !allowed.has(key))) throw new Error('Unsupported crawl config key');
  const approved = prepareConfig({ origin: input.approvedOrigin, paths: ['/'], readySelector: 'main' }).origin;
  const url = new URL(input.url);
  const hasUserInfo = url.username.length > 0 || url.password.length > 0;
  if (url.origin !== approved || hasUserInfo || url.search || url.hash) throw new Error('Starting URL must be an approved public URL without credentials or query');
  // Reuse the public DNS/path validation from the CDP audit before any API call.
  const start = prepareConfig({ origin: approved, paths: [url.pathname], readySelector: 'main' }).urls[0];
  if (typeof input.ownedZoneCrawl !== 'boolean' || typeof input.render !== 'boolean') throw new Error('Explicit ownedZoneCrawl and render booleans required');
  if (!['all', 'sitemaps', 'links'].includes(input.source)) throw new Error('Unsupported crawl source');
  const request = {
    url: start, ownedZoneCrawl: input.ownedZoneCrawl,
    limit: integer(input.limit, 1, 100, 'pilot page limit'), depth: integer(input.depth, 0, 3, 'pilot link depth'),
    render: input.render, source: input.source, formats: ['html'],
    maxAge: integer(input.maxAge, 0, 604800, 'maxAge'),
    crawlPurposes: ['search'], contentUse: 'reference',
    options: { includeExternalLinks: false, includeSubdomains: false },
  };
  return {
    approvedOrigin: approved, request,
    limits: {
      maxPolls: integer(input.maxPolls ?? 5, 1, 20, 'maxPolls'),
      pollIntervalMs: integer(input.pollIntervalMs ?? 1000, 1000, 10000, 'pollIntervalMs'),
      maxResultPages: integer(input.maxResultPages ?? 10, 1, 20, 'maxResultPages'),
      maxRecords: integer(input.maxRecords ?? 100, 1, 100, 'maxRecords'),
      maxResponseBytes: integer(input.maxResponseBytes ?? 1048576, 1024, 10485760, 'maxResponseBytes'),
      requestTimeoutMs: integer(input.requestTimeoutMs ?? 10000, 1, 10000, 'requestTimeoutMs'),
      maxElapsedMs: integer(input.maxElapsedMs ?? 30000, 1000, 60000, 'maxElapsedMs'),
    },
  };
}

export function retryAfterMs(raw, now) {
  if (typeof raw !== 'string' || !raw.trim()) return null;
  if (/^\d+$/.test(raw.trim())) {
    const seconds = Number(raw.trim());
    return Number.isSafeInteger(seconds) && Number.isSafeInteger(seconds * 1000) ? seconds * 1000 : null;
  }
  const time = Date.parse(raw);
  return Number.isFinite(time) ? Math.max(0, time - now) : null;
}

async function boundedJson(response, maxBytes) {
  if (!response.body) throw new Error('Response body missing');
  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8', { fatal: true });
  let bytes = 0;
  let json = '';
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > maxBytes) throw new Error('Response limit exceeded');
      json += decoder.decode(value, { stream: true });
    }
    json += decoder.decode();
    return JSON.parse(json);
  } finally {
    await reader.cancel().catch(() => {});
  }
}

/** The only remote origin is the documented Cloudflare account API.
 * A caller may inject fetch for tests. Tokens and provider error bodies are never returned.
 * No POST, GET or DELETE is retried implicitly.
 */
export function createCrawlClient({ accountId, apiToken, fetchImpl = globalThis.fetch, now = Date.now }) {
  if (!/^[a-f0-9]{32}$/.test(accountId ?? '') || !text(apiToken) || /[\r\n]/.test(apiToken)) throw new Error('Explicit account ID and API token required');
  const endpoint = `https://api.cloudflare.com/client/v4/accounts/${accountId}/browser-run/crawl`;
  const request = async (method, limits, { jobId, query, payload } = {}) => {
    if (jobId !== undefined && !jobIdPattern.test(jobId)) throw new Error('Invalid job ID');
    const url = new URL(jobId === undefined ? endpoint : `${endpoint}/${jobId}`);
    for (const [key, value] of Object.entries(query ?? {})) url.searchParams.set(key, String(value));
    let response;
    try {
      response = await fetchImpl(url.href, {
        method, redirect: 'error', signal: AbortSignal.timeout(limits.requestTimeoutMs),
        headers: { Authorization: `Bearer ${apiToken}`, Accept: 'application/json', ...(payload ? { 'Content-Type': 'application/json' } : {}) },
        ...(payload ? { body: JSON.stringify(payload) } : {}),
      });
    } catch { return { ok: false, reason: 'transport_unknown', status: null, retryAfterMs: null }; }
    const wait = retryAfterMs(response.headers.get('retry-after'), now());
    // Error text can contain sensitive URLs or configuration. Keep fixed categories.
    if (!response.ok) {
      await response.body?.cancel().catch(() => {});
      return { ok: false, reason: [429, 503].includes(response.status) ? 'retry_later' : 'api_rejected', status: response.status, retryAfterMs: wait };
    }
    try {
      const data = await boundedJson(response, limits.maxResponseBytes);
      if (!object(data) || data.success !== true) return { ok: false, reason: 'invalid_envelope', status: response.status, retryAfterMs: wait };
      return { ok: true, result: data.result, status: response.status };
    } catch { return { ok: false, reason: 'invalid_or_oversized_response', status: response.status, retryAfterMs: wait }; }
  };
  return {
    async start(plan) {
      const result = await request('POST', plan.limits, { payload: plan.request });
      if (result.ok && typeof result.result === 'string' && jobIdPattern.test(result.result)) return { state: 'created', jobId: result.result };
      // On an ambiguous submission, reconcile jobs before deciding to create another.
      return { state: result.status === 400 || result.status === 401 || result.status === 403 ? 'rejected' : 'submission_unknown',
        reason: result.reason ?? 'invalid_job_id', status: result.status, retryAfterMs: result.retryAfterMs ?? null };
    },
    read: (plan, jobId, query) => request('GET', plan.limits, { jobId, query }),
    async cancel(plan, jobId) {
      const result = await request('DELETE', plan.limits, { jobId });
      return { state: result.ok ? 'cancel_requested' : 'cancellation_unknown', status: result.status, reason: result.reason ?? null };
    },
  };
}

function normalizeRecord(record, approvedOrigin) {
  if (!object(record) || !text(record.url)) return null;
  const requested = describeUrl(record.url);
  if (!requested) return null;
  const rawState = record.status;
  const rawOutcome = record.outcome;
  const metadata = record.metadata;
  return {
    requested, state: recordStates.has(rawState) ? rawState : 'unknown',
    outcome: outcomes.has(rawOutcome) ? rawOutcome : 'unknown',
    httpStatus: Number.isInteger(metadata?.status) && metadata.status >= 100 && metadata.status <= 599 ? metadata.status : null,
    final: typeof metadata?.url === 'string' ? describeUrl(metadata.url) : null,
    approvedOrigin: new URL(record.url).origin === approvedOrigin,
    htmlBytes: typeof record.html === 'string' ? new TextEncoder().encode(record.html).byteLength : null,
    // HTML and bot-protection headers are not assumed to be available in metadata.
    seoVerdict: 'NOT_EVALUATED',
  };
}

/** Read an existing job only. A durable job checkpoint must precede this function.
 * Stopping local polling does not stop or cap billing of the remote crawl job.
 */
export async function collectCrawl(client, plan, jobId, { now = Date.now, sleep = ms => new Promise(resolve => setTimeout(resolve, ms)) } = {}) {
  if (!jobIdPattern.test(jobId)) throw new Error('Invalid job ID');
  const deadline = now() + plan.limits.maxElapsedMs;
  const report = { schemaVersion: 1, jobId, state: 'resume_required', coverage: 'PARTIAL', jobStatus: null, total: null, finished: null, skipped: null,
    browserSecondsUsed: null, records: [], robots: [], issues: [], remoteMayBeRunning: true, requestsMade: 0, seoVerdict: 'NOT_EVALUATED' };
  const read = async query => {
    if (now() >= deadline) return { ok: false, reason: 'local_deadline' };
    report.requestsMade++;
    return client.read({ ...plan, limits: { ...plan.limits, requestTimeoutMs: Math.max(1, Math.min(plan.limits.requestTimeoutMs, deadline - now())) } }, jobId, query);
  };
  const problem = result => {
    report.issues.push(result.reason ?? 'invalid_job_response');
    if (result.retryAfterMs !== undefined) report.retryAfterMs = result.retryAfterMs;
    return report;
  };
  const validJob = result => object(result) && result.id === jobId && jobStates.has(result.status);
  for (let attempt = 0; attempt < plan.limits.maxPolls; attempt++) {
    const result = await read({ limit: 1 });
    if (!result.ok) return problem(result);
    if (!validJob(result.result)) return problem({ reason: 'job_identity_or_status_unknown' });
    report.jobStatus = result.result.status;
    if (report.jobStatus !== 'running') { report.remoteMayBeRunning = false; break; }
    if (attempt + 1 < plan.limits.maxPolls) {
      if (now() + plan.limits.pollIntervalMs >= deadline) return problem({ reason: 'local_deadline' });
      await sleep(plan.limits.pollIntervalMs);
    }
  }
  if (report.jobStatus === 'running') return problem({ reason: 'poll_budget_exhausted' });
  const seenCursors = new Set();
  const seenUrls = new Set();
  let cursor;
  for (let page = 0; page < plan.limits.maxResultPages; page++) {
    const result = await read({ limit: Math.min(10, plan.request.limit), ...(cursor === undefined ? {} : { cursor }) });
    if (!result.ok) return problem(result);
    const job = result.result;
    if (!validJob(job) || job.status !== report.jobStatus || !Array.isArray(job.records)) return problem({ reason: 'job_changed_or_invalid_records' });
    if (![job.total, job.finished, job.skipped].every(value => Number.isSafeInteger(value) && value >= 0)
      || job.finished > job.total || !Number.isSafeInteger(job.total + job.skipped)) return problem({ reason: 'job_counts_unknown' });
    if (report.total !== null && (report.total !== job.total || report.finished !== job.finished || report.skipped !== job.skipped)) return problem({ reason: 'job_counts_changed' });
    report.total = job.total; report.finished = job.finished; report.skipped = job.skipped;
    report.browserSecondsUsed = Number.isFinite(job.browserSecondsUsed) && job.browserSecondsUsed >= 0 ? job.browserSecondsUsed : null;
    if (page === 0 && Array.isArray(job.robots)) report.robots = job.robots.slice(0, 50).map(item => ({
      origin: typeof item?.origin === 'string' ? describeUrl(item.origin) : null,
      state: ['available', 'absent', 'fetch_failed'].includes(item?.state) ? item.state : 'unknown',
      status: Number.isInteger(item?.status) ? item.status : null,
    }));
    for (const record of job.records) {
      if (report.records.length >= plan.limits.maxRecords) return problem({ reason: 'local_record_limit' });
      const normalized = normalizeRecord(record, plan.approvedOrigin);
      if (!normalized) return problem({ reason: 'invalid_record' });
      if (seenUrls.has(record.url)) return problem({ reason: 'duplicate_record_url' });
      seenUrls.add(record.url);
      report.records.push(normalized);
    }
    if (job.cursor === undefined || job.cursor === null || job.cursor === '') {
      // API includes skipped rows in records, but excludes them from total/finished.
      if (report.records.length !== report.total + report.skipped) return problem({ reason: 'record_count_mismatch' });
      if (report.records.filter(record => record.state === 'skipped').length !== report.skipped) return problem({ reason: 'skipped_count_mismatch' });
      report.coverage = 'COMPLETE';
      const hasUnknown = report.records.some(record => record.state === 'unknown' || record.outcome === 'unknown');
      const hasErrors = report.records.some(record => ['errored', 'cancelled', 'queued'].includes(record.state) || (record.state === 'completed' && record.httpStatus !== 200));
      report.state = report.jobStatus === 'completed' && !hasUnknown && !hasErrors ? 'collected' : 'requires_review';
      if (hasUnknown) report.issues.push('record_state_or_outcome_unknown');
      if (hasErrors) report.issues.push('page_errors_or_incomplete');
      return report;
    }
    if (!(Number.isSafeInteger(job.cursor) && job.cursor >= 0) && !(typeof job.cursor === 'string' && job.cursor.length <= 1024)) return problem({ reason: 'invalid_cursor' });
    cursor = String(job.cursor);
    if (seenCursors.has(cursor)) return problem({ reason: 'cursor_loop' });
    seenCursors.add(cursor);
  }
  return problem({ reason: 'result_page_budget_exhausted' });
}
