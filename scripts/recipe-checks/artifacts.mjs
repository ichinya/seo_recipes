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

// Application admission policy. Never expose a raw transport to the reader.
function authorize(request, now) {
  return request.repo === repo.name && request.rev === view.hash &&
    request.path === path && request.expires > now && request.offset === 0 &&
    request.origin === 'https://reader.example' && request.method === 'GET'
}
const approved = {repo:repo.name, rev:view.hash, path, expires:200, offset:0,
                  origin:'https://reader.example', method:'GET'}
assert.equal(authorize(approved, 100), true)
for (const delta of [{repo:'other'}, {path:'../private'}, {path:'page.html'}, {rev:'main'},
                     {expires:99}, {origin:'https://other.example'}, {method:'PUT'}, {offset:-1}]) {
  assert.equal(authorize({...approved, ...delta},100), false)
}
function preview(data, truncated) {
  if (truncated || data.length > 65536) return 'partial'
  if (data.includes('\0') || data.startsWith('version https://git-lfs.github.com/spec/v1')) return 'metadata'
  return 'text/plain'
}
assert.equal(preview('version https://git-lfs.github.com/spec/v1',false),'metadata')
assert.equal(preview('\0',false),'metadata')
assert.equal(preview('<b>demo</b>',false),'text/plain')
assert.equal(preview('x'.repeat(65537),false),'partial')
assert.equal(preview('abc',true),'partial')
const elapsedMs = performance.now()-started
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
  for (const [ref, id] of [['heads/main',updated],['heads/baseline',original],['tags/v1',original]]) {
    git(['update-ref','refs/'+ref,id])
  }
  assert.equal(git(['diff','--name-only',original,updated]).toString().trim(),'report.json')
  assert.deepEqual(git(['show',updated+':README.md']),Buffer.from(bytes))
  assert.equal(git(['for-each-ref','--format=%(refname)']).toString().trim().split('\n').length,3)
  console.log(JSON.stringify({mock:true,commit:view.hash,blob:blob.hash,digest,
    paths:paths.length,branches:refs.branches.length,tags:refs.tags.length,
    historyPages:2,elapsedMs,billedOperations:null,local:{readme,original,updated}}))
} finally {
  rmSync(dir,{recursive:true,force:true})
}
