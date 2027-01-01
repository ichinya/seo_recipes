// Optional read-only check of the published schema, independent of the offline model.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { pathToFileURL } from 'node:url'

const expected = '931195dde4999f9b4dd9cf61cd93086eabeb8eab666bc1e63a00f47dded5bb1d'
const inputs = {
  'application.saveEnvironment': ['applicationId', 'env', 'buildArgs', 'buildSecrets', 'createEnvFile'],
  'compose.saveEnvironment': ['composeId', 'env'],
  'application.cancelDeployment': ['applicationId'],
  'compose.cancelDeployment': ['composeId'],
  'application.killBuild': ['applicationId'],
  'compose.killBuild': ['composeId'],
  'deployment.killProcess': ['deploymentId'],
}

export function checkSchema(bytes) {
  const sha256 = createHash('sha256').update(bytes).digest('hex')
  assert.equal(sha256, expected, 'expected the pinned Dokploy openapi.json bytes')
  const { openapi, paths } = JSON.parse(bytes.toString('utf8'))
  assert.equal(openapi, '3.1.0')
  for (const [name, required] of Object.entries(inputs)) {
    const operation = paths['/' + name].post
    const body = operation.requestBody.content['application/json'].schema
    assert.deepEqual(body.required, required)
    assert.deepEqual(Object.keys(body.properties), required)
    assert.deepEqual(operation.parameters ?? [], [])
  }
  return { sha256, openapi, paths: Object.keys(paths).length, checked: Object.keys(inputs), live: 'NOTRUN' }
}

// Node 24.0 and 24.1 do not expose import.meta.main.
if (import.meta.main ?? (process.argv[1] && pathToFileURL(process.argv[1]).href === import.meta.url)) {
  if (process.argv.length !== 3) throw new Error('Supply one local openapi.json file')
  console.log(JSON.stringify(checkSchema(readFileSync(process.argv[2])), null, 2))
}
