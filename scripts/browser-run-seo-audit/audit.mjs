import { domainToUnicode } from 'node:url';

/** Normalize IDNs using WHATWG URL, then validate DNS-label syntax (not DNS reachability). */
function normalizeHostname(value) {
  if (typeof value !== 'string' || !value || /[\s\\/:@?#%*\[\]]/.test(value)) {
    throw new Error('Use exact DNS hostnames without URL parts or wildcards');
  }
  const host = new URL(`https://${value}`).hostname;
  const labels = host.split('.');
  const label = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i;
  const tld = labels.at(-1);
  if (host.length > 253 || labels.length < 2 || labels.some((part) => !label.test(part))
      || labels.some((part) => part.startsWith('xn--') && (!domainToUnicode(part) || domainToUnicode(part) === part))
      || !/^(?:[a-z]{2,63}|xn--[a-z0-9-]+)$/i.test(tld)
      || /(?:^|\.)(?:localhost|local|internal)$/i.test(host)) {
    throw new Error('Use a controlled public DNS hostname');
  }
  return host;
}

/** Small, trusted-site audit. No discovery, public URL input or credentials. */
export function prepareConfig(input) {
  const origin = new URL(input.origin);
  const originHasUserInfo = origin.username.length > 0 || origin.password.length > 0;
  if (origin.protocol !== 'https:' || originHasUserInfo || origin.port
      || origin.pathname !== '/' || origin.search || origin.hash) {
    throw new Error('Use a controlled public HTTPS origin without credentials, port or path');
  }
  const originHostname = normalizeHostname(origin.hostname);
  if (!Array.isArray(input.paths) || input.paths.length < 1 || input.paths.length > 10) {
    throw new Error('Provide 1–10 approved paths');
  }
  const urls = [...new Set(input.paths.map((path) => {
    if (typeof path !== 'string' || !path.startsWith('/') || path.startsWith('//')
        || /[\\?#\s]/.test(path) || path.length > 1024) throw new Error('Invalid audit path');
    const url = new URL(path, origin);
    if (url.origin !== origin.origin) throw new Error('Cross-origin audit path');
    return url.href;
  }))];
  const extra = input.assetHosts ?? [];
  if (!Array.isArray(extra) || extra.length > 10) {
    throw new Error('Use at most 10 exact asset hostnames; no wildcards');
  }
  const assetHosts = extra.map(normalizeHostname);
  if (typeof input.readySelector !== 'string' || !input.readySelector.trim() || input.readySelector.length > 200) {
    throw new Error('Provide an application-specific ready selector');
  }
  const contentMarker = input.contentMarker ?? null;
  if (contentMarker !== null && (typeof contentMarker !== 'string' || !contentMarker.trim() || contentMarker.length > 500)) {
    throw new Error('Use a short public content marker');
  }
  return {
    origin: origin.origin, urls, readySelector: input.readySelector,
    allowedDomains: [...new Set([originHostname, ...assetHosts])], contentMarker,
  };
}

/** Avoid copying query tokens, fragments or URL credentials into the report. */
export function describeUrl(value, base) {
  try {
    const url = new URL(value, base);
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) return null;
    const redacted = `${url.origin}${url.pathname}`;
    return {
      url: redacted.slice(0, 1024), hasQuery: Boolean(url.search), hasFragment: Boolean(url.hash),
      ...(redacted.length > 1024 ? { truncated: true } : {}),
    };
  } catch { return null; }
}

async function inspectPage(puppeteer, binding, sessionId, url, config) {
  const result = { requested: describeUrl(url), state: 'failed', stage: 'connect', pageErrors: 0, failedRequests: 0 };
  let client;
  let context;
  let assertDocument;
  try {
    client = await puppeteer.connect(binding, sessionId);
    result.stage = 'context';
    context = await client.createBrowserContext();
    const page = await context.newPage();
    page.setDefaultTimeout(5_000);
    page.setDefaultNavigationTimeout(15_000);
    page.on('pageerror', () => { result.pageErrors++; });
    page.on('requestfailed', () => { result.failedRequests++; });
    // Track only main-document traffic. Request identity detects same-URL reloads,
    // including a new navigation that has started but has not received headers yet.
    let mainRequest;
    let mainResponse;
    let navigationRevision = 0;
    const isMainNavigation = (request) => request.isNavigationRequest() && request.frame() === page.mainFrame();
    page.on('request', (request) => { if (isMainNavigation(request)) mainRequest = request; });
    page.on('response', (response) => { if (isMainNavigation(response.request())) mainResponse = response; });
    page.on('framenavigated', (frame) => { if (frame === page.mainFrame()) navigationRevision++; });
    result.stage = 'navigation';
    const response = await page.goto(url, { waitUntil: 'domcontentloaded' });
    if (!response) throw new Error('No main-document response');
    const documentUrl = page.url();
    const revision = navigationRevision;
    const withoutHash = (value) => { const parsed = new URL(value); parsed.hash = ''; return parsed.href; };
    assertDocument = (extractedUrl = documentUrl) => {
      if (mainRequest !== response.request() || mainResponse !== response
          || navigationRevision !== revision || page.url() !== documentUrl
          || extractedUrl !== documentUrl || withoutHash(documentUrl) !== withoutHash(response.url())) {
        result.stage = 'document-changed';
        throw new Error('Main document changed during collection');
      }
    };
    assertDocument();
    // Keep document-bound metadata private until response and DOM have been matched.
    const headers = response.headers();
    const metadata = {
      httpStatus: response.status(), contentType: (headers['content-type'] ?? '').slice(0, 200),
      xRobotsTag: (headers['x-robots-tag'] ?? '').slice(0, 500),
      final: describeUrl(documentUrl), guardrailBlocked: headers['cf-mitigated'] === 'guardrails',
      challenge: headers['cf-mitigated'] === 'challenge',
    };
    if (new URL(documentUrl).origin !== config.origin) {
      result.stage = 'unexpected-origin';
    } else if (metadata.challenge || metadata.guardrailBlocked) {
      result.stage = metadata.challenge ? 'interstitial' : 'guardrail';
    } else if (metadata.httpStatus !== 200) {
      result.stage = 'http-status';
    } else if (!/^(?:text\/html|application\/xhtml\+xml)(?:;|$)/i.test(metadata.contentType)) {
      result.state = 'skipped';
      result.stage = 'non-html';
    } else {
      result.stage = 'ready-selector';
      await page.waitForSelector(config.readySelector);
      assertDocument();
      result.stage = 'extract';
      const { documentUrl: extractedUrl, ...dom } = await page.evaluate((expectedContentMarker) => {
        const values = (selector, attribute) => Array.from(document.querySelectorAll(selector))
          .slice(0, 10).map((node) => (node.getAttribute(attribute) ?? '').slice(0, 1000));
        const canonicals = document.querySelectorAll('link[rel~="canonical"]');
        return {
          documentUrl: location.href,
          title: document.title.slice(0, 500), canonicalCount: canonicals.length,
          canonicals: Array.from(canonicals).slice(0, 10).map((node) => ({
            empty: !(node.getAttribute('href') ?? '').trim(),
            resolved: node.href,
          })),
          robots: values('meta[name="robots" i]', 'content'),
          googlebot: values('meta[name="googlebot" i]', 'content'),
          h1Count: document.querySelectorAll('h1').length,
          linkCount: document.querySelectorAll('a[href]').length,
          contentMarkerMatched: expectedContentMarker === null ? null : (document.body?.textContent ?? '').includes(expectedContentMarker),
        };
      }, config.contentMarker);
      assertDocument(extractedUrl);
      result.dom = { ...dom, canonicals: dom.canonicals.map((item) => ({
        empty: item.empty, target: item.empty ? null : describeUrl(item.resolved),
      })) };
      if (config.contentMarker !== null && dom.contentMarkerMatched !== true) {
        result.state = 'failed';
        result.stage = 'content-marker';
      } else {
        result.state = 'collected';
        result.stage = 'done';
      }
    }
    Object.assign(result, metadata);
  } catch {
    // A selector/evaluation error may itself have been caused by navigation.
    try { assertDocument?.(); } catch { /* The stage records document-changed. */ }
    // Report the failing stage, not raw errors that may include sensitive URLs.
    result.state = 'failed';
  } finally {
    result.cleanup = { contextClosed: !context, disconnected: !client };
    try {
      if (context) { await context.close(); result.cleanup.contextClosed = true; }
    } catch { result.state = 'failed'; }
    finally {
      try {
        if (client) { await client.disconnect(); result.cleanup.disconnected = true; }
      } catch { result.state = 'failed'; }
    }
  }
  return result;
}

/**
 * The batch owns its session: no random session discovery or sharing with other tenants.
 * Two independent CDP clients at a time; each URL gets a fresh context.
 * Only the owner closes the browser, after both consumers have settled.
 */
export async function runAudit(puppeteer, binding, input) {
  const config = prepareConfig(input); // Validate before spending browser quota.
  const report = { schemaVersion: 1, startedAt: new Date().toISOString(), pages: [], browserClosed: false };
  const owner = await puppeteer.launch(binding, { guardrails: { allowedDomains: config.allowedDomains } });
  try {
    const sessionId = owner.sessionId();
    let cursor = 0;
    const consume = async () => {
      while (cursor < config.urls.length) {
        const index = cursor++;
        report.pages[index] = await inspectPage(puppeteer, binding, sessionId, config.urls[index], config);
      }
    };
    // allSettled prevents terminating siblings early if an unexpected helper error occurs.
    const workers = await Promise.allSettled(Array.from({ length: Math.min(2, config.urls.length) }, consume));
    if (workers.some((worker) => worker.status === 'rejected')) throw new Error('Audit worker failed');
  } finally {
    try { await owner.close(); report.browserClosed = true; } catch { /* Caller sees false, not a green report. */ }
  }
  report.finishedAt = new Date().toISOString();
  return report;
}

/** Compare collected DOM/response evidence with an explicit public-page baseline.
 * This is not a full robots policy evaluator or a Google-selected canonical check.
 */
export function reviewSeoInvariants(page, expected) {
  const issues = [];
  const unknown = [];
  if (page?.state !== 'collected') issues.push('document_not_collected');
  if (page?.httpStatus !== 200 || page?.challenge === true || page?.guardrailBlocked === true) issues.push('content_response_not_qualified');
  if (page?.dom?.contentMarkerMatched !== true) (page?.dom?.contentMarkerMatched === false ? issues : unknown).push('content_marker_unconfirmed');
  if (typeof expected?.title !== 'string' || typeof page?.dom?.title !== 'string') unknown.push('title_unknown');
  else if (page.dom.title !== expected.title) issues.push('title_changed');
  if (page?.dom?.canonicalCount !== 1) issues.push('canonical_count_not_one');
  const canonical = page?.dom?.canonicals?.[0];
  const baseline = typeof expected?.canonical === 'string' ? describeUrl(expected.canonical) : null;
  if (canonical?.empty === true) issues.push('canonical_empty');
  else if (!baseline || !canonical?.target || [baseline, canonical.target].some(url => url.hasQuery || url.hasFragment || url.truncated)) unknown.push('canonical_not_comparable');
  else if (canonical.target.url !== baseline.url) issues.push('canonical_changed');
  const normalize = values => Array.isArray(values) && values.every(value => typeof value === 'string') ?
    [...new Set(values.flatMap(value => value.toLowerCase().split(/[\s,]+/)).filter(Boolean))].sort() : null;
  for (const field of ['robots', 'googlebot']) {
    const observed = normalize(page?.dom?.[field]);
    const wanted = normalize(expected?.[field]);
    if (!observed || !wanted) unknown.push(`${field}_unknown`);
    else if (JSON.stringify(observed) !== JSON.stringify(wanted)) issues.push(`${field}_changed`);
  }
  if (typeof page?.xRobotsTag !== 'string' || typeof expected?.xRobotsTag !== 'string') unknown.push('x_robots_tag_unknown');
  else if (page.xRobotsTag.trim().toLowerCase() !== expected.xRobotsTag.trim().toLowerCase()) issues.push('x_robots_tag_changed');
  return { verdict: issues.length ? 'FAIL' : unknown.length ? 'UNKNOWN' : 'PASS', issues, unknown };
}
