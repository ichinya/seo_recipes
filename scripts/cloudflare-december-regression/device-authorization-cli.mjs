import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { resolve } from 'node:path';
import { pollDeviceGrant } from './device-authorization.mjs';

// The only transport is a local sequence: this command cannot contact an OAuth server.
export async function replayScenario(fixture, scenario) {
  let time = 0;
  const calls = [];
  const events = [];
  const result = await pollDeviceGrant({
    deviceResponse: { ...fixture.deviceResponse, ...scenario.deviceOverride },
    clientId: fixture.request.clientId,
    tokenEndpoint: fixture.request.metadata.token_endpoint,
    now: () => time,
    wait: async ms => { time += ms; },
    onEvent: event => events.push(event),
    transport: async () => {
      const reply = scenario.replies[calls.length];
      calls.push(time);
      if (!reply) throw new Error('Fixture replies exhausted');
      if (reply.timeout) { const error = new Error('Synthetic timeout'); error.code = 'ETIMEDOUT'; throw error; }
      return reply;
    },
  });
  // Deliberate allowlist: never spread result (it may contain an access token).
  return { id: scenario.id, state: result.state, pollsAt: calls, events, liveQualification: 'NOTRUN' };
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    const raw = readFileSync(process.argv[2] ?? new URL('./device-2026-12-21.json', import.meta.url));
    if (raw.length > 1024 * 1024) throw new Error('Fixture too large');
    const fixture = JSON.parse(raw);
    if (fixture.synthetic !== true || !Array.isArray(fixture.scenarios) || fixture.scenarios.length > 100) throw new Error('Synthetic corpus required');
    const reports = [];
    for (const scenario of fixture.scenarios) reports.push(await replayScenario(fixture, scenario));
    process.stdout.write(JSON.stringify({ synthetic: true, reports, liveQualification: 'NOTRUN' }, null, 2) + '\n');
  } catch {
    process.stderr.write('Invalid offline device-flow fixture.\n');
    process.exitCode = 1;
  }
}
