// One server-configured grant. The application authenticates the session before calling serve.
const maxBytes = 64 * 1024
const headers = {
  'Cache-Control': 'private, no-store',
  'X-Content-Type-Options': 'nosniff',
  'Content-Type': 'text/plain; charset=utf-8'
}

function reply(status, body = null) {
  return new Response(body, { status, headers })
}

export function createReader({ origin, namespace, repo, ref, path, sha256, subject }, read) {
  // This example serves a single file at the root of a pinned tree.
  const segment = value => typeof value === 'string' && /^[a-zA-Z0-9][a-zA-Z0-9_.-]*$/.test(value)
  if (![namespace, repo, path, subject].every(segment) ||
      typeof ref !== 'string' || !/^[a-f0-9]{40}$/.test(ref) ||
      typeof sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(sha256) ||
      new URL(origin).origin !== origin || !origin.startsWith('https://')) {
    throw new TypeError('Expected an HTTPS origin and a pinned file')
  }
  const resource = `/${namespace}/${repo}/${ref}/${path}`

  async function serve(request, session, now) {
    if (!session || session.subject !== subject || session.resource !== resource ||
        !Number.isFinite(now) || !Number.isFinite(session.expires) || session.expires <= now) {
      return reply(403)
    }
    if (request.method !== 'GET') return reply(405)
    if (request.url !== origin + resource) return reply(403)
    // Same-origin browser GETs normally omit Origin. Reject absent or contradictory provenance.
    const caller = request.headers.get('Origin')
    const site = request.headers.get('Sec-Fetch-Site')
    if (site !== null && site !== 'same-origin') return reply(403)
    if (caller === null ? site !== 'same-origin' : caller !== origin) return reply(403)

    let bytes
    try {
      bytes = await read({ ref, path, maxBytes })
    } catch {
      return reply(502)
    }
    if (!(bytes instanceof Uint8Array)) return reply(502)
    if (bytes.byteLength > maxBytes) return reply(413)
    // Hash and serve the same bytes, even if the viewer normalizes UTF-8.
    const body = new Uint8Array(bytes)
    const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', body))
    if (Array.from(hash, byte => byte.toString(16).padStart(2, '0')).join('') !== sha256) return reply(409)
    let text
    try {
      text = new TextDecoder('utf-8', { fatal: true }).decode(body)
    } catch {
      return reply(422)
    }
    if (text.includes('\0') || text.startsWith('version https://git-lfs.github.com/spec/v1')) {
      return reply(422)
    }
    return reply(200, body)
  }
  return { resource, serve }
}
