import assert from 'node:assert/strict'
import { spawn, execFileSync, spawnSync } from 'node:child_process'
import { once } from 'node:events'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { cancel, certificate, edit } from './model.mjs'
import { cases, probe, report } from './scenarios.mjs'

for (const scenario of cases) {
  test(`${scenario.group} / ${scenario.id}`, () => {
    assert.deepEqual(scenario.run(), scenario.expected)
  })
}

test('CLI emits an offline report and rejects a file that is not the pinned schema', () => {
  const file = fileURLToPath(new URL('./scenarios.mjs', import.meta.url))
  const results = JSON.parse(execFileSync(process.execPath, [file], { encoding: 'utf8' }))
  assert.deepEqual(results, report())
  assert.equal(new Set(results.map(r => r.id)).size, results.length)
  assert.deepEqual([...new Set(results.map(r => r.group))].sort(),
    ['cancel', 'duration', 'form', 'receipts', 'same-field', 'scope', 'tls', 'two-fields'])
  assert.ok(results.every(r => r.status === 'PASS' && r.live === 'NOTRUN'))

  const checker = fileURLToPath(new URL('./schema.mjs', import.meta.url))
  const invalid = spawnSync(process.execPath, [checker, file], { encoding: 'utf8' })
  assert.equal(invalid.status, 1)
  assert.match(invalid.stderr, /expected the pinned Dokploy openapi.json bytes/)
  assert.equal(invalid.stdout, '')
})

test('an absent revision cannot produce a successful conditional save', () => {
  const snapshot = { fields: { env: 'one' } }
  const result = edit(snapshot, { env: 'edit' }, snapshot)
  assert.equal(result.outcome, 'unsupported')
  assert.equal(result.local.env, 'edit')
  assert.equal(result.writes, 0)
})

test('a time without UTC offset is not an observation', () => {
  assert.throws(() => certificate('2027-01-01T12:00:00'), /time zone/)
})

test('a denial after protected data access fails the independent check', () => {
  const sample = cases.find(item => item.id === 'absent')
  const run = () => probe(null, 'demo', (_metadata, target, _memberships, store) => {
    store.write(store.read(target))
    return 'denied'
  })
  const [result] = report([{ ...sample, run }])
  assert.equal(result.status, 'FAIL')
  assert.deepEqual(result.observed, { decision: 'denied', reads: 1, effects: 1 })
})

test('the local worker can still reply after accepting cancellation', { timeout: 10000 }, async t => {
  // Only this test owns the child. No PID, command or target comes from a deployment.
  const worker = spawn(process.execPath, ['-e', `
    process.on('message', message => {
      if (message === 'cancel') process.send('accepted')
      if (message === 'probe') process.send('alive')
      if (message === 'finish') process.disconnect()
    })
  `], { stdio: ['ignore', 'ignore', 'inherit', 'ipc'], windowsHide: true })
  t.after(() => {
    if (worker.exitCode === null && worker.signalCode === null) worker.kill()
  })
  const job = { id: 'local-child', rev: 1 }
  const ask = async message => {
    const reply = once(worker, 'message')
    worker.send(message)
    return (await reply)[0]
  }
  const ack = await ask('cancel')
  assert.equal(ack, 'accepted')
  assert.equal(cancel(job, ack, null).process, 'unknown')
  assert.equal(await ask('probe'), 'alive')
  const exited = once(worker, 'exit')
  worker.send('finish')
  assert.deepEqual(await exited, [0, null])
  assert.equal(cancel(job, ack, { ...job, running: worker.exitCode === null }).process, 'stopped')
})
