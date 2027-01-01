// Offline expectations for synthetic data. No Dokploy client, real keys or deployment commands.
import { X509Certificate } from 'node:crypto'
import { readFileSync } from 'node:fs'

// Dirty fields are relative to the original form, not to the latest background read.
export function edit(base, draft, latest, { close = false, cas = true, current = latest } = {}) {
  const dirty = Object.keys(draft).filter(key => draft[key] !== base.fields[key])
  const patch = Object.fromEntries(dirty.map(key => [key, draft[key]]))
  const fresh = latest.rev >= base.rev ? latest : base
  const local = { ...fresh.fields, ...patch }
  const blocked = reason => ({ outcome: reason, local, server: current, writes: 0 })
  if (close) return blocked(dirty.length ? 'confirm-discard' : 'close')
  if (!cas || ![base, latest, current].every(snapshot => Number.isSafeInteger(snapshot.rev))) {
    return blocked('unsupported')
  }
  if (latest.rev < base.rev || current.rev !== latest.rev ||
      dirty.some(k => latest.fields[k] !== base.fields[k] && latest.fields[k] !== draft[k])) {
    return blocked('conflict')
  }
  if (dirty.every(k => current.fields[k] === draft[k])) return blocked('unchanged')
  return { outcome: 'saved', local, server: { rev: current.rev + 1, fields: local }, writes: 1 }
}

// Revisions and operation IDs below belong to the fixture, not the Dokploy API.
export function observe(initial, events, now) {
  let state = initial
  for (const next of events) {
    if (next.id !== state.id || next.rev <= state.rev) continue
    if (state.status !== 'running' && next.status !== state.status) continue
    state = next
  }
  const end = state.finishedAt ?? (state.status === 'running' ? now : null)
  const durationMs = state.start == null || end == null ? null : Math.max(0, end - state.start)
  return { rev: state.rev, status: state.status, durationMs }
}

export function cancel(job, request, evidence) {
  if (request === 'unsupported') return { request, process: 'unknown' }
  const matched = evidence?.id === job.id && evidence.rev === job.rev
  const process = matched && typeof evidence.running === 'boolean'
    ? (evidence.running ? 'running' : 'stopped') : 'unknown'
  return { request, process }
}

const leaf = new X509Certificate(readFileSync(new URL('./certs/panel.pem', import.meta.url)))
const ca = new X509Certificate(readFileSync(new URL('./certs/ca.pem', import.meta.url)))

// Test a single issuer link. Neither a system trust store nor a revocation service is used.
export function certificate(instant, host = 'panel.example.test', issuer = ca) {
  const now = Date.parse(instant)
  if (!Number.isFinite(now) || !/(Z|[+-]\d\d:\d\d)$/.test(instant)) {
    throw new Error('an explicit time zone is required')
  }
  const time = now < leaf.validFromDate.getTime() ? 'early'
    : now > leaf.validToDate.getTime() ? 'expired' : 'within'
  return {
    time,
    hostname: leaf.checkHost(host, { subject: 'never' }) !== undefined,
    issuer: Boolean(issuer?.ca && leaf.checkIssued(issuer) && leaf.verify(issuer.publicKey)),
    revocation: 'NOTRUN',
  }
}

// The request may narrow the active scope, but it cannot supply a missing binding.
export function authorize(metadata, requested, memberships, store) {
  let binding
  try {
    binding = JSON.parse(metadata)?.organizationId
  } catch {
    return 'denied'
  }
  if (typeof binding !== 'string' || !binding.trim() || !memberships.has(binding) ||
      binding !== requested) return 'denied'
  const item = store.read(binding)
  store.write(item)
  return 'allowed'
}

// A response must identify this operation and its exact expected committed revision.
// No automatic resubmission when evidence is absent or contradictory.
export function reconcile(pending, receipts) {
  const results = new Set()
  for (const receipt of receipts) {
    if (receipt.operation !== pending.operation || receipt.rev !== pending.rev) continue
    results.add(receipt.result)
  }
  return results.size === 1 && results.has('saved') ? 'confirmed' : 'reconcile'
}
