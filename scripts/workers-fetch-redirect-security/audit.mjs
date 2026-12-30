const REDIRECTS = new Set([301, 302, 303, 307, 308]);
const SCHEME = /^[a-z][a-z\d+.-]*:/i;
const DNS_LABEL = /^[a-z\d](?:[a-z\d-]{0,61}[a-z\d])?$/i;

function parseTarget(value, base) {
  if (typeof value !== 'string' || !value || value.length > 8192
      || /[\u0000-\u0020\u007f\\]/.test(value)) throw new Error('Invalid target');
  // Reject ambiguous authorities and even empty userinfo (https://@host/).
  if (SCHEME.test(value) && !/^https?:\/\/[^/]/i.test(value)) throw new Error('Invalid scheme');
  const authority = value.match(/^(?:[a-z][a-z\d+.-]*:)?\/\/([^/?#]*)/i);
  if (authority && (!authority[1] || authority[1].includes('@'))) throw new Error('Invalid authority');
  const url = new URL(value, base);
  const labels = url.hostname.split('.');
  if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.port
      || url.hostname.length > 253 || labels.length < 2
      || labels.some((label) => !DNS_LABEL.test(label))
      || !/^(?:[a-z]{2,63}|xn--[a-z\d-]+)$/i.test(labels.at(-1))
      || /(?:^|\.)(?:localhost|local|localdomain|internal|lan|home|onion|invalid|test|home\.arpa)$/i.test(url.hostname)) {
    // WHATWG URL normalizes alternate IPv4 spellings before this DNS-only check.
    throw new Error('Use a controlled public HTTP(S) hostname and its default port');
  }
  url.hash = ''; // Fragments are not sent over HTTP and must not evade loop detection.
  return url;
}

function originEntry(value) {
  if (typeof value !== 'string' || !/^https?:\/\/[^/?#]+\/?$/i.test(value)) {
    throw new Error('Use exact origins');
  }
  return parseTarget(value).origin;
}

// Reports intentionally omit the entire path as well as query, fragment and userinfo.
// Even a path such as /reset/SECRET must not be copied into a public audit report.
function reportUrl(value, base) {
  try {
    if (typeof value !== 'string' || value.length > 8192) return '[invalid]';
    const url = new URL(value, base);
    return ['http:', 'https:'].includes(url.protocol) ? `${url.origin}/[redacted]` : '[blocked]';
  } catch { return '[invalid]'; }
}

async function cancelBody(response) {
  if (response?.body) await response.body.cancel();
}

/**
 * Small server-side audit of managed public sites, not a public-input SSRF scanner.
 * allowedOrigins: nonempty array of exact origins; each is validated before any fetch.
 * Both http:// and https:// require explicit entries; HTTPS -> HTTP is always blocked.
 * maxRedirects: 0..20 (default 5); timeoutMs: 1..60000 (default 10000), for the whole chain.
 * A trusted fetchImpl must honor manual redirects and AbortSignal. No incoming Request
 * or credentials are accepted. DNS resolution/egress restrictions remain the operator's
 * responsibility: hostname syntax and an allowlist do not prevent DNS rebinding.
 * Returns only { stop, chain }; rows contain redacted url, status and optional location.
 */
export async function auditRedirects(start, options = {}) {
  const chain = [];
  const stopped = (stop) => ({ stop, chain });
  let current, origins, maxRedirects, timeoutMs, fetchImpl;
  try {
    ({ allowedOrigins: origins, maxRedirects = 5, timeoutMs = 10000,
      fetchImpl = globalThis.fetch } = options);
    if (!Array.isArray(origins) || origins.length === 0
        || !Number.isInteger(maxRedirects) || maxRedirects < 0 || maxRedirects > 20
        || !Number.isInteger(timeoutMs) || timeoutMs < 1 || timeoutMs > 60000
        || typeof fetchImpl !== 'function') return stopped('blocked');
    origins = new Set(origins.map(originEntry));
    current = parseTarget(start);
    if (!origins.has(current.origin)) return stopped('blocked');
  } catch { return stopped('blocked'); }

  const controller = new AbortController();
  let expired = false;
  let timer;
  const deadline = new Promise((_, reject) => {
    timer = setTimeout(() => {
      expired = true;
      controller.abort();
      reject(new Error('Audit deadline'));
    }, timeoutMs);
  });
  const seen = new Set();
  try {
    for (let redirects = 0; ; redirects++) {
      if (expired) return stopped('timeout');
      seen.add(current.href);
      const pending = Promise.resolve().then(() => fetchImpl(current.href, {
        method: 'GET',
        redirect: 'manual',
        credentials: 'omit',
        referrerPolicy: 'no-referrer',
        headers: new Headers({ accept: 'text/html,application/xhtml+xml' }),
        signal: controller.signal,
      }));
      // If a fetch implementation settles late after timeout, still release its body.
      pending.then((response) => {
        if (expired) void cancelBody(response).catch(() => {});
      }, () => {});
      const response = await Promise.race([pending, deadline]);
      if (!Number.isInteger(response.status) || response.status < 100 || response.status > 599) {
        await Promise.race([cancelBody(response), deadline]);
        return stopped('network-error');
      }
      const row = { url: reportUrl(current.href), status: response.status };
      chain.push(row);
      const location = REDIRECTS.has(response.status) ? response.headers.get('location') : null;
      if (location !== null) row.location = reportUrl(location, current);
      // Never call text()/json()/arrayBuffer() or consume the response stream.
      await Promise.race([cancelBody(response), deadline]);
      if (response.status === 304) return stopped('not-modified');
      if (!REDIRECTS.has(response.status)) {
        return stopped(response.status >= 200 && response.status < 300 ? 'complete' : 'http-error');
      }
      if (location === null || !location.trim()) return stopped('missing-location');
      let next;
      try {
        next = parseTarget(location, current);
        if (!origins.has(next.origin) || (current.protocol === 'https:' && next.protocol === 'http:')) {
          return stopped('blocked');
        }
      } catch { return stopped('blocked'); }
      if (seen.has(next.href)) return stopped('loop');
      if (redirects >= maxRedirects) return stopped('hop-limit');
      current = next;
    }
  } catch {
    // Fetch/cancellation errors can contain credentials or full URLs: never export them.
    return stopped(expired ? 'timeout' : 'network-error');
  } finally {
    clearTimeout(timer);
    controller.abort();
  }
}
