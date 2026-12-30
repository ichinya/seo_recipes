// Copy next to @cloudflare/artifacts@0.2.0. Only built-in demo data is used.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createHash } from 'node:crypto'
import { createMockArtifactsTransport } from '@cloudflare/artifacts/mock'
import { createReadOnlyArtifactsClient } from '@cloudflare/artifacts/server'

const sdk = createReadOnlyArtifactsClient({ transport: createMockArtifactsTransport() })
const repo = sdk.repo('acme-agents', 'agent-checkout-app')
assert.equal(repo.createToken, undefined)
assert.equal(sdk.createRepo, undefined)
const started = performance.now()
const refs = await repo.refs()
const view = await repo.snapshot('refs/heads/main')
assert.equal(view.hash, refs.branches.find(b => b.name === 'main').hash)
assert.ok(refs.tags.length && refs.branches.length > 1)
const paths = await view.listFilePaths({maxEntries: 30})
const first = await view.listCommits({limit: 1, offset: 0})
const next = await view.listCommits({limit: 1, offset: first.items.length})
assert.ok(first.hasMore)
assert.notEqual(first.items[0].hash, next.items[0].hash)
assert.equal(first.items[0].hash, view.hash)
const changes = await repo.commitDiff(view.hash)
assert.ok(changes)
const tree = await repo.tree({ref: view.hash})
const path = 'README.md'
const blob = tree.find(x => x.name === path)
const bytes = await repo.blobBytes(blob.hash)
const source = await repo.fileText({ref: view.hash, path, maxBytes: 65536})
assert.equal(new TextDecoder().decode(bytes), source)
assert.ok(paths.includes(path))
await assert.rejects(view.getFile(path, {maxBytes: 1}))
const digest = createHash('sha256').update(bytes).digest('hex')

function preview(data, truncated) {
  if (truncated || Buffer.byteLength(data) > 65536) return 'partial'
  if (data.includes('\0') || data.startsWith('version https://git-lfs.github.com/spec/v1')) return 'metadata'
  return 'text/plain'
}
assert.equal(preview('version https://git-lfs.github.com/spec/v1',false),'metadata')
assert.equal(preview('\0',false),'metadata')
assert.equal(preview('<b>demo</b>',false),'text/plain')
assert.equal(preview('x'.repeat(65537),false),'partial')
assert.equal(preview('abc',true),'partial')
assert.equal(preview('я'.repeat(32769),false),'partial')
const elapsedMs = performance.now()-started

// Only server-verified session data may enter this handler. No catch-all SDK proxy.
const origin = 'https://reader.example'
const resource = '/acme-agents/' + repo.name + '/' + view.hash + '/' + path
const grant = {subject:'reader', resource, expires:200}
let reads = 0
async function serve(request, session, now) {
  const headers = {'Cache-Control':'private, no-store', 'X-Content-Type-Options':'nosniff',
                   'Content-Type':'text/plain; charset=utf-8'}
  const reply = (status, body=null) => new Response(body, {status, headers})
  if (!session || session.subject !== grant.subject || session.resource !== resource ||
      !Number.isFinite(session.expires) || !(session.expires > now)) return reply(403)
  if (request.method !== 'GET') return reply(405)
  if (request.url !== origin + resource || request.headers.get('Origin') !== origin) return reply(403)
  reads++
  const file = await repo.fileText({ref:view.hash, path, maxBytes:65536})
  if (typeof file !== 'string' || preview(file,false) !== 'text/plain') return reply(422)
  if (createHash('sha256').update(file).digest('hex') !== digest) return reply(409)
  return reply(200, file)
}
const request = (url=resource, method='GET', caller=origin) =>
  new Request(origin + url, {method, headers:{Origin:caller}})
const warm = await serve(request(), grant, 100)
assert.equal(warm.status, 200)
assert.equal(warm.headers.get('Cache-Control'), 'private, no-store')
assert.equal(warm.headers.get('X-Content-Type-Options'), 'nosniff')
assert.equal(await warm.text(), source)
const denied = [
  [request(), null], [request(), {...grant,subject:'second'}],
  [request(), {...grant,expires:100}], [request(), {...grant,expires:'unknown'}],
  [request(), {...grant,resource:'/other'}],
  [request(resource,'GET','https://other.example'), grant],
  [request(resource,'PUT'), grant,405], [request('/tokens','POST'),grant,405],
  ...[resource.replace(repo.name,'other'),resource.replace(view.hash,'main'),
    resource.replace(path,'report.json'),resource.replace(path,'page.html'),
    resource.replace(path,'..%2fprivate'),resource+'?offset=-1','/history','/raw','/refs']
    .map(url=>[request(url),grant])
]
for (const [req, session, expected=403] of denied) {
  const response = await serve(req, session, 100)
  assert.equal(response.status, expected)
  assert.equal(await response.text(), '')
}
assert.equal(reads, 1)
const times = []
let delivered = 0
for (let i=0; i<100; i++) {
  const start = performance.now()
  const response = await serve(request(), grant, 100)
  assert.equal(response.status, 200)
  delivered += (await response.arrayBuffer()).byteLength
  times.push(performance.now()-start)
}
times.sort((a,b)=>a-b)
assert.equal(delivered, bytes.byteLength*100)
const benchmark = {requests:times.length, delivered, p50_ms:times[49], p95_ms:times[94],
  denied:denied.length, deniedReads:reads-1-times.length, failed:0, retries:0}
// Mirror only the public mock README. Local history is deliberately independent.
const dir = mkdtempSync(join(tmpdir(), 'demo-objects-'))
const env = { ...process.env, GIT_CONFIG_NOSYSTEM:'1', GIT_CONFIG_GLOBAL:join(dir,'empty'),
  GIT_AUTHOR_NAME:'Example', GIT_AUTHOR_EMAIL:'local@example.org',
  GIT_COMMITTER_NAME:'Example', GIT_COMMITTER_EMAIL:'local@example.org',
  GIT_AUTHOR_DATE:'2026-12-01T00:00:00Z', GIT_COMMITTER_DATE:'2026-12-01T00:00:00Z' }
for (const key of ['GIT_DIR','GIT_WORK_TREE','GIT_OBJECT_DIRECTORY','GIT_INDEX_FILE',
  'GIT_COMMON_DIR','GIT_ALTERNATE_OBJECT_DIRECTORIES','GIT_CONFIG_COUNT']) delete env[key]
function git(args, input) {
  return execFileSync('git',['-c','core.hooksPath='+join(dir,'disabled'),...args],
    {cwd:dir,env,input,windowsHide:true})
}
try {
  git(['init','--bare','-q','--initial-branch=main','--object-format=sha1'])
  const write = data => git(['hash-object','-w','--stdin'], data).toString().trim()
  const readme = write(bytes)
  const binary = write(Buffer.from([0,1,2]))
  function version(report, parent) {
    const tree = git(['mktree'],
      '100644 blob '+readme+'\tREADME.md\n100644 blob '+binary+'\timage.bin\n100644 blob '+
      write(report)+'\treport.json\n').toString().trim()
    return git(['commit-tree',tree,...(parent ? ['-p',parent] : []),'-m','Lab']).toString().trim()
  }
  const original = version('{"status":"pending"}')
  const updated = version('{"status":"checked"}', original)
  for (const [ref, id] of [['heads/main',original],['heads/baseline',original]]) {
    git(['update-ref','refs/'+ref,id])
  }
  git(['tag','-a','v1',original,'-m','Initial'])
  const pinned = git(['rev-parse','refs/heads/main']).toString().trim()
  git(['update-ref','refs/heads/main',updated,original])
  assert.equal(git(['cat-file','-t','refs/tags/v1']).toString().trim(),'tag')
  assert.equal(git(['show',pinned+':report.json']).toString(),'{"status":"pending"}')
  assert.equal(git(['show','main:report.json']).toString(),'{"status":"checked"}')
  assert.equal(git(['diff','--name-only',original,updated]).toString().trim(),'report.json')
  assert.deepEqual(git(['show',updated+':README.md']),Buffer.from(bytes))
  assert.equal(git(['for-each-ref','--format=%(refname)']).toString().trim().split('\n').length,3)
  console.log(JSON.stringify({mock:true,commit:view.hash,blob:blob.hash,digest,
    paths:paths.length,branches:refs.branches.length,tags:refs.tags.length,
    historyPages:2,elapsedMs,benchmark,billedOperations:null,local:{readme,original,updated}}))
} finally {
  rmSync(dir,{recursive:true,force:true})
}
