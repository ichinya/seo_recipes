import { readFile } from 'node:fs/promises';
import { analyzePrecursor, compareBotSnapshots } from './bot-analytics.mjs';

try {
  const [path] = process.argv.slice(2);
  if (!path || process.argv.length !== 3) throw new Error('Usage');
  const buffer = await readFile(path);
  if (buffer.byteLength > 4_194_304) throw new Error('Input too large');
  const input = JSON.parse(buffer.toString('utf8'));
  const report = {
    precursor: analyzePrecursor(input.precursor),
    botScoreDrift: compareBotSnapshots(input.before, input.after, input.threshold)
  };
  process.stdout.write(`${JSON.stringify(report, null, 2)}\n`);
} catch {
  process.stderr.write('Expected one local normalized JSON file (maximum 4 MiB); no network or settings changes.\n');
  process.exitCode = 1;
}
