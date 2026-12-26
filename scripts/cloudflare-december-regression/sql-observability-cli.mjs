import { open } from 'node:fs/promises';
import { createSqlCollector, reviewObservabilityAccess } from './sql-observability.mjs';
import { reviewWarpConditionalAccess } from './warp-conditional-access.mjs';

try {
  const [path, ...extra] = process.argv.slice(2);
  if (!path || extra.length) throw new Error('Expected one local JSON');
  const handle = await open(path, 'r');
  let bytes;
  try {
    const stat = await handle.stat();
    if (!stat.isFile() || stat.size > 4_194_304) throw new Error('Input limit');
    const buffer = Buffer.alloc(4_194_305);
    const result = await handle.read(buffer, 0, buffer.length, 0);
    if (result.bytesRead > 4_194_304) throw new Error('Input limit');
    bytes = buffer.subarray(0, result.bytesRead);
  } finally { await handle.close(); }
  const corpus = JSON.parse(bytes.toString('utf8'));
  if (corpus.schemaVersion !== 1 || corpus.mode !== 'OFFLINE_SYNTHETIC' || !Array.isArray(corpus.sqlCases) || corpus.sqlCases.length > 128 || !Array.isArray(corpus.permissionCases) || corpus.permissionCases.length > 128) throw new Error('Invalid corpus');
  const id = sample => { if (!/^[a-z0-9-]{1,80}$/.test(sample?.id ?? '')) throw new Error('Invalid case id'); return sample.id; };
  const sql = await Promise.all(corpus.sqlCases.map(async sample => {
    const caseId = id(sample);
    const principal = corpus.profiles?.[sample.profile];
    // Deliberately generated dummy credential; no environment credentials are read.
    const collector = createSqlCollector({ principal, token: `offline-fixture-${sample.profile}`, transport: async () => structuredClone(sample.response) });
    return { id: caseId, ...await collector.collect({ ...structuredClone(corpus.baseQuery), ...structuredClone(sample.changes) }) };
  }));
  const permissions = corpus.permissionCases.map(sample => ({ id: id(sample), ...reviewObservabilityAccess({ principal: corpus.profiles?.[sample.profile], operation: sample.operation, accountId: sample.accountId ?? corpus.baseQuery.context.configuredAccountId, zoneId: sample.zoneId ?? null, zoneInventory: corpus.baseQuery.zoneInventory }) }));
  process.stdout.write(`${JSON.stringify({ sql, permissions, warp: reviewWarpConditionalAccess(corpus.warpBase), action: 'REPORT_ONLY', providerQualification: 'NOT_RUN' }, null, 2)}\n`);
} catch {
  process.stderr.write('Expected one offline synthetic SQL/Observability JSON file (maximum 4 MiB). No network or permission changes.\n');
  process.exitCode = 1;
}
