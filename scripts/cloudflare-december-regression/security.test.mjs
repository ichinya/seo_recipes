import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { attributeWafObservation, classifyNodeVersion, diagnoseHttpLatency, diagnoseWarpGeoip, reviewNodeRuntime, reviewTunnelPq, summarize499Cohort } from "./security.mjs";

const fixture = JSON.parse(readFileSync(new URL("./security-2026-12-19.json", import.meta.url), "utf8"));
globalThis.fetch = () => { throw new Error("Network forbidden in offline regression"); };

for (const item of fixture.nodeVersions) test(`Node CVE boundary: ${String(item.version)}`, () => {
  assert.equal(classifyNodeVersion(item.version), item.expected);
});

const runtime = {
  role: "public_node_runtime", runningVersion: "26.15.0", installedVersion: "26.15.1",
  processEvidence: "fixture-process-observation", observedAt: "2026-12-19T00:00:00Z",
};
test("new disk image and WAF cannot conceal an old running process", () => {
  const result = reviewNodeRuntime({ ...runtime, restarted: true, wafEnabled: true, httpOk: true, reverseProxy: "nginx" });
  assert.equal(result.running, "AFFECTED");
  assert.equal(result.affectedPublicRuntimeObserved, true);
  assert.ok(result.issues.includes("installed_fix_not_running"));
});
test("static build does not establish a public Node endpoint", () => {
  const result = reviewNodeRuntime({ ...runtime, role: "static_build" });
  assert.equal(result.running, "AFFECTED");
  assert.equal(result.scope, "BUILD_ONLY");
  assert.equal(result.affectedPublicRuntimeObserved, false);
});
test("fixed running binary is distinct from the installed binary", () => {
  const result = reviewNodeRuntime({ ...runtime, runningVersion: "26.15.1" });
  assert.deepEqual(result.issues, []);
  assert.equal(result.running, "FIXED");
});
test("unknown running version is preserved even if image tag is fixed", () => {
  const result = reviewNodeRuntime({ ...runtime, runningVersion: undefined });
  assert.equal(result.running, "UNKNOWN");
  assert.ok(result.issues.includes("running_version_unknown"));
});
test("unobserved process is not confirmed affected deployment", () => {
  assert.equal(reviewNodeRuntime({ ...runtime, processEvidence: null }).affectedPublicRuntimeObserved, false);
});
test("invalid evidence timestamp cannot certify process inventory", () => {
  const result = reviewNodeRuntime({ ...runtime, observedAt: "2026-02-30T00:00:00Z" });
  assert.ok(result.issues.includes("running_process_unverified"));
});

for (const item of fixture.wafObservations) test(`WAF: ${item.name}`, () => {
  const before = structuredClone(item.input);
  assert.equal(attributeWafObservation(item.input, fixture.wafInventory), item.expected);
  assert.deepEqual(item.input, before);
});
for (const item of fixture.benignResponses) test(`benign ${item.name}: content and status survive`, () => {
  if (item.contentType === "application/json") assert.equal(JSON.parse(item.body).status, "fixture-ok");
  assert.equal(attributeWafObservation({ httpStatus: item.status, expectedStatus: 200, contentMatches: item.body.includes(item.marker) }, []), "EXPECTED_RESPONSE");
});

function tunnelCase(name, expected, mutate, reason) {
  test(`Tunnel: ${name}`, () => {
    const input = structuredClone(fixture.tunnelBaseline);
    mutate(input);
    const before = structuredClone(input);
    const result = reviewTunnelPq(input);
    assert.equal(result.verdict, expected);
    if (reason) assert.ok([...result.failures, ...result.unknown].includes(reason), JSON.stringify(result));
    assert.deepEqual(input, before);
  });
}
tunnelCase("both declared replicas with fresh evidence", "PASS", () => {});
tunnelCase("old version in otherwise upgraded set", "FAIL", x => { x.replicas[1].version = "2026.12.1"; }, "replica-b:unsupported_version");
tunnelCase("calendar version compares numerically", "PASS", x => { x.replicas[0].version = "2027.1.0"; });
tunnelCase("invalid version never passes", "UNKNOWN", x => { x.replicas[0].version = "2026.13.2"; }, "replica-a:version_unknown");
tunnelCase("prerelease not inferred compatible", "UNKNOWN", x => { x.replicas[0].version += "-rc.1"; });
tunnelCase("one default replica prevents all-strict claim", "FAIL", x => { x.replicas[1].strictPq = false; }, "replica-b:strict_mode_not_enabled");
tunnelCase("flag missing remains unknown", "UNKNOWN", x => { delete x.replicas[0].strictPq; });
tunnelCase("HTTP green but handshake evidence missing", "UNKNOWN", x => { delete x.replicas[0].connection; }, "replica-a:fresh_connection_evidence_missing");
tunnelCase("old connection before restart is insufficient", "UNKNOWN", x => { x.replicas[0].connection.afterRestart = false; });
tunnelCase("key agreement does not prove authentication", "UNKNOWN", x => { delete x.replicas[0].connection.authentication; }, "replica-a:authentication_unknown");
tunnelCase("classical certificate with PQ KEX", "FAIL", x => { x.replicas[0].connection.authentication = "ECDSA"; }, "replica-a:authentication_mismatch");
tunnelCase("classical fallback violates strict mode", "FAIL", x => { x.replicas[0].connection.keyAgreement = "X25519"; }, "replica-a:keyAgreement_mismatch");
tunnelCase("blocked CA fetch separate from transport", "FAIL", x => { x.replicas[0].caFetch443 = false; }, "replica-a:ca_fetch_unconfirmed");
tunnelCase("open443 does not prove7844", "FAIL", x => { x.replicas[0].transport7844 = false; }, "replica-a:transport_unconfirmed");
tunnelCase("independent HTTP still required", "FAIL", x => { x.independentHttp = false; }, "independent_http_unconfirmed");
tunnelCase("incomplete inventory remains unknown", "UNKNOWN", x => { x.replicas.pop(); }, "replica_inventory_mismatch");
tunnelCase("duplicate replica cannot satisfy coverage", "UNKNOWN", x => { x.replicas[1] = structuredClone(x.replicas[0]); }, "replica_inventory_mismatch");
tunnelCase("disconnected replica cannot pass", "FAIL", x => { x.replicas[0].connection.connected = false; });
tunnelCase("unknown protocol remains unknown", "UNKNOWN", x => { x.replicas[0].protocol = "auto"; });
test("empty replica inventory cannot pass vacuously", () => assert.equal(reviewTunnelPq({ replicaIds: [], replicas: [], independentHttp: true }).verdict, "UNKNOWN"));

function warpCase(name, expected, mutate) {
  test(`WARP GeoIP: ${name}`, () => {
    const input = structuredClone(fixture.warpBaseline);
    mutate(input);
    const before = structuredClone(input);
    assert.deepEqual(diagnoseWarpGeoip(input), expected);
    assert.deepEqual(input, before);
  });
}
const warp = { transport: "AVAILABLE", geoip: "MISMATCH", incidentScope: "DEDICATED_EGRESS", incidentAttribution: "NOT_ESTABLISHED" };
warpCase("available HTTP does not prove geographic match", warp, () => {});
warpCase("PoP and client country never replace observed lookup", warp, x => { x.cloudflarePop = "HEL"; x.clientPhysicalCountry = "US"; });
warpCase("failed HTTP remains a separate observation", { ...warp, transport: "FAILED" }, x => { x.httpOk = false; });
warpCase("matching third-party classification", { ...warp, geoip: "MATCH" }, x => { x.lookup.country = "DE"; });
warpCase("lookup for other IP cannot be correlated", { ...warp, geoip: "UNKNOWN" }, x => { x.lookup.ip = "192.0.2.11"; });
warpCase("missing lookup is unknown", { ...warp, geoip: "UNKNOWN" }, x => { delete x.lookup; });
warpCase("consumer WARP outside incident scope", { ...warp, incidentScope: "OUTSIDE_REPORTED_SCOPE" }, x => { x.dedicatedEgress = false; });
warpCase("no egress-mode evidence", { ...warp, incidentScope: "UNKNOWN" }, x => { delete x.dedicatedEgress; });
warpCase("no expected location evidence", { ...warp, geoip: "UNKNOWN" }, x => { delete x.expectedEgressCountry; });
warpCase("lookup time missing", { ...warp, geoip: "UNKNOWN" }, x => { delete x.lookup.observedAt; });

const latency = { request: "CLIENT_CANCELLED", latency: "OVER_BUDGET", delivery: "BODY_STARTED", cache: "CACHE_SERVED", incidentCorrelation: "TEMPORAL_OVERLAP", cause: "UNKNOWN", operationOutcome: "UNKNOWN", automaticRetry: false };
function latencyCase(name, expected, mutate) {
  test(`HTTP latency: ${name}`, () => {
    const input = structuredClone(fixture.httpBaseline);
    mutate(input);
    assert.deepEqual(diagnoseHttpLatency(input), expected);
  });
}
latencyCase("HIT plus499 does not identify origin crash", latency, () => {});
latencyCase("temporal overlap is not cause", latency, x => { x.originIp = "192.0.2.20"; });
latencyCase("zero body bytes do not establish failed phase", { ...latency, delivery: "UNKNOWN" }, x => { x.bodyBytes = 0; });
latencyCase("missing timing is not zero latency", { ...latency, latency: "UNKNOWN" }, x => { delete x.ttfbMs; });
latencyCase("custom budget required", { ...latency, latency: "UNKNOWN" }, x => { delete x.ttfbBudgetMs; });
latencyCase("successful HTTP may still be slow", { ...latency, request: "HTTP_LOGGED" }, x => { x.edgeLogStatus = 200; });
latencyCase("cache miss not proof of origin attempt", { ...latency, cache: "OTHER_OR_UNKNOWN" }, x => { x.cacheStatus = "miss"; });
latencyCase("outside recorded window is not same incident", { ...latency, incidentCorrelation: "NOT_ESTABLISHED" }, x => { x.observedAt = "2026-12-19T00:00:00Z"; });
latencyCase("no incident interval not invented", { ...latency, incidentCorrelation: "NOT_ESTABLISHED" }, x => { delete x.incident; });
test("499 ratio uses weights in both numerator and denominator", () => {
  assert.deepEqual(summarize499Cohort(fixture.httpCohort), { cancellationRate: 0.1, weightedCancelled: 10, weightedTotal: 100, reason: null });
});
test("unsampled ratio uses eligible requests, not only cancellations", () => {
  assert.equal(summarize499Cohort({ ...fixture.httpCohort, sampling: "unsampled" }).cancellationRate, 0.5);
});
for (const [name, reason, mutate] of [
  ["filtered499-only export", "population_incomplete", x => { x.completePopulation = false; x.records = x.records.filter(r => r.edgeLogStatus === 499); }],
  ["empty population", "population_missing", x => { x.records = []; }],
  ["missing sampling model", "sampling_unknown", x => { delete x.sampling; }],
  ["missing one weight", "sample_interval_unknown", x => { delete x.records[1].sampleInterval; }],
  ["different cohort", "cohort_or_identity_mismatch", x => { x.records[1].cohort = "different-protocol"; }],
  ["duplicate ray", "duplicate_request", x => { x.records[1].rayId = x.records[0].rayId; }],
  ["unknown status not dropped", "status_unknown", x => { delete x.records[1].edgeLogStatus; }],
]) test(`499 ratio rejects ${name}`, () => {
  const input = structuredClone(fixture.httpCohort);
  mutate(input);
  const result = summarize499Cohort(input);
  assert.equal(result.cancellationRate, null);
  assert.equal(result.reason, reason);
});

warpCase("invalid IP is not a correlated lookup", { ...warp, geoip: "UNKNOWN" }, x => { x.observedEgressIp = "invalid-ip"; x.lookup.ip = "invalid-ip"; });
test("complete population with no499 has a real zero rate", () => {
  const input = structuredClone(fixture.httpCohort);
  input.records[0].edgeLogStatus = 200;
  assert.equal(summarize499Cohort(input).cancellationRate, 0);
});
