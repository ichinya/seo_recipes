/** Review normalized, redacted observations. No network, exploit or vendor API.
 * Output describes supplied evidence, never automatic approval for deployment.
 */
import { isIP } from "node:net";
const object = value => value !== null && typeof value === "object" && !Array.isArray(value);
const text = value => typeof value === "string" && value.length > 0;
const instant = value => typeof value === "string" && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(value) &&
  Number.isFinite(Date.parse(value)) && new Date(value).toISOString().slice(0, 19) === value.slice(0, 19);
const laterOrEqual = (value, threshold) => {
  for (let i = 0; i < threshold.length; i++) {
    if (value[i] !== threshold[i]) return value[i] > threshold[i];
  }
  return true;
};

/** CVE-2026-143945 only. UNKNOWN does not mean safe or unsupported. */
export function classifyNodeVersion(raw) {
  if (typeof raw !== "string" || raw.trim() !== raw) return "UNKNOWN";
  const stable = /^v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/.exec(raw);
  if (stable) {
    const version = stable.slice(1).map(Number);
    if (!version.every(Number.isSafeInteger)) return "UNKNOWN";
    if ([22, 24].includes(version[0])) return "NOT_AFFECTED";
    if (version[0] === 26) return laterOrEqual(version, [26, 15, 1]) ? "FIXED" : "AFFECTED";
    return "UNKNOWN";
  }
  const alpha = /^v?27\.0\.0-alpha\.0\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/.exec(raw);
  if (!alpha) return "UNKNOWN";
  const components = alpha.slice(1).map(Number);
  if (!components.every(Number.isSafeInteger)) return "UNKNOWN";
  return laterOrEqual(components, [4, 0]) ? "FIXED" : "AFFECTED";
}

/** Installed image version is not evidence about the running process. */
export function reviewNodeRuntime(observation) {
  const running = classifyNodeVersion(observation?.runningVersion);
  const installed = classifyNodeVersion(observation?.installedVersion);
  const scope = observation?.role === "static_build" ? "BUILD_ONLY" :
    observation?.role === "public_node_runtime" ? "PUBLIC_RUNTIME" : "UNKNOWN";
  const issues = [];
  if (!text(observation?.processEvidence) || !instant(observation?.observedAt)) issues.push("running_process_unverified");
  if (running === "AFFECTED") issues.push("running_version_affected");
  if (running === "UNKNOWN") issues.push("running_version_unknown");
  if (scope === "UNKNOWN") issues.push("runtime_role_unknown");
  if (running === "AFFECTED" && installed === "FIXED") issues.push("installed_fix_not_running");
  // WAF status, HTTP success, nginx and a restart flag cannot change CVE status.
  return { scope, running, installed, issues, affectedPublicRuntimeObserved: scope === "PUBLIC_RUNTIME" && running === "AFFECTED" && !issues.includes("running_process_unverified") };
}

/** Only exact full rule IDs from the local inventory may be attributed.
 * Suffixes in release notes are labels, not unique security policy identifiers.
 */
export function attributeWafObservation(observation, inventory) {
  const httpStatus = observation?.httpStatus;
  const event = observation?.event;
  const correlation = text(observation?.rayId) && observation.rayId === event?.rayId;
  const exactRule = Array.isArray(inventory) && inventory.find(rule =>
    object(rule) && text(rule.fullId) && rule.fullId === event?.ruleId && text(rule.ruleset) && rule.ruleset === event?.ruleset);
  const matched = correlation && exactRule && event?.source === "waf";
  if (matched && event.action === "block") return httpStatus === 403 ? "WAF_BLOCK_CONFIRMED" : "INCONSISTENT_EVIDENCE";
  if (matched && event.action === "log") return "WAF_LOG_ONLY";
  if (!Number.isInteger(httpStatus) || httpStatus < 100 || httpStatus > 599) return "NO_HTTP_RESULT";
  if (httpStatus === 403) return "HTTP_REJECTED_UNATTRIBUTED";
  if (observation?.challenge === true) return "CHALLENGE_RECEIVED";
  if (observation?.expectedStatus === httpStatus && observation?.contentMatches === true) return "EXPECTED_RESPONSE";
  return "RESPONSE_REQUIRES_REVIEW";
}

/** A strict-PQ claim needs every declared replica and fresh connection evidence.
 * This is a review of a normalized checklist, not a cloudflared log parser.
 */
export function reviewTunnelPq(input) {
  const failures = [];
  const unknown = [];
  const ids = input?.replicaIds;
  const replicas = input?.replicas;
  if (!Array.isArray(ids) || !ids.length || ids.some(id => !text(id)) || new Set(ids).size !== ids.length || !Array.isArray(replicas)) {
    return { verdict: "UNKNOWN", failures, unknown: ["replica_inventory_missing"] };
  }
  if (replicas.length !== ids.length || new Set(replicas.map(r => r?.id)).size !== ids.length || replicas.some(r => !ids.includes(r?.id))) unknown.push("replica_inventory_mismatch");
  for (const id of ids) {
    const replica = replicas.find(r => r?.id === id);
    if (!object(replica)) { unknown.push(`${id}:missing`); continue; }
    const version = /^(\d{4})\.(\d{1,2})\.(\d+)$/.exec(replica.version ?? "");
    if (!version || version[0] !== replica.version || !version.slice(1).map(Number).every(Number.isSafeInteger) || Number(version[2]) < 1 || Number(version[2]) > 12) unknown.push(`${id}:version_unknown`);
    else if (!laterOrEqual(version.slice(1).map(Number), [2026, 12, 2])) failures.push(`${id}:unsupported_version`);
    if (replica.strictPq !== true) (replica.strictPq === false ? failures : unknown).push(`${id}:strict_mode_not_enabled`);
    if (replica.caFetch443 !== true) (replica.caFetch443 === false ? failures : unknown).push(`${id}:ca_fetch_unconfirmed`);
    if (replica.transport7844 !== true) (replica.transport7844 === false ? failures : unknown).push(`${id}:transport_unconfirmed`);
    if (!["quic", "http2"].includes(replica.protocol)) unknown.push(`${id}:protocol_unknown`);
    const evidence = replica.connection;
    if (!object(evidence) || !text(evidence.recordId) || !instant(evidence.observedAt) || evidence.afterRestart !== true) {
      unknown.push(`${id}:fresh_connection_evidence_missing`);
      continue;
    }
    if (evidence.connected !== true) (evidence.connected === false ? failures : unknown).push(`${id}:connection_unconfirmed`);
    for (const [field, expected] of [["keyAgreement", "X25519MLKEM768"], ["authentication", "ML-DSA-44"]]) {
      if (!text(evidence[field])) unknown.push(`${id}:${field}_unknown`);
      else if (evidence[field] !== expected) failures.push(`${id}:${field}_mismatch`);
    }
  }
  if (input.independentHttp !== true) (input.independentHttp === false ? failures : unknown).push("independent_http_unconfirmed");
  return { verdict: failures.length ? "FAIL" : unknown.length ? "UNKNOWN" : "PASS", failures, unknown };
}

/** Keep transport and GeoIP conclusions independent. PoP is never ground truth. */
export function diagnoseWarpGeoip(input) {
  const transport = input?.httpOk === true ? "AVAILABLE" : input?.httpOk === false ? "FAILED" : "UNKNOWN";
  const incidentScope = input?.dedicatedEgress === true ? "DEDICATED_EGRESS" : input?.dedicatedEgress === false ? "OUTSIDE_REPORTED_SCOPE" : "UNKNOWN";
  const validIp = text(input?.observedEgressIp) && isIP(input.observedEgressIp) > 0 && input.observedEgressIp === input?.lookup?.ip;
  const comparable = validIp && text(input?.lookup?.provider) && instant(input?.lookup?.observedAt) &&
    /^[A-Z]{2}$/.test(input?.expectedEgressCountry ?? "") && /^[A-Z]{2}$/.test(input?.lookup?.country ?? "");
  const geoip = comparable ? input.lookup.country === input.expectedEgressCountry ? "MATCH" : "MISMATCH" : "UNKNOWN";
  return { transport, geoip, incidentScope, incidentAttribution: "NOT_ESTABLISHED" };
}

/** Review a single HTTP-log observation without inventing a failed phase. */
export function diagnoseHttpLatency(input) {
  const cancelled = input?.edgeLogStatus === 499;
  const measured = Number.isFinite(input?.ttfbMs) && input.ttfbMs >= 0;
  const budgetKnown = Number.isFinite(input?.ttfbBudgetMs) && input.ttfbBudgetMs >= 0;
  const withinIncident = instant(input?.observedAt) && instant(input?.incident?.start) && instant(input?.incident?.end) &&
    Date.parse(input.incident.start) <= Date.parse(input.observedAt) && Date.parse(input.observedAt) <= Date.parse(input.incident.end);
  return {
    request: cancelled ? "CLIENT_CANCELLED" : Number.isInteger(input?.edgeLogStatus) && input.edgeLogStatus >= 100 && input.edgeLogStatus <= 599 ? "HTTP_LOGGED" : "UNKNOWN",
    latency: measured && budgetKnown ? input.ttfbMs > input.ttfbBudgetMs ? "OVER_BUDGET" : "WITHIN_BUDGET" : "UNKNOWN",
    delivery: Number.isFinite(input?.bodyBytes) && input.bodyBytes > 0 ? "BODY_STARTED" : "UNKNOWN",
    cache: ["hit", "stale"].includes(input?.cacheStatus) ? "CACHE_SERVED" : "OTHER_OR_UNKNOWN",
    incidentCorrelation: withinIncident ? "TEMPORAL_OVERLAP" : "NOT_ESTABLISHED",
    cause: "UNKNOWN", operationOutcome: "UNKNOWN", automaticRetry: false,
  };
}

/** Population completeness is supplied by the collector, never inferred from rows.
 * Weighted samples use each returned sampleInterval consistently in both counts.
 */
export function summarize499Cohort(input) {
  const unknown = reason => ({ cancellationRate: null, weightedCancelled: null, weightedTotal: null, reason });
  if (input?.completePopulation !== true) return unknown("population_incomplete");
  if (!text(input?.cohort) || !Array.isArray(input?.records) || !input.records.length) return unknown("population_missing");
  if (!["unsampled", "weighted"].includes(input.sampling)) return unknown("sampling_unknown");
  const seen = new Set();
  let total = 0;
  let cancelled = 0;
  for (const record of input.records) {
    if (!object(record) || record.cohort !== input.cohort || !text(record.rayId)) return unknown("cohort_or_identity_mismatch");
    if (seen.has(record.rayId)) return unknown("duplicate_request");
    seen.add(record.rayId);
    if (!Number.isInteger(record.edgeLogStatus) || record.edgeLogStatus < 100 || record.edgeLogStatus > 599) return unknown("status_unknown");
    const weight = input.sampling === "unsampled" ? 1 : record.sampleInterval;
    if (!Number.isSafeInteger(weight) || weight < 1) return unknown("sample_interval_unknown");
    total += weight;
    if (record.edgeLogStatus === 499) cancelled += weight;
    if (!Number.isSafeInteger(total)) return unknown("sample_count_overflow");
  }
  return { cancellationRate: cancelled / total, weightedCancelled: cancelled, weightedTotal: total, reason: null };
}
