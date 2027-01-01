import { strict as assert } from 'node:assert'
import { test } from 'node:test'
import { batchLimits, checkMatchBatch, checkPublication } from './publication.mjs'

const approved = ['index.html', 'sitemap.xml', 'draft-public/about.html', 'assets[old]/site.css']
const excluded = ['draft', 'backups', 'internal[private]']

test('publication gate rejects a private descendant even if it entered the approved list', () => {
  const leaked = 'internal[private]/notes.json'
  const result = checkPublication([...approved, leaked], [...approved, leaked], excluded)
  assert.equal(result.accepted, false)
  assert.deepEqual(result.unexpected, [])
  assert.deepEqual(result.excluded, [leaked])
})

test('independent manifest catches ignored root, nested files, omissions and duplicates', () => {
  const result = checkPublication(approved, ['index.html', 'index.html',
    'sitemap.xml', 'draft', 'draft/deep/notes.md', 'backups/site.zip'], excluded)
  assert.equal(result.accepted, false)
  assert.deepEqual(result.excluded, ['backups/site.zip', 'draft', 'draft/deep/notes.md'])
  assert.deepEqual(result.missing, ['assets[old]/site.css', 'draft-public/about.html'])
  assert.deepEqual(result.repeated, ['index.html'])
})

test('literal path boundaries preserve public siblings and bracket names', () => {
  const result = checkPublication(approved, [...approved].reverse(), excluded)
  assert.deepEqual(result, { accepted: true, missing: [], unexpected: [], repeated: [], excluded: [] })
})

test('ambiguous and malformed paths cannot be treated as publishable output', () => {
  for (const path of ['../draft/a', 'safe/../draft/a', '/draft/a', 'draft\\a',
    'draft//a', './draft/a', 'C:/draft/a', 'draft/\0a', 'draft/line\nbreak']) {
    assert.throws(() => checkPublication(approved, [...approved, path], excluded), /Invalid/)
  }
  for (const list of [[], ['draft', 'draft'], [null], ['draft/'], new Array(1),
    Array.from({ length: 33 }, (_, i) => 'excluded-' + i)]) {
    assert.throws(() => checkPublication(approved, approved, list), /Invalid/)
  }
})

test('batch admission measures UTF-8 bytes, not character count', () => {
  const limits = { ...batchLimits, maxPatternBytes: 8, maxPathBytes: 8, maxTotalBytes: 16 }
  assert.deepEqual(checkMatchBatch(['*.md'], ['я.md'], limits), { patterns: 1, candidates: 1, bytes: 9 })
  assert.throws(() => checkMatchBatch(['*.md'], ['яяяяя'], limits), /byte limit/)
  assert.throws(() => checkMatchBatch(['*.md'], ['file.md', 'page.md'], limits), /total byte limit/)
})

test('admission rejects excessive counts and unknown budgets before matcher invocation', () => {
  let matcherCalls = 0
  const run = (patterns, candidates, limits) => {
    checkMatchBatch(patterns, candidates, limits)
    matcherCalls++
  }
  const limits = { ...batchLimits, maxPatterns: 1, maxCandidates: 2 }
  for (const args of [[['a', 'b'], ['x'], limits], [['*'], ['a', 'b', 'c'], limits],
    [['*'], ['a'], { ...limits, maxTotalBytes: NaN }],
    [['*'], ['a'], { ...limits, maxPathBytes: Infinity }],
    [['*'], ['a'], { maxCandidates: 2 }],
    [['*'], ['a'], { ...limits, unexpected: 1 }],
    [['*'], new Array(1), limits]]) {
    assert.throws(() => run(...args))
  }
  assert.equal(matcherCalls, 0)
  run(['*'], ['one', 'two'], limits)
  assert.equal(matcherCalls, 1)
})

test('a rejected batch does not poison the next job or approve a partial manifest', () => {
  assert.throws(() => checkMatchBatch(['*.md'], ['x'.repeat(batchLimits.maxPathBytes + 1)]))
  assert.deepEqual(checkMatchBatch(['*.md'], ['readme.md']), { patterns: 1, candidates: 1, bytes: 13 })
  assert.equal(checkPublication(approved, approved.slice(0, 1), excluded).accepted, false)
  assert.equal(checkPublication(approved, approved, excluded).accepted, true)
})
