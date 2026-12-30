// Run against the disposable Sample.server.vue fixture described in the recipe.
import assert from 'node:assert/strict'
import test from 'node:test'
const base = 'http://127.0.0.1:39761'
const get = (path, method='GET') => fetch(base + path, {method,redirect:'error',signal:AbortSignal.timeout(5000)})

test('Nuxt SSR emits a fresh CSP nonce and the island HTML', async () => {
  const values = new Set()
  for (let i=0; i<2; i++) {
    const response = await get('/')
    assert.equal(response.status,200)
    const nonce = response.headers.get('content-security-policy')?.match(/'nonce-([^']+)'/)?.[1]
    assert.ok(nonce)
    const html = await response.text()
    assert.match(html, /<p>Island preview<\/p>/)
    const scripts = html.match(/<script\b[^>]*>/g)
    assert.ok(scripts?.length)
    for (const tag of scripts) if (!tag.includes('type="application/json"')) assert.ok(tag.includes('nonce="' + nonce + '"'))
    values.add(nonce)
  }
  assert.equal(values.size,2)
})
test('Sample island GET and rejected POST', async () => {
  const html = await (await get('/')).text()
  const key = html.match(/"Sample_[\w-]+"/)?.[0]
  assert.ok(key)
  const path = '/__nuxt_island/' + JSON.parse(key) + '.json'
  const response = await get(path)
  assert.equal(response.status,200)
  assert.equal((await response.json()).html,'<p>Island preview</p>')
  assert.equal((await get(path,'POST')).status,405)
})
