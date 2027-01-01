import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import test from 'node:test'
import { createReader } from './artifact-reader.mjs'

const origin = 'https://reader.example'
const ref = 'a'.repeat(40)
const path = 'report.json'
const expected = Buffer.from('{"status":"pending"}')
const config = {origin, namespace:'demo', repo:'sample', ref, path, subject:'reader'}
const digest = bytes => createHash('sha256').update(bytes).digest('hex')

test('standalone Git example keeps the old report after the branch moves', () => {
  const script = fileURLToPath(new URL('./artifacts.mjs', import.meta.url))
  const result = JSON.parse(execFileSync(process.execPath,[script,'--git'],{
    encoding:'utf8', windowsHide:true, timeout:60000
  }))
  const {original,updated,blob,benchmark} = result.local
  assert.equal(result.mock,false)
  assert.equal(result.binding,'NOTRUN')
  assert.notEqual(original,updated)
  assert.match(blob,/^[a-f0-9]{40}$/)
  assert.equal(benchmark.resource,`/demo/sample/${original}/report.json`)
  assert.equal(benchmark.sha256,digest(expected))
  assert.equal(benchmark.delivered,100*expected.length)
  assert.equal(benchmark.denials.revision,403)
  assert.equal(benchmark.deniedReads,0)
})

function fixture(bytes = expected, read = async () => bytes) {
  const { resource, serve } = createReader({...config, sha256:digest(bytes)}, read)
  const grant = {subject:'reader', resource, expires:200}
  const request = (url=resource, method='GET', headers={Origin:origin}) =>
    new Request(origin + url, {method, headers})
  const get = () => serve(request(), grant, 100)
  return { resource, serve, request, grant, get }
}

async function empty(response, status) {
  assert.equal(response.status, status)
  assert.equal(response.headers.get('Cache-Control'), 'private, no-store')
  assert.equal(response.headers.get('Access-Control-Allow-Origin'), null)
  assert.equal(await response.text(), '')
}

test('only an immutable root file and HTTPS origin may be configured', () => {
  for (const change of [{ref:'main'}, {ref:ref.slice(1)}, {repo:'..'}, {namespace:'x/y'},
    {path:'sub/report.json'}, {path:'%2e'}, {sha256:'unknown'}, {origin:'http://reader.example'}]) {
    assert.throws(() => createReader({...config,sha256:digest(expected),...change}, async () => expected),
      TypeError)
  }
})

test('recheck the server grant after a warm read, before any storage access', async () => {
  let reads = 0
  const { resource, serve, grant, request, get } = fixture(expected, async params => {
    reads++
    assert.deepEqual(params, {ref, path, maxBytes:65536})
    return expected
  })
  const warm = await get()
  assert.equal(warm.status, 200)
  assert.deepEqual(Buffer.from(await warm.arrayBuffer()), expected)
  for (const session of [null, {}, {...grant,subject:'second'}, {...grant,resource:'/other'},
    {...grant,expires:'300'}, {...grant,expires:Infinity}, {...grant,expires:99}]) {
    await empty(await serve(request(),session,100),403)
  }
  for (const now of [200, 201, NaN, undefined]) await empty(await serve(request(),grant,now),403)
  await empty(await serve(request(resource,'GET',{Origin:origin,'X-User':'reader'}),null,100),403)
  for (const headers of [{}, {Origin:'null'}, {Origin:'https://other.example'}]) {
    await empty(await serve(request(resource,'GET',headers),grant,100),403)
  }
  assert.equal(reads, 1)
})

test('browser GET without Origin requires same-origin metadata and a valid grant', async () => {
  let reads = 0
  const {resource, serve, request, grant} = fixture(expected, async () => { reads++; return expected })
  const from = headers => request(resource, 'GET', headers)
  const own = {'Sec-Fetch-Site':'same-origin'}
  assert.equal((await serve(from(own),grant,100)).status,200)
  await empty(await serve(from(own),null,100),403)
  await empty(await serve(from(own),grant,grant.expires),403)
  for (const site of ['same-site','cross-site','none','unknown','']) {
    await empty(await serve(from({'Sec-Fetch-Site':site}),grant,100),403)
    await empty(await serve(from({'Sec-Fetch-Site':site,Origin:origin}),grant,100),403)
  }
  for (const other of ['null','','https://other.example']) {
    await empty(await serve(from({...own,Origin:other}),grant,100),403)
  }
  assert.equal(reads,1)
})

test('deny every other route, repository, commit, file and verb without reading', async () => {
  let reads = 0
  const { resource, serve, grant, request } = fixture(expected, async () => { reads++; return expected })
  for (const url of ['/repos','/tree','/history','/raw','/tokens',resource+'?offset=1',
    resource.replace('/demo/', '/other/'),resource.replace('/sample/', '/other/'),
    resource.replace(ref, 'b'.repeat(40)),resource.replace(ref,'main'),
    resource.replace(path,'README.md'),resource.replace(path,'..%2fother')]) {
    await empty(await serve(request(url),grant,100),403)
  }
  for (const method of ['HEAD','PUT','POST','DELETE','OPTIONS']) {
    await empty(await serve(request(resource,method),grant,100),405)
  }
  assert.equal(reads, 0)
})

test('verify raw bytes before serving text and withhold a changed or unavailable result', async () => {
  await empty(await fixture(expected,async () => Buffer.from('{"status":"checked"}')).get(),409)
  await empty(await fixture(expected,async () => null).get(),502)
  await empty(await fixture(expected,async () => { throw new Error('private details') }).get(),502)
  const html = Buffer.from('\uFEFF<b>demo</b>')
  const response = await fixture(html).get()
  assert.equal(response.status, 200)
  assert.equal(response.headers.get('Content-Type'), 'text/plain; charset=utf-8')
  assert.equal(response.headers.get('X-Content-Type-Options'), 'nosniff')
  assert.equal(response.headers.get('Cache-Control'), 'private, no-store')
  assert.deepEqual(Buffer.from(await response.arrayBuffer()), html)
})

test('reject binary, non-UTF-8, LFS and oversized data even with a matching digest', async () => {
  for (const bytes of [Buffer.from([0]),Buffer.from([0xff]),
    Buffer.from('version https://git-lfs.github.com/spec/v1\n')]) {
    await empty(await fixture(bytes).get(),422)
  }
  const exact = Buffer.from('я'.repeat(32768))
  assert.equal((await fixture(exact).get()).status,200)
  await empty(await fixture(Buffer.concat([exact,Buffer.from('x')])).get(),413)
})
