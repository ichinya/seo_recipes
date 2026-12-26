import { open } from 'node:fs/promises';
import { selectHostnameRoute, reviewHostnameConnection, reviewAlternativePaths, reviewRegionalSwitch } from './network-2026-12-21.mjs';

try {
  const [path, ...extra] = process.argv.slice(2);
  if (!path || extra.length) throw new Error('Expected one local JSON');
  const handle = await open(path, 'r');
  let bytes;
  try {
    // Read a bounded buffer even if the file grows after stat().
    const stat = await handle.stat();
    if (!stat.isFile() || stat.size > 4_194_304) throw new Error('Input limit');
    const buffer = Buffer.alloc(4_194_305);
    const result = await handle.read(buffer, 0, buffer.length, 0);
    if (result.bytesRead > 4_194_304) throw new Error('Input limit');
    bytes = buffer.subarray(0, result.bytesRead);
  } finally { await handle.close(); }
  const input = JSON.parse(bytes.toString('utf8'));
  if (!Array.isArray(input.routeQueries) || input.routeQueries.length > 256 || !Array.isArray(input.hostnameCases) || input.hostnameCases.length > 32) throw new Error('Invalid corpus');
  const report = {
    routes: input.routeQueries.map(hostname => ({ hostname, ...selectHostnameRoute(hostname, input.routeInventory) })),
    hostnameConnections: input.hostnameCases.map(sample => reviewHostnameConnection({ target: input.target, inventory: input.routeInventory, ...sample })),
    alternativePaths: reviewAlternativePaths(input.alternativePaths),
    regionalSwitch: reviewRegionalSwitch(input.regionalSwitch),
    action: 'REPORT_ONLY', providerQualification: 'NOTRUN'
  };
  process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
} catch {
  process.stderr.write('Expected one local normalized network JSON file (maximum 4 MiB). No network or settings changes.\n');
  process.exitCode = 1;
}
