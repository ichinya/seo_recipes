/**
 * Real Workers-runtime conformance gate; run `npm ci && npm run test:runtime`.
 * Node owns two real HTTP fixtures and assertions. Only workerd executes fetch()
 * and Request. No fetchMock, custom fetch implementation, or cloud deployment.
 *
 * Contract: https://developers.cloudflare.com/workers/runtime-apis/request/#redirect-handling
 * Opt-in: https://developers.cloudflare.com/workers/configuration/compatibility-flags/#reject-redirects-in-fetch
 * The compatibility date stays fixed so the opt-in flag is the only difference.
 */
import assert from "node:assert/strict";
import { once } from "node:events";
import { createServer } from "node:http";
import { createRequire } from "node:module";
import test from "node:test";
import { Log, LogLevel, Miniflare } from "miniflare";

const require = createRequire(import.meta.url);
const VERSIONS = {
  miniflare: require("miniflare/package.json").version,
  workerd: require("workerd/package.json").version,
};
const COMPATIBILITY_DATE = "2026-07-01";
const REDIRECT_STATUSES = [301, 302, 303, 307, 308];
const SYNTHETIC_HEADERS = {
  authorization: "Bearer synthetic-runtime-test-token",
  cookie: "fixture_session=synthetic-runtime-test-cookie",
  "x-api-key": "synthetic-runtime-test-api-key",
};

// This source executes INSIDE workerd, including Request construction and fetch.
const WORKER_SOURCE = `
const fixtureHeaders = ${JSON.stringify(SYNTHETIC_HEADERS)};
export default {
  async fetch(incoming, env) {
    let stage = "input";
    let sourceMode = null;
    let copyMode = null;
    const incomingMode = incoming.redirect;
    try {
      const inheritIncoming = incoming.headers.get("x-fixture-operation") === "incoming";
      const command = inheritIncoming ? { url: incoming.url } : await incoming.json();
      const url = new URL(command.url);
      if (url.protocol !== "http:" || url.hostname !== "localhost" ||
          ![env.ORIGIN_A, env.ORIGIN_B].includes(url.origin)) {
        throw new Error("Only this run's localhost fixture origins are allowed");
      }
      if (command.operation === "defaults") {
        return Response.json({ incomingMode, defaultMode: new Request(url).redirect });
      }
      const init = {
        method: command.method || "GET",
        headers: fixtureHeaders,
      };
      if (init.method === "POST") init.body = "synthetic-fixture-payload";
      const deadline = AbortSignal.timeout(2000);
      let response;
      if (inheritIncoming) {
        stage = "fetch";
        response = await fetch(incoming, { signal: deadline });
      } else if (command.operation === "construct-error") {
        stage = "construct";
        const request = new Request(url, { ...init, redirect: "error" });
        return Response.json({ outcome: "constructed", mode: request.redirect });
      } else if (command.operation === "request") {
        stage = "construct";
        const source = new Request(url, { ...init, redirect: command.sourceRedirect });
        sourceMode = source.redirect;
        const copy = new Request(source);
        copyMode = copy.redirect;
        const overrides = { signal: deadline };
        if (command.overrideRedirect !== undefined) overrides.redirect = command.overrideRedirect;
        stage = "fetch";
        response = await fetch(copy, overrides);
      } else {
        if (command.redirect !== undefined) init.redirect = command.redirect;
        stage = "fetch";
        response = await fetch(url, { ...init, signal: deadline });
      }
      const result = {
        outcome: "response", status: response.status,
        location: response.headers.get("location"), incomingMode, sourceMode, copyMode,
      };
      await response.body?.cancel();
      return Response.json(result);
    } catch (error) {
      // Names and stages only; no headers, response bodies, or secret-bearing URLs.
      return Response.json({ outcome: "error", name: error.name, stage,
        incomingMode, sourceMode, copyMode });
    }
  },
};
`;

async function within(promise, milliseconds, label) {
  let timer;
  try {
    return await Promise.race([
      promise,
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error(`${label} timed out after ${milliseconds}ms`)), milliseconds);
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

async function fixtures(t) {
  const cases = new Map();
  const unexpected = [];
  const origins = {};
  let sequence = 0;
  const servers = [];
  t.after(async () => {
    for (const server of servers) {
      server.closeAllConnections();
      await within(new Promise((resolve, reject) => {
        server.close((error) => error ? reject(error) : resolve());
      }), 3000, "HTTP fixture cleanup");
    }
    assert.deepEqual(unexpected, [], "No request may escape the registered fixture routes");
  });

  for (const name of ["a", "b"]) {
    const server = createServer((request, response) => {
      request.resume();
      const url = new URL(request.url, "http://localhost");
      const row = cases.get(url.searchParams.get("case"));
      const isInitial = name === "a" && url.pathname === "/start";
      const isTarget = url.pathname === "/target";
      if (!row || (!isInitial && !isTarget)) {
        unexpected.push({ origin: name, path: url.pathname });
        response.writeHead(404).end();
        return;
      }
      const event = { origin: name, method: request.method, headers: request.headers };
      (isInitial ? row.initial : row.target).push(event);
      if (isTarget) {
        response.writeHead(200, { "content-type": "text/plain" }).end("fixture target");
        return;
      }
      const headers = { "cache-control": "no-store" };
      if (row.withLocation) headers.location = row.location;
      response.writeHead(row.status, headers).end(row.status === 200 ? "fixture initial" : undefined);
    });
    // Both servers bind IPv4 loopback only. URLs use localhost, different ports.
    server.listen(0, "127.0.0.1");
    servers.push(server);
    await within(once(server, "listening"), 3000, "HTTP fixture startup");
    origins[name] = `http://localhost:${server.address().port}`;
  }

  return {
    origins,
    add(status, destination = "cross", withLocation = true) {
      const id = String(++sequence);
      const targetOrigin = destination === "same" ? origins.a : origins.b;
      const row = {
        status, withLocation, initial: [], target: [],
        url: `${origins.a}/start?case=${id}`,
        location: `${targetOrigin}/target?case=${id}`,
        targetOrigin: destination === "same" ? "a" : "b",
      };
      cases.set(id, row);
      return row;
    },
  };
}

async function runtime(t, local, enableFlag) {
  let started = false;
  const moduleConfig = (name, contents, env) => ({
    name, compatibilityDate: COMPATIBILITY_DATE,
    compatibilityFlags: enableFlag ? ["fetch_redirect_error"] : [],
    manifest: {
      mainModule: "worker.mjs",
      modulesRoot: process.cwd(),
      modules: { "worker.mjs": { type: "esm", contents } },
    },
    env,
  });
  const mf = new Miniflare({
    host: "127.0.0.1",
    port: 0,
    cf: false,
    log: new Log(LogLevel.NONE),
    telemetry: { enabled: false },
    enableDevRegistry: false,
    workers: [
      {
        config: moduleConfig("redirect-test", WORKER_SOURCE, {
          ORIGIN_A: { type: "text", value: local.origins.a },
          ORIGIN_B: { type: "text", value: local.origins.b },
        }),
        dev: { outboundService: { type: "worker", worker: "loopback" } },
      },
      {
        // Miniflare 5 exposes native network restrictions as an env binding.
        // Return each response unchanged so only the tested worker follows redirects.
        config: moduleConfig("loopback", `
          export default {
            fetch(request, env) {
              return env.LOCAL.fetch(request, { redirect: "manual" });
            }
          };
        `, { LOCAL: { type: "network", allow: ["127.0.0.1/32"] } }),
      },
    ],
  });
  t.after(async () => {
    try {
      await within(mf.dispose(), 5000, "Workers runtime cleanup");
    } catch (error) {
      // Miniflare can repeat its startup rejection during dispose(). Preserve
      // the original startup failure; successful starts must clean up normally.
      if (started || error.code !== "ERR_RUNTIME_FAILURE") throw error;
    }
  });
  t.diagnostic(`Miniflare ${VERSIONS.miniflare}; workerd ${VERSIONS.workerd}; compatibilityDate=${COMPATIBILITY_DATE}; flag=${enableFlag ? "fetch_redirect_error" : "off"}`);
  try {
    await within(mf.ready, 10000, "Workers runtime startup");
    started = true;
  } catch (error) {
    if (/No such compatibility flag:\s*fetch_redirect_error/.test(error.message)) {
      throw new Error(
        `UNSUPPORTED_WORKERS_RUNTIME: workerd ${VERSIONS.workerd} (Miniflare ${VERSIONS.miniflare}) does not recognise fetch_redirect_error. ` +
        "Enabled-mode conformance assertions were NOT RUN. Install and pin a supporting runtime, update the lockfile, and rerun this gate; keep compatibilityDate=2026-07-01 and the explicit flag.\n" +
        error.message,
        { cause: error },
      );
    }
    throw error;
  }
  return mf;
}

async function execute(mf, row, command = {}) {
  const response = await within(mf.dispatchFetch("http://localhost/__conformance", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ url: row.url, ...command }),
    signal: AbortSignal.timeout(3500),
  }), 4000, "Worker test request");
  assert.equal(response.status, 200, "Worker harness must return its own observation");
  return response.json();
}

function assertHits(row, initial, target) {
  assert.equal(row.initial.length, initial, "initial origin hit counter");
  assert.equal(row.target.length, target, "redirect target hit counter across BOTH origins");
  for (const event of row.initial) {
    for (const [header, value] of Object.entries(SYNTHETIC_HEADERS)) {
      assert.equal(event.headers[header], value, `initial origin received synthetic ${header}`);
    }
  }
  for (const event of row.target) assert.equal(event.origin, row.targetOrigin);
}

test("flag off: legacy Workers semantics and real HTTP fixture controls", { timeout: 30000 }, async (t) => {
  const local = await fixtures(t);
  const mf = await runtime(t, local, false);

  await t.test("URL Request defaults to follow; incoming Request defaults to manual", async () => {
    const row = local.add(200);
    assert.deepEqual(await execute(mf, row, { operation: "defaults" }), {
      incomingMode: "manual", defaultMode: "follow",
    });
    assertHits(row, 0, 0);
  });
  await t.test("HTTP 200 reaches the real initial origin", async () => {
    const row = local.add(200);
    assert.equal((await execute(mf, row)).status, 200);
    assertHits(row, 1, 0);
  });
  await t.test("default follow reaches a different localhost origin", async () => {
    const row = local.add(302);
    assert.equal((await execute(mf, row)).status, 200);
    assertHits(row, 1, 1);
  });
  await t.test("existing Request and new Request(existing) inherit manual", async () => {
    const row = local.add(302);
    const result = await execute(mf, row, { operation: "request", sourceRedirect: "manual" });
    assert.equal(result.sourceMode, "manual");
    assert.equal(result.copyMode, "manual");
    assert.equal(result.status, 302);
    assert.equal(result.location, row.location);
    assertHits(row, 1, 0);
  });
  await t.test("fetch overrides an existing Request's manual mode", async () => {
    const row = local.add(302);
    const result = await execute(mf, row, {
      operation: "request", sourceRedirect: "manual", overrideRedirect: "follow",
    });
    assert.equal(result.copyMode, "manual");
    assert.equal(result.status, 200);
    assertHits(row, 1, 1);
  });
  await t.test("fetch(incomingRequest) preserves manual without a redirect override", async () => {
    const row = local.add(302);
    const response = await within(mf.dispatchFetch(row.url, {
      headers: { ...SYNTHETIC_HEADERS, "x-fixture-operation": "incoming" },
      signal: AbortSignal.timeout(3500),
    }), 4000, "Incoming Request inheritance");
    const result = await response.json();
    assert.equal(result.incomingMode, "manual");
    assert.equal(result.status, 302);
    assertHits(row, 1, 0);
  });
  await t.test("new Request redirect:error throws before any network request", async () => {
    const row = local.add(200);
    const result = await execute(mf, row, { operation: "construct-error" });
    assert.equal(result.outcome, "error");
    assert.equal(result.name, "TypeError");
    assert.equal(result.stage, "construct");
    assertHits(row, 0, 0);
  });
  for (const status of [200, ...REDIRECT_STATUSES, 304]) {
    await t.test(`fetch redirect:error rejects before HTTP ${status} is requested`, async () => {
      const row = local.add(status);
      const result = await execute(mf, row, { redirect: "error" });
      assert.equal(result.outcome, "error");
      assert.equal(result.name, "TypeError");
      assert.equal(result.stage, "fetch");
      assertHits(row, 0, 0);
    });
  }
});

test("fetch_redirect_error: enabled Workers runtime conformance gate", { timeout: 45000 }, async (t) => {
  const local = await fixtures(t);
  const mf = await runtime(t, local, true); // Unsupported is a failure, never skip/pass.

  for (const status of [200, 304]) {
    for (const withLocation of [true, false]) {
      for (const method of status === 200 ? ["GET", "POST"] : ["GET"]) {
        await t.test(`${method} HTTP ${status}, Location=${withLocation}: returned, target untouched`, async () => {
          const row = local.add(status, "cross", withLocation);
          const result = await execute(mf, row, { method, redirect: "error" });
          assert.equal(result.outcome, "response");
          assert.equal(result.status, status);
          assert.equal(row.initial[0]?.method, method);
          assertHits(row, 1, 0);
        });
      }
    }
  }
  for (const status of REDIRECT_STATUSES) {
    for (const destination of ["same", "cross"]) {
      for (const withLocation of [true, false]) {
        for (const method of ["GET", "POST"]) {
          await t.test(`${method} ${status}, ${destination} origin, Location=${withLocation}: TypeError, hits=1/0`, async () => {
            const row = local.add(status, destination, withLocation);
            const result = await execute(mf, row, { method, redirect: "error" });
            assert.equal(result.outcome, "error");
            assert.equal(result.name, "TypeError");
            assert.equal(result.stage, "fetch");
            assert.equal(row.initial[0]?.method, method);
            assertHits(row, 1, 0);
          });
        }
      }
    }
    await t.test(`existing Request error mode survives copying and fetch for HTTP ${status}`, async () => {
      const row = local.add(status);
      const result = await execute(mf, row, { operation: "request", sourceRedirect: "error" });
      assert.equal(result.sourceMode, "error");
      assert.equal(result.copyMode, "error");
      assert.equal(result.outcome, "error");
      assert.equal(result.name, "TypeError");
      assert.equal(result.stage, "fetch");
      assertHits(row, 1, 0);
    });
  }
  await t.test("explicit manual overrides an existing Request error mode", async () => {
    const row = local.add(302);
    const result = await execute(mf, row, {
      operation: "request", sourceRedirect: "error", overrideRedirect: "manual",
    });
    assert.equal(result.copyMode, "error");
    assert.equal(result.status, 302);
    assert.equal(result.location, row.location);
    assertHits(row, 1, 0);
  });
});
