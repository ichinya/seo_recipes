// Run with --git for the standalone fixture. The optional SDK and simulator use synthetic data.
import assert from 'node:assert/strict'
import { execFile, execFileSync } from 'node:child_process'
import { promisify } from 'node:util'
import { setTimeout as delay } from 'node:timers/promises'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createHash, randomUUID } from 'node:crypto'
import { createReader } from './artifact-reader.mjs'

const origin = 'https://reader.example'
async function checkMock() {
  const { createMockArtifactsTransport } = await import('@cloudflare/artifacts/mock')
  const { createReadOnlyArtifactsClient } = await import('@cloudflare/artifacts/server')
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
  const elapsedMs = performance.now()-started
  const benchmark = await checkReader(repo, view.hash, path, bytes, next.items[0].hash)
  return {bytes, summary:{mock:true,commit:view.hash,blob:blob.hash,digest,
    paths:paths.length,branches:refs.branches.length,tags:refs.tags.length,
    historyPages:2,elapsedMs,benchmark}}
}

async function checkReader(reader, ref, file, expected, otherRef) {
  let reads = 0
  const sha256 = createHash('sha256').update(expected).digest('hex')
  const { resource, serve } = createReader({
    origin, namespace:reader.namespace, repo:reader.name, ref, path:file, sha256, subject:'reader'
  }, async params => {
    reads++
    return (await reader.raw(params)).bytes
  })
  const grant = {subject:'reader', resource, expires:200}
  const request = (url=resource, method='GET', caller=origin) =>
    new Request(origin + url, {method, headers:{Origin:caller}})
  const warm = await serve(request(), grant, 100)
  assert.equal(warm.status, 200)
  assert.equal(warm.headers.get('Cache-Control'), 'private, no-store')
  assert.equal(warm.headers.get('X-Content-Type-Options'), 'nosniff')
  assert.deepEqual(Buffer.from(await warm.arrayBuffer()), Buffer.from(expected))
  assert.equal(reads, 1)
  const warmReads = reads
  const denied = [
    ['anonymous',request(),null], ['secondUser',request(),{...grant,subject:'second'}],
    ['expired',request(),{...grant,expires:100}], ['badExpiry',request(),{...grant,expires:'unknown'}],
    ['wrongGrant',request(),{...grant,resource:'/other'}],
    ['origin',request(resource,'GET','https://other.example'),grant],
    ['write',request(resource,'PUT'),grant,405], ['tokens',request('/tokens','POST'),grant,405],
    ...Object.entries({
      namespace:resource.replace('/'+reader.namespace+'/', '/other/'),
      repo:resource.replace('/'+reader.name+'/', '/other/'),
      branch:resource.replace(ref,'main'), revision:resource.replace(ref,otherRef),
      sibling:resource.replace(file,file==='README.md' ? 'report.json' : 'README.md'),
      html:resource.replace(file,'page.html'), traversal:resource.replace(file,'..%2fprivate'),
      query:resource+'?offset=-1', history:'/history', raw:'/raw', refs:'/refs', repos:'/repos'
    }).map(([name,url])=>[name,request(url),grant])
  ]
  const denials = {}
  for (const [name,req,session,status=403] of denied) {
    const response = await serve(req, session, 100)
    assert.equal(response.status, status, name)
    assert.equal(await response.text(), '', name)
    assert.equal(reads, warmReads, name)
    denials[name] = response.status
  }
  const deniedReads = reads - warmReads
  const times = []
  let delivered = 0
  let failed = 0
  for (let i=0; i<100; i++) {
    const start = performance.now()
    const response = await serve(request(), grant, 100)
    const result = Buffer.from(await response.arrayBuffer())
    times.push(performance.now()-start)
    if (response.status !== 200 || !result.equals(expected)) failed++
    delivered += result.byteLength
  }
  times.sort((a,b)=>a-b)
  const retries = reads - warmReads - deniedReads - times.length
  assert.equal(failed, 0)
  assert.equal(retries, 0)
  return {resource, sha256, requests:times.length, delivered, p50_ms:times[49], p95_ms:times[94],
    denied:denied.length, deniedReads, denials, failed, retries}
}
const flags = process.argv.slice(2)
const gitOnly = flags.includes('--git')
if ((gitOnly && flags.length !== 1) || flags.some(flag=>!['--git','--binding','--tokens'].includes(flag))) {
  throw new Error('Use --git alone, or the SDK example with optional --binding and --tokens')
}
const {bytes, summary} = gitOnly
  ? {bytes:Buffer.from('# Local report\n'),summary:{mock:false}}
  : await checkMock()

// Local history is deliberately independent of the installed SDK.
const dir = mkdtempSync(join(tmpdir(), 'demo-objects-'))
const env = { ...process.env, GIT_CONFIG_NOSYSTEM:'1', GIT_CONFIG_GLOBAL:join(dir,'empty'),
  GIT_AUTHOR_NAME:'Example', GIT_AUTHOR_EMAIL:'local@example.org',
  GIT_COMMITTER_NAME:'Example', GIT_COMMITTER_EMAIL:'local@example.org',
  GIT_AUTHOR_DATE:'2026-12-01T00:00:00Z', GIT_COMMITTER_DATE:'2026-12-01T00:00:00Z' }
for (const key of ['GIT_DIR','GIT_WORK_TREE','GIT_OBJECT_DIRECTORY','GIT_INDEX_FILE',
  'GIT_COMMON_DIR','GIT_ALTERNATE_OBJECT_DIRECTORIES','GIT_CONFIG_COUNT']) delete env[key]
function git(args, input, maxBuffer = 1024 * 1024) {
  return execFileSync('git',['-c','core.hooksPath='+join(dir,'disabled'),...args],
    {cwd:dir,env,input,maxBuffer,windowsHide:true})
}
// Inspect Git advertisements only. Never send a token off the local simulator or follow a redirect.
async function checkTokens(GIT, handle, remote, updated) {
  const other = await GIT.create('other')
  const sibling = await GIT.get('other')
  assert.equal(await sibling.revokeToken(other.token), true)
  async function refs(url, token, service='git-upload-pack') {
    const target = new URL(url)
    if (target.origin !== remote.origin || target.username || target.password) {
      throw new Error('Unexpected simulator origin')
    }
    target.pathname += '/info/refs'
    target.searchParams.set('service',service)
    const response = await fetch(target, {
      headers:{Authorization:'Bearer '+token.plaintext}, redirect:'error', signal:AbortSignal.timeout(10000)
    })
    const data = await response.text()
    if (response.ok && url === remote) assert.ok(data.includes(updated+' refs/heads/main'))
    return response.status
  }
  const short = await handle.createToken('read',60)
  const active = await handle.createToken('read',300)
  try {
    assert.equal(short.scope, 'read')
    assert.equal(active.scope, 'read')
    const allowed = await refs(remote,short)
    const wrongRepo = await refs(other.remote,short)
    const writeService = await refs(remote,short,'git-receive-pack')
    assert.equal(await refs(remote,active), 200)
    assert.equal(await handle.revokeToken(active.id), true)
    const revoked = await refs(remote,active)
    const remaining = Date.parse(short.expiresAt) - Date.now()
    assert.ok(remaining > 0 && remaining <= 61000)
    await delay(remaining + 250)
    const expired = await refs(remote,short)
    const {tokens} = await handle.listTokens()
    assert.equal(tokens.find(t=>t.id===short.id)?.state, 'expired')
    assert.equal(tokens.find(t=>t.id===active.id)?.state, 'revoked')
    const observed = {allowed, wrongRepo, writeService, revoked, expired}
    assert.deepEqual(observed, {allowed:200, wrongRepo:401, writeService:403, revoked:401, expired:401})
    return observed
  } finally {
    await handle.revokeToken(short.id)
    await handle.revokeToken(active.id)
  }
}

// A test-only credential is generated in memory. The browser never receives this credential.
function workerFixture(ref, expected) {
  const key = randomUUID()
  const config = {origin,namespace:'demo',repo:'sample',ref,path:'report.json',subject:'reader',
    sha256:createHash('sha256').update(expected).digest('hex')}
  const contents = `
    import { createReader } from './artifact-reader.mjs'
    const config = ${JSON.stringify(config)}
    // The test harness issues this grant. The runtime clock starts with the request.
    const expires = ${Date.now()+120000}
    export default {
      async fetch(request,env) {
        if (request.headers.get('Authorization') !== 'Bearer ${key}') return new Response(null,{status:404})
        const {resource,serve} = createReader(config, async ({ref,path,maxBytes}) => {
          const repo = await env.GIT.get(config.repo)
          try {
            const file = await repo.readFile({ref,path})
            if (!file || file.size > maxBytes) throw new Error('Unavailable report')
            return new Uint8Array(await file.arrayBuffer())
          } finally {
            repo[Symbol.dispose]?.()
          }
        })
        return serve(request,{subject:config.subject,resource,expires},Date.now())
      }
    }`
  const modules = {
    'worker.mjs':{type:'esm',contents},
    'artifact-reader.mjs':{type:'esm',contents:readFileSync(new URL('./artifact-reader.mjs',import.meta.url),'utf8')}
  }
  async function check(mf,otherRef) {
    const url = origin+'/demo/sample/'+ref+'/report.json'
    const headers = {Authorization:'Bearer '+key,'Sec-Fetch-Site':'same-origin'}
    const missing = await mf.dispatchFetch(url)
    const allowed = await mf.dispatchFetch(url,{headers})
    assert.equal(allowed.status,200)
    assert.deepEqual(Buffer.from(await allowed.arrayBuffer()),expected)
    const wrong = await mf.dispatchFetch(url.replace(ref,otherRef),{headers})
    const foreign = await mf.dispatchFetch(url,{headers:{...headers,'Sec-Fetch-Site':'same-site'}})
    for (const response of [missing,wrong,foreign]) assert.equal(await response.text(),'')
    const statuses = {missing:missing.status, allowed:allowed.status, wrongRef:wrong.status, foreign:foreign.status}
    assert.deepEqual(statuses,{missing:404,allowed:200,wrongRef:403,foreign:403})
    return statuses
  }
  return {modules,check}
}

async function localBinding(original, updated) {
  const { Miniflare } = await import('miniflare')
  const { createReadOnlyArtifactsClient } = await import('@cloudflare/artifacts/server')
  const expected = git(['show',original+':report.json'])
  const fixture = workerFixture(original,expected)
  const mf = new Miniflare({
    host:'127.0.0.1', port:0, cf:false, telemetry:{enabled:false}, enableDevRegistry:false,
    workers:[{config:{
      name:'fixture', compatibilityDate:'2026-12-01',
      manifest:{mainModule:'worker.mjs', modulesRoot:dir, modules:fixture.modules},
      env:{GIT:{type:'artifacts',namespace:'demo'}}
    }}]
  })
  try {
    const { GIT } = await mf.getBindings()
    // Only the harness seeds the emulator. No token or binding goes to the reader.
    const seed = await GIT.create('sample')
    const url = new URL(seed.remote)
    assert.equal(url.protocol, 'http:')
    assert.equal(url.hostname, '127.0.0.1')
    assert.ok(url.port && !url.username && !url.password)
    const child = Object.fromEntries(Object.entries(env).filter(([key]) =>
      /^(PATH|SYSTEMROOT|WINDIR|TEMP|TMP|GIT_CONFIG_GLOBAL|GIT_CONFIG_NOSYSTEM)$/i.test(key)))
    await promisify(execFile)('git', ['-c','core.hooksPath='+join(dir,'disabled'),
      '-c','http.followRedirects=false','-c','http.proxy=','push',seed.remote,
      'refs/heads/main','refs/heads/baseline','refs/tags/v1'], {
      cwd:dir, timeout:15000, windowsHide:true, env:{
        ...child, GIT_TERMINAL_PROMPT:'0', GIT_CONFIG_COUNT:'1', GIT_CONFIG_KEY_0:'http.extraHeader',
        GIT_CONFIG_VALUE_0:'Authorization: Bearer '+seed.token
      }
    })
    const handle = await GIT.get('sample')
    assert.equal(await handle.revokeToken(seed.token), true)
    const worker = await fixture.check(mf,updated)
    const tokens = process.argv.includes('--tokens') ? await checkTokens(GIT, handle, url, updated) : 'NOTRUN'
    const refs = await handle.listRefs({limit:2})
    assert.equal(refs.head.hash, updated)
    assert.ok(refs.cursor)
    const tail = await handle.listRefs({limit:2,cursor:refs.cursor})
    assert.ok(!tail.cursor)
    assert.deepEqual([...refs.refs,...tail.refs].map(ref=>ref.name).sort(),
      ['refs/heads/baseline','refs/heads/main','refs/tags/v1'])
    await assert.rejects(handle.listRefs({cursor:'invalid'}), {code:'INVALID_INPUT'})
    const history = await handle.log({ref:updated,limit:1,offset:0})
    const older = await handle.log({ref:updated,limit:1,offset:1})
    assert.deepEqual([...history,...older].map(item=>item.hash),[updated,original])
    const root = await handle.readCommit(updated)
    assert.equal(root.treeHash,git(['rev-parse',updated+'^{tree}']).toString().trim())
    const tree = await handle.readTree(root.treeHash)
    assert.deepEqual(tree.map(item=>item.name).sort(),['README.md','image.bin','report.json'])
    for (const entry of tree) {
      const file = await handle.readBlob(entry.hash)
      assert.deepEqual(Buffer.from(await file.arrayBuffer()),git(['show',updated+':'+entry.name]))
    }
    for (const ref of [original,updated]) {
      const file = await handle.readFile({ref,path:'report.json'})
      assert.equal(await file.text(),git(['show',ref+':report.json']).toString())
    }
    // Repository-wide checks belong to the fixture setup, outside the single-file reader.
    const audit = createReadOnlyArtifactsClient({namespaces:{demo:GIT}}).repo('demo','sample')
    const diff = await audit.commitDiff(updated)
    assert.equal(diff.parent.hash, original)
    assert.equal(diff.truncated, false)
    assert.deepEqual(diff.files.map(file=>file.path), ['report.json'])
    const [report] = diff.files
    assert.equal(report.oldHash,git(['rev-parse',original+':report.json']).toString().trim())
    assert.equal(report.newHash,git(['rev-parse',updated+':report.json']).toString().trim())
    const limited = await audit.commitDiff(original,{maxFiles:1})
    assert.equal(limited.truncated, true)
    assert.equal(limited.omittedFiles, 2)
    const small = await audit.commitDiff(updated,{maxBlobBytes:1})
    assert.equal(small.truncated, false)
    assert.equal(small.files[0].kind, 'too_large')

    // Expose only one file of the original revision to the viewer. No token, list or write methods.
    const calls = {get:0, readFile:0}
    const scoped = {
      async get(name) {
        calls.get++
        assert.equal(name, 'sample')
        return {
          readFile(params) {
            calls.readFile++
            assert.deepEqual(params, {ref:original, path:'report.json'})
            return handle.readFile(params)
          }
        }
      }
    }
    const client = createReadOnlyArtifactsClient({namespaces:{demo:scoped}})
    const reader = client.repo('demo','sample')
    assert.equal(reader.createToken, undefined)
    const benchmark = await checkReader(reader, original, 'report.json', expected, updated)
    assert.deepEqual(calls, {get:101, readFile:101})
    return {refPages:2,historyPages:2,blobs:tree.length,reports:2,benchmark,calls,tokens,worker,cloud:'NOTRUN',
      diff:{changed:report.path, omitted:limited.omittedFiles, overLimit:small.files[0].kind}}
  } finally {
    await mf.dispose()
  }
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
  const local = {readme,original,updated}
  if (gitOnly) {
    const report = pinned+':report.json'
    local.blob = git(['rev-parse',report]).toString().trim()
    const expected = Buffer.from('{"status":"pending"}')
    local.benchmark = await checkReader({
      namespace:'demo', name:'sample',
      raw({ref,path,maxBytes}) {
        assert.equal(ref+':'+path,report)
        return {bytes:git(['cat-file','blob',ref+':'+path],undefined,maxBytes)}
      }
    },pinned,'report.json',expected,updated)
  }
  const binding = flags.some(arg=>['--binding','--tokens'].includes(arg))
    ? await localBinding(original,updated) : 'NOTRUN'
  console.log(JSON.stringify({...summary,binding,billedOperations:null,local}))
} finally {
  rmSync(dir,{recursive:true,force:true})
}
