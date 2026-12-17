import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { after, before, mock, test } from "node:test";
import {
  inspectGraphqlResponse, websocketAttempt, diagnoseWebsocket, classifyTlsRequest,
  reviewFederatedTrust, fetchApprovedObject, reviewBasinExperiment,
} from "./contracts.mjs";

const fixtures = JSON.parse(await readFile(new URL("./fixtures.json", import.meta.url), "utf8"));
before(() => mock.method(globalThis, "fetch", () => { throw new Error("Network forbidden in offline regression"); }));
after(() => mock.restoreAll());

for (const fixture of fixtures.graphql) {
  test(`GraphQL: ${fixture.name}`, () => {
    const before = structuredClone(fixture.response);
    const result = inspectGraphqlResponse(fixture.response);
    assert.equal(result.state, fixture.state);
    assert.deepEqual(result.issues, fixture.issues);
    assert.deepEqual(result.migrations.map(value => value.kind), fixture.kinds);
    assert.deepEqual(result.response, before);
    assert.deepEqual(fixture.response, before);
    assert.notEqual(result.response, fixture.response);
    if (Array.isArray(before.extensions?.warnings)) {
      assert.deepEqual(result.migrations.map(value => value.warning), before.extensions.warnings);
    }
  });
}
test("GraphQL: adding warnings never rewrites data or errors", () => {
  const response = { data: { rows: [{ count: null }, { count: 0 }] }, errors: [{ message: "fixture" }] };
  const enriched = structuredClone(response);
  enriched.extensions = { warnings: fixtures.graphql.flatMap(fixture => Array.isArray(fixture.response.extensions?.warnings) ? fixture.response.extensions.warnings : []) };
  const result = inspectGraphqlResponse(enriched);
  assert.deepEqual(result.response.data, response.data);
  assert.deepEqual(result.response.errors, response.errors);
  result.response.data.rows[0].count = 9;
  assert.equal(enriched.data.rows[0].count, null);
  assert.equal(result.state, "partial");
});
test("GraphQL: invalid top-level response rejected", () => {
  for (const input of [null, [], "error"]) assert.throws(() => inspectGraphqlResponse(input), TypeError);
});

for (const fixture of fixtures.websocket_flags) {
  test(`WebSocket flag: ${fixture.name}`, () => {
    assert.deepEqual(websocketAttempt(fixture.surface, fixture.record), fixture.expected);
  });
}
for (const fixture of fixtures.websocket_diagnostics) {
  test(`WebSocket outcome: ${fixture.name}`, () => {
    assert.equal(diagnoseWebsocket(fixture.input).outcome, fixture.outcome);
  });
}
test("WebSocket: aggregate rows cannot impersonate a correlated request", () => {
  assert.throws(() => diagnoseWebsocket({ surface: "graphql", record: { isWebsocketUpgrade: 1 }, httpStatus: 101 }), TypeError);
  assert.throws(() => websocketAttempt("unknown-api", {}), TypeError);
});

for (const fixture of fixtures.tls) {
  test(`TLS: ${fixture.name}`, () => {
    const result = classifyTlsRequest(fixture.request);
    assert.equal(result.classification, fixture.classification);
    assert.equal(result.leg, "client_to_cloudflare");
    const present = Object.hasOwn(fixture.request.cf ?? {}, "tlsClientKeyExchangeGroup");
    assert.equal(result.present, present);
    assert.deepEqual(result.raw, present ? fixture.request.cf.tlsClientKeyExchangeGroup : null);
  });
}

for (const fixture of fixtures.federated_trust.cases) {
  test(`Federated trust checklist: ${fixture.name}`, () => {
    const policy = { ...fixtures.federated_trust.baseline, ...fixture.patch };
    assert.deepEqual(reviewFederatedTrust(policy, fixtures.federated_trust.expected), fixture.issues);
  });
}
for (const fixture of fixtures.federated_fetch.cases) {
  test(`Federated application guard: ${fixture.name}`, async () => {
    const calls = [];
    const binding = fixture.missing ? undefined : {
      getToken() { assert.fail("A federated fetch path must never request a raw token"); },
      async fetch(url, init) {
        calls.push({ url, init });
        if (fixture.throws) throw new Error("synthetic-sensitive-error-value");
        return new Response("synthetic body", { status: fixture.status ?? 200, headers: { Location: "https://outside.example.test/" } });
      },
    };
    const result = await fetchApprovedObject(binding, fixture.url, fixtures.federated_fetch.policy);
    assert.equal(result.kind, fixture.kind);
    assert.equal(calls.length, fixture.calls);
    assert.ok(!JSON.stringify(result).includes("synthetic-sensitive-error-value"));
    if (fixture.status) assert.equal(result.status, fixture.status);
    for (const call of calls) {
      assert.equal(call.url, "https://provider.example.test/fixtures/read-only.json");
      assert.deepEqual(call.init, { method: "GET", redirect: "manual", headers: { Accept: "application/json" } });
    }
  });
}

test("Federated application guard: either userinfo field prevents the fetch", async () => {
  for (const field of ["username", "password"]) {
    const target = new URL("https://provider.example.test/fixtures/read-only.json");
    target[field] = "example";
    const binding = { fetch() { assert.fail("A URL with userinfo must not reach the binding"); } };
    const result = await fetchApprovedObject(binding, target.href, fixtures.federated_fetch.policy);
    assert.equal(result.kind, "policy_rejected");
  }
});

for (const fixture of fixtures.basin.cases) {
  test(`Basin experiment gate: ${fixture.name}`, () => {
    const plan = { ...structuredClone(fixtures.basin.baseline), ...fixture.patch };
    Object.assign(plan.candidate, fixture.candidatePatch);
    assert.deepEqual(reviewBasinExperiment(plan), fixture.issues);
  });
}
test("Basin: restoration of an initially enabled warehouse is explicit", () => {
  const plan = { ...structuredClone(fixtures.basin.baseline), initialStatsEnabled: true, rollback: "restore_true" };
  assert.deepEqual(reviewBasinExperiment(plan), []);
});
