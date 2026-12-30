/** Explicit operator command. `plan` performs no network or credential reads.
 * `start` may create a billable remote crawl; `resume` never resubmits it.
 */
import { readFile, writeFile, rename } from 'node:fs/promises';
import { createCrawlClient, prepareCrawl, collectCrawl } from './crawl.mjs';

async function readJson(path, maxBytes = 65536) {
  const body = await readFile(path, 'utf8');
  if (Buffer.byteLength(body) > maxBytes) throw new Error('Local JSON limit');
  return JSON.parse(body);
}
async function checkpoint(path, state) {
  // Same-directory rename keeps an existing valid checkpoint until replacement.
  await writeFile(`${path}.next`, `${JSON.stringify(state, null, 2)}\n`, { flag: 'wx', mode: 0o600 });
  await rename(`${path}.next`, path);
}

try {
  const [command, configPath, statePath, ...extra] = process.argv.slice(2);
  if (!['plan', 'start', 'resume', 'cancel'].includes(command) || !configPath || extra.length || (command === 'plan' ? statePath !== undefined : !statePath)) throw new Error('Invalid command');
  const plan = prepareCrawl(await readJson(configPath));
  if (command === 'plan') {
    console.log(JSON.stringify({ operation: 'plan_only', request: plan.request, localLimits: plan.limits, ownership: 'PROVIDER_CHECK_REQUIRED', liveQualification: 'NOTRUN' }, null, 2));
  } else {
    const accountId = process.env.SEO_CRAWL_ACCOUNT_ID;
    const client = createCrawlClient({ accountId, apiToken: process.env.SEO_CRAWL_API_TOKEN });
    let state;
    if (command === 'start') {
      state = { schemaVersion: 1, accountId, request: plan.request, state: 'submission_started', jobId: null };
      // Never overwrite an earlier/ambiguous job or submit before a writable checkpoint exists.
      await writeFile(statePath, `${JSON.stringify(state, null, 2)}\n`, { flag: 'wx', mode: 0o600 });
      const started = await client.start(plan);
      state = { ...state, ...started };
      await checkpoint(statePath, state);
      if (started.state !== 'created') {
        console.log(JSON.stringify(started, null, 2));
        process.exitCode = 2;
      }
    } else {
      state = await readJson(statePath, 1048576);
      if (state.schemaVersion !== 1 || state.accountId !== accountId || !state.jobId || JSON.stringify(state.request) !== JSON.stringify(plan.request)) throw new Error('Checkpoint does not match account and request');
    }
    if (state.jobId) {
      const report = command === 'cancel' ? await client.cancel(plan, state.jobId) : await collectCrawl(client, plan, state.jobId);
      await checkpoint(statePath, { ...state, lastRun: report, state: report.state });
      console.log(JSON.stringify(report, null, 2));
      if (report.state !== 'collected') process.exitCode = 2;
    }
  }
} catch {
  // Do not echo raw provider failures, credentials, local paths or captured content.
  console.error('Crawl command failed. Check the configuration and private checkpoint; do not repeat an ambiguous start.');
  process.exitCode = 1;
}
