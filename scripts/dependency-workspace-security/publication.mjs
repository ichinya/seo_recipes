import { checkManifest } from './audit.mjs'

// Small, deterministic admission limits for the recipe's synthetic batches.
// They do not measure or bound a matcher's runtime or retained cache.
export const batchLimits = Object.freeze({
  maxPatterns: 16, maxCandidates: 4096,
  maxPatternBytes: 256, maxPathBytes: 4096, maxTotalBytes: 1024 * 1024,
})

export function checkMatchBatch(patterns, candidates, limits = batchLimits) {
  if (!limits || typeof limits !== 'object' || Array.isArray(limits) ||
      Object.keys(limits).length !== Object.keys(batchLimits).length ||
      Object.entries(batchLimits).some(([key, ceiling]) =>
        !Number.isSafeInteger(limits[key]) || limits[key] <= 0 || limits[key] > ceiling)) {
    throw new Error('Invalid batch limits')
  }
  if (!Array.isArray(patterns) || !patterns.length || patterns.length > limits.maxPatterns ||
      !Array.isArray(candidates) || candidates.length > limits.maxCandidates) {
    throw new Error('Batch count limit')
  }
  let bytes = 0
  for (const [items, maximum] of [[patterns, limits.maxPatternBytes], [candidates, limits.maxPathBytes]]) {
    for (const item of items) {
      if (typeof item !== 'string' || !item.length || item.length > maximum || item.includes('\0')) {
        throw new Error('Invalid batch string')
      }
      const size = Buffer.byteLength(item, 'utf8')
      if (size > maximum) throw new Error('Batch string byte limit')
      bytes += size
      if (bytes > limits.maxTotalBytes) throw new Error('Batch total byte limit')
    }
  }
  return { patterns: patterns.length, candidates: candidates.length, bytes }
}

function literalPaths(paths) {
  if (!Array.isArray(paths)) throw new Error('Invalid publication paths')
  for (const path of paths) {
    if (typeof path !== 'string' || !path || /[\x00-\x1f\x7f\\:]/.test(path) ||
        path.split('/').some(part => !part || part === '.' || part === '..')) {
      throw new Error('Invalid publication paths')
    }
  }
}

// Check the glob output independently of its ignore callback. Inputs are
// canonical relative paths, not filesystem objects or URL-encoded routes.
export function checkPublication(expected, observed, excludedDirectories) {
  for (const paths of [expected, observed, excludedDirectories]) {
    checkMatchBatch(['literal-publication-list'], paths)
  }
  for (const paths of [expected, observed, excludedDirectories]) literalPaths(paths)
  if (!excludedDirectories.length || excludedDirectories.length > 32 ||
      new Set(excludedDirectories).size !== excludedDirectories.length) {
    throw new Error('Invalid excluded directories')
  }
  const comparison = checkManifest(expected, observed)
  const excluded = [...new Set([...expected, ...observed])].filter(path =>
    excludedDirectories.some(dir => path === dir || path.startsWith(dir + '/'))).sort()
  return {
    accepted: excluded.length === 0 && Object.values(comparison).every(paths => paths.length === 0),
    ...comparison, excluded,
  }
}
