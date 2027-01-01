import { readFileSync } from 'node:fs'

// Maintainer advisory ranges verified on 2027-01-01. Upper bounds are exclusive.
const advisories = [
  ['vite-plus', 'CVE-2026-162118', [['0.1.0', '1.12.0']]],
  ['glob', 'CVE-2026-162270', [['10.4.0', '15.0.5']]],
  ['glob', 'CVE-2026-162268', [['9.2.0', '15.0.14']]],
  ['minimatch', 'CVE-2026-162208', [['11.0.0', '11.0.23']]],
  ['@isaacs/nonrecursive-glob-match', 'CVE-2026-162208', [['1.0.1', '1.1.11']]],
  ['ws', 'CVE-2026-162250', [
    ['2.0.0', '5.2.10'], ['6.0.0', '6.2.9'],
    ['7.0.0', '7.5.16'], ['8.0.0', '8.23.4'],
  ]],
  ['vite-plus', 'CVE-2026-162119', [['0.2.2', '1.11.1']]],
  ['vite-plus', 'CVE-2026-162180', [['1.2.0', '1.11.1']]],
  ['tar', 'CVE-2026-162048', [['8.0.0', '8.1.5']]],
]
const auditedNames = new Set(advisories.map(([name]) => name))

function release(value) {
  if (typeof value !== 'string' || !/^(?:0|[1-9]\d{0,5})(?:\.(?:0|[1-9]\d{0,5})){2}$/.test(value)) return null
  return value.split('.').map(Number)
}

function atLeast(v, floor) {
  const minimum = release(floor)
  for (let i = 0; i < 3; i++) {
    if (v[i] !== minimum[i]) return v[i] > minimum[i]
  }
  return true
}

export function classify(name, version) {
  const v = release(version)
  return advisories.filter(([pkg]) => name === pkg).map(([, cve, ranges]) => {
    let status = 'UNKNOWN'
    if (v) {
      status = ranges.some(([start, fixed]) => atLeast(v, start) && !atLeast(v, fixed))
        ? 'AFFECTED' : !atLeast(v, ranges[0][0]) ? 'BELOW_RANGE' : 'AT_OR_ABOVE_FIX'
    }
    return { cve, status }
  })
}

export function inventory(lock) {
  if (![2, 3].includes(lock?.lockfileVersion) || !lock.packages ||
      Array.isArray(lock.packages) || typeof lock.packages !== 'object' ||
      !Object.hasOwn(lock.packages, '')) throw new Error('Unsupported or incomplete npm lock')
  const rows = []
  for (const [location, entry] of Object.entries(lock.packages)) {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) throw new Error('Invalid entry')
    const name = entry.name ?? location.split('node_modules/').at(-1)
    if (name !== 'vite' && !auditedNames.has(name)) continue
    const version = release(entry.version) ? entry.version : null
    rows.push({ location, name, version, checks: classify(name, version) })
  }
  return rows
}

// Evidence must come from an independent review, never from project settings.
export function reviewWorkspace(evidence) {
  const reasons = []
  if (evidence.trustedRevision !== true) reasons.push('REVISION')
  if (evidence.pnp !== 'absent' && evidence.pnp !== 'reviewed-in-project') reasons.push('PNP')
  if (evidence.registry !== 'approved-external') reasons.push('REGISTRY')
  if (evidence.manager !== 'independently-pinned') reasons.push('MANAGER')
  if (evidence.npmEnvironment !== 'external-allowlist') reasons.push('ENVIRONMENT')
  if (evidence.configScope !== 'per-project') reasons.push('CONFIG')
  if (evidence.cacheScope !== 'per-project') reasons.push('CACHE')
  if (evidence.isolated !== true) reasons.push('ISOLATION')
  if (classify('vite-plus', evidence.globalVp).some(r => r.status !== 'AT_OR_ABOVE_FIX')) reasons.push('VP')
  return reasons
}

// Compare literal, relative artifact paths with a separately approved list.
// Neither list is expanded as patterns or opened on the filesystem.
export function checkManifest(expected, observed) {
  for (const paths of [expected, observed]) {
    if (!Array.isArray(paths) || paths.some(p => typeof p !== 'string' ||
        p.includes('\\') || p.split('/').some(s => !s || s === '.' || s === '..'))) {
      throw new Error('Invalid path list')
    }
  }
  const required = new Set(expected)
  if (!required.size || required.size !== expected.length) throw new Error('Invalid reference')
  const seen = new Set()
  const repeated = new Set()
  for (const path of observed) {
    if (seen.has(path)) repeated.add(path)
    seen.add(path)
  }
  return {
    missing: expected.filter(p => !seen.has(p)).sort(),
    unexpected: [...seen].filter(p => !required.has(p)).sort(),
    repeated: [...repeated].sort(),
  }
}

export function manifestDeclarations(pkg) {
  const declarations = []
  for (const section of ['dependencies', 'devDependencies', 'peerDependencies', 'optionalDependencies']) {
    for (const [name, spec] of Object.entries(pkg[section] ?? {})) {
      const target = typeof spec === 'string'
        ? /^npm:((?:@[^/\s]+\/)?[^@\s]+)(?:@.*)?$/.exec(spec.trim())?.[1] : null
      if (auditedNames.has(name) || auditedNames.has(target)) {
        declarations.push({ section, name })
      }
    }
  }
  return declarations
}

// Fixed paths in a trusted checkout. No package resolution, hooks or network.
const roots = ['', 'scripts/browser-run-seo-audit/', 'scripts/workers-fetch-redirect-security/']
const extra = ['scripts/domutils-compat/', 'scripts/recipe-checks/worker/']

export function snapshot() {
  const read = path => JSON.parse(readFileSync(new URL('../../' + path, import.meta.url), 'utf8'))
  const manifests = [...roots, ...extra].map(root => {
    const path = root + 'package.json'
    const pkg = read(path)
    return { path, managerDeclared: Object.hasOwn(pkg, 'packageManager'), declarations: manifestDeclarations(pkg) }
  })
  const locks = roots.map(root => {
    const path = root + 'package-lock.json'
    return { path, rows: inventory(read(path)) }
  })
  return { manifests, locks, globalVp: 'UNKNOWN', workspaceTrust: 'NOT_EVALUATED' }
}

if (import.meta.main) {
  const report = snapshot()
  console.log(JSON.stringify(report, null, 2))
  if (report.locks.some(lock => lock.rows.some(row =>
    row.checks.some(c => c.status === 'AFFECTED' || c.status === 'UNKNOWN')))) process.exitCode = 1
}
