import { pathToFileURL } from 'node:url'
import { isDeepStrictEqual } from 'node:util'
import { authorize, cancel, certificate, edit, observe, reconcile } from './model.mjs'

// Each example has independent expected output. Only synthetic identifiers enter the report.
const base = { rev: 4, fields: { env: 'one', build: 'old' } }
const a = { rev: 5, fields: { env: 'two', build: 'old' } }
const draft = { env: 'one', build: 'new' }
const combined = { env: 'two', build: 'new' }
const same = { env: 'three', build: 'old' }
const running = { id: 'job-1', rev: 8, status: 'running', start: 1000, finishedAt: null }
const terminal = { ...running, rev: 9, status: 'error' }
const stopped = { rev: 9, status: 'error', durationMs: null }
const operation = { operation: 'save-2', rev: 6 }
const ack = { ...operation, result: 'saved' }

export const cases = []
function add(group, id, revision, run, expected) {
  cases.push({ group, id, revision, run, expected: structuredClone(expected) })
}

add('two-fields', 'merge-after-refetch', 4, () => edit(base, draft, a), {
  outcome: 'saved', local: combined, server: { rev: 6, fields: combined }, writes: 1,
})
add('two-fields', 'changed-before-write', 4, () => edit(base, draft, base, { current: a }), {
  outcome: 'conflict', local: draft, server: a, writes: 0,
})
add('same-field', 'preserve-both-versions', 4, () => edit(base, same, a), {
  outcome: 'conflict', local: same, server: a, writes: 0,
})
add('same-field', 'no-precondition', 4, () => edit(base, same, a, { cas: false }), {
  outcome: 'unsupported', local: same, server: a, writes: 0,
})
add('form', 'dirty-close', 4, () => edit(base, draft, a, { close: true }), {
  outcome: 'confirm-discard', local: combined, server: a, writes: 0,
})
add('form', 'clean-close', 4, () => edit(base, base.fields, a, { close: true }), {
  outcome: 'close', local: a.fields, server: a, writes: 0,
})

for (const [id, request, evidence, process] of [
  ['cloud-only-route', 'unsupported', null, 'unknown'],
  ['request-only', 'sent', null, 'unknown'],
  ['ack-only', 'accepted', null, 'unknown'],
  ['still-running', 'accepted', { id: 'job-1', rev: 9, running: true }, 'running'],
  ['independent-stop', 'accepted', { id: 'job-1', rev: 9, running: false }, 'stopped'],
  ['another-job', 'accepted', { id: 'job-2', rev: 9, running: false }, 'unknown'],
  ['old-observation', 'accepted', { id: 'job-1', rev: 8, running: false }, 'unknown'],
]) {
  add('cancel', id, 9, () => cancel(terminal, request, evidence), { request, process })
}
add('cancel', 'delayed-running', 8,
  () => observe(running, [terminal, running, { ...running, rev: 10 }], 3000), stopped)
add('duration', 'missing-end', 9, () => observe(terminal, [], 3000), stopped)
add('duration', 'reconnect', 9,
  () => observe(terminal, [terminal, { ...running, id: 'job-2', rev: 10 }], 63000), stopped)
add('duration', 'known-end', 9,
  () => observe(terminal, [{ ...terminal, rev: 10, finishedAt: 3400 }], 63000),
  { rev: 10, status: 'error', durationMs: 2400 })
add('duration', 'active-clock', 8, () => observe(running, [], 3000),
  { rev: 8, status: 'running', durationMs: 2000 })

for (const [id, at, time] of [
  ['before-start', '2026-12-31T11:59:59Z', 'early'],
  ['at-start', '2026-12-31T12:00:00Z', 'within'],
  ['before-end', '2027-01-01T11:59:59Z', 'within'],
  ['at-end', '2027-01-01T12:00:00Z', 'within'],
  ['same-instant-east', '2027-01-01T17:00:00+05:00', 'within'],
  ['same-instant-west', '2027-01-01T07:00:00-05:00', 'within'],
  ['after-end', '2027-01-01T12:00:01Z', 'expired'],
]) {
  add('tls', id, 'serial-02', () => certificate(at),
    { time, hostname: true, issuer: true, revocation: 'NOTRUN' })
}
add('tls', 'other-host', 'serial-02', () => certificate('2027-01-01T10:00:00Z', 'other.example.test'),
  { time: 'within', hostname: false, issuer: true, revocation: 'NOTRUN' })
add('tls', 'missing-issuer', 'serial-02', () => certificate('2027-01-01T10:00:00Z', undefined, null),
  { time: 'within', hostname: true, issuer: false, revocation: 'NOTRUN' })

// Instrument the protected resource outside the decision function, including a positive control.
export function probe(metadata, requested, guard = authorize) {
  let reads = 0, effects = 0
  const store = {
    read(scope) { reads++; return scope },
    write() { effects++ },
  }
  const decision = guard(metadata, requested, new Set(['demo']), store)
  return { decision, reads, effects }
}
for (const [id, metadata, requested = 'demo'] of [
  ['absent', null], ['empty', ''], ['malformed', '{'], ['no-binding', '{}'],
  ['blank', '{"organizationId":"  "}'], ['wrong-type', '{"organizationId":42}'],
  ['orphan', '{"organizationId":"former"}', 'former'],
  ['substituted', '{"organizationId":"former"}'],
  ['wrong-target', '{"organizationId":"demo"}', 'another'],
]) {
  add('scope', id, 'membership-1', () => probe(metadata, requested),
    { decision: 'denied', reads: 0, effects: 0 })
}
add('scope', 'bound', 'membership-1', () => probe('{"organizationId":"demo"}', 'demo'),
  { decision: 'allowed', reads: 1, effects: 1 })

for (const [id, replies, expected] of [
  ['lost', [], 'reconcile'],
  ['duplicate', [ack, { ...ack }], 'confirmed'],
  ['stale', [{ ...ack, rev: 5 }], 'reconcile'],
  ['unrelated', [{ ...ack, operation: 'save-1' }], 'reconcile'],
  ['reordered', [ack, { ...ack, rev: 5 }], 'confirmed'],
  ['contradiction', [ack, { ...ack, result: 'rejected' }], 'reconcile'],
]) {
  add('receipts', id, 6, () => reconcile(operation, replies), expected)
}

export function report(scenarios = cases) {
  return scenarios.map(({ group, id, revision, run, expected }) => {
    const observed = run()
    return {
      group, id, revision, expected, observed, coverage: 'offline',
      status: isDeepStrictEqual(observed, expected) ? 'PASS' : 'FAIL',
      live: 'NOTRUN',
    }
  })
}

// Node 24.0 and 24.1 do not expose import.meta.main.
if (import.meta.main ?? (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url)) {
  const results = report()
  console.log(JSON.stringify(results, null, 2))
  if (results.some(row => row.status !== 'PASS')) process.exitCode = 1
}
