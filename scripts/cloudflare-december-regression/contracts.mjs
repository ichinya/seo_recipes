/** Offline analysis helpers and an application-side fetch guard.
 * These functions do not emulate Cloudflare, validate JWT signatures, or call APIs.
 */
const own = (value, key) => Object.prototype.hasOwnProperty.call(value, key);
const object = value => value !== null && typeof value === "object" && !Array.isArray(value);

export function inspectGraphqlResponse(input) {
  if (!object(input)) throw new TypeError("GraphQL response must be an object");
  const response = structuredClone(input);
  const issues = [];
  const errors = Array.isArray(input.errors) ? input.errors : [];
  if (own(input, "errors") && input.errors !== null && !Array.isArray(input.errors)) issues.push("invalid_errors");
  const hasData = own(input, "data") && input.data !== null;
  const state = errors.length ? (hasData ? "partial" : "error") : (hasData ? "data" : "unknown");
  const rawWarnings = input.extensions?.warnings;
  if (rawWarnings !== undefined && !Array.isArray(rawWarnings)) issues.push("invalid_warnings");
  const migrations = (Array.isArray(rawWarnings) ? rawWarnings : []).map(warning => {
    if (!object(warning)) return { kind: "manual_review", warning: structuredClone(warning) };
    if (warning.code === "FIELDS_DEPRECATED") {
      const valid = Array.isArray(warning.fields) && warning.fields.length > 0 && warning.fields.every(field =>
        object(field) && [field.deprecated, field.replacement, field.path].every(value => typeof value === "string" && value.length > 0));
      return { kind: valid ? "field_names" : "manual_review", warning: structuredClone(warning) };
    }
    if (warning.code === "NODE_DEPRECATED_ALIAS") {
      const valid = [warning.node, warning.replacement].every(value => typeof value === "string" && value.length > 0);
      return { kind: valid ? "node_name" : "manual_review", warning: structuredClone(warning) };
    }
    return { kind: warning.code === "DATASET_DEPRECATED" ? "dataset_review" : "manual_review", warning: structuredClone(warning) };
  });
  return { response, state, issues, migrations };
}

export function websocketAttempt(surface, record) {
  if (!object(record)) return { attempt: null, quality: "invalid_record" };
  const key = surface === "logpush" ? "IsWebSocketUpgrade" : surface === "graphql" ? "isWebsocketUpgrade" : null;
  if (!key) throw new TypeError("Unsupported WebSocket telemetry surface");
  if (!own(record, key) || record[key] === null) return { attempt: null, quality: "missing" };
  const value = record[key];
  if (surface === "logpush" && typeof value === "boolean") return { attempt: value, quality: "observed" };
  if (surface === "graphql" && (value === 0 || value === 1)) return { attempt: value === 1, quality: "observed" };
  return { attempt: null, quality: "invalid_type" };
}

export function diagnoseWebsocket(input) {
  // GraphQL aggregates cannot be correlated to one HTTP handshake by this helper.
  if (input.surface !== "logpush") throw new TypeError("Request diagnosis requires a Logpush observation");
  const flag = websocketAttempt(input.surface, input.record);
  const status = input.httpStatus;
  const policy = input.gatewayPolicy;
  const matched = object(policy) && policy.correlated === true && typeof policy.ruleId === "string" && policy.ruleId.length > 0;
  if (flag.quality !== "observed") return { ...flag, outcome: "unknown" };
  if (!Number.isInteger(status) || status < 100 || status > 599) return { ...flag, outcome: "no_http_result" };
  if (flag.attempt === false) return { ...flag, outcome: status === 101 ? "inconsistent_evidence" : "ordinary_http" };
  if (matched && policy.action === "block") return { ...flag, outcome: status === 403 ? "gateway_block_confirmed" : "inconsistent_evidence" };
  if (status === 101) return { ...flag, outcome: input.protocol === "HTTP/1.1" ? "upgrade_succeeded" : "unsupported_protocol" };
  if (status === 403) return { ...flag, outcome: "http_rejected_unattributed" };
  if (status === 401) return { ...flag, outcome: "authentication_required" };
  if (status === 429) return { ...flag, outcome: "rate_limited" };
  if ([301, 302, 303, 307, 308].includes(status)) return { ...flag, outcome: "redirect_received" };
  return { ...flag, outcome: "upgrade_not_completed" };
}

export function classifyTlsRequest(request) {
  const cf = request?.cf;
  const present = object(cf) && own(cf, "tlsClientKeyExchangeGroup");
  const raw = present ? cf.tlsClientKeyExchangeGroup : null;
  let classification = "unrecognized";
  if (!present || raw === null || raw === "") classification = "metadata_missing";
  else if (raw === "X25519MLKEM768") classification = "hybrid_pq";
  else if (raw === "X25519" || raw === "P-256") classification = "classical";
  else if (raw === "UNK") classification = "unknown_reported";
  else if (raw === "NONE") classification = "no_named_group";
  return { classification, present, raw, leg: "client_to_cloudflare" };
}

/** Review a normalized trust-policy checklist, not a provider policy or a JWT. */
export function reviewFederatedTrust(policy, expected) {
  const issues = [];
  if (policy.binding !== "federated_credentials") issues.push("wrong_binding");
  if (!["aws", "gcp", "anthropic", "openai"].includes(policy.provider)) issues.push("unsupported_builtin_provider");
  const issuer = `https://oidc.cloudflare.com/accounts/${expected.accountId}/federated`;
  if (!Array.isArray(policy.issuers) || policy.issuers.length !== 1 || policy.issuers[0] !== issuer) issues.push("issuer_mismatch");
  if (policy.subject !== `worker:${expected.workerId}`) issues.push("subject_mismatch");
  if (typeof expected.audience !== "string" || !expected.audience || policy.audience !== expected.audience) issues.push("audience_mismatch");
  if (policy.execution !== "deployed") issues.push("execution_mismatch");
  return issues;
}

/** Narrow read-only application policy. The injected binding alone performs I/O.
 * The exact origin/path belongs to the application, not Cloudflare's allowlist.
 * No incoming headers, body, credentials, URL query, or redirect are forwarded.
 */
export async function fetchApprovedObject(binding, candidate, policy) {
  let url;
  try { url = new URL(candidate); } catch { return { kind: "policy_rejected" }; }
  const hasUserInfo = url.username.length > 0 || url.password.length > 0;
  if (url.protocol !== "https:" || hasUserInfo || url.port ||
      url.origin !== policy.origin || url.pathname !== policy.path || url.search || url.hash) return { kind: "policy_rejected" };
  if (typeof binding?.fetch !== "function") return { kind: "binding_missing" };
  try {
    const response = await binding.fetch(url.href, { method: "GET", redirect: "manual", headers: { Accept: "application/json" } });
    if ([301, 302, 303, 307, 308].includes(response.status)) return { kind: "redirect_rejected", status: response.status };
    return { kind: response.ok ? "provider_response" : "provider_http_error", status: response.status };
  } catch {
    // Error text can be sensitive; return a fixed diagnostic category.
    return { kind: "binding_error" };
  }
}

export function reviewBasinExperiment(plan) {
  const issues = [];
  if (plan.isolatedWarehouse !== true) issues.push("shared_warehouse");
  if (plan.compactionEnabled !== true) issues.push("compaction_unconfirmed");
  if (typeof plan.initialStatsEnabled !== "boolean") issues.push("initial_setting_unknown");
  if (plan.rollback !== (plan.initialStatsEnabled ? "restore_true" : "restore_false")) issues.push("rollback_not_initial_setting");
  if (plan.resetProvesCold === true) issues.push("reset_is_not_cache_or_statistics_deletion");
  if (!Number.isSafeInteger(plan.snapshotBytes) || plan.snapshotBytes < 0) issues.push("snapshot_size_unknown");
  else if (plan.snapshotBytes > 100_000_000_000) issues.push("snapshot_exceeds_documented_limit");
  else if (plan.snapshotBytes > 100_000_000) issues.push("snapshot_exceeds_fixture_budget");
  for (const field of ["snapshotId", "corpusSha", "sqlSha", "resources", "region"]) {
    const baseline = plan.baseline?.[field];
    if (typeof baseline !== "string" || !baseline || baseline !== plan.candidate?.[field]) issues.push(`comparison_mismatch:${field}`);
  }
  if (plan.baseline?.statsEnabled !== false || plan.candidate?.statsEnabled !== true) issues.push("comparison_settings_invalid");
  if (!Array.isArray(plan.baseline?.aggregates) || !Array.isArray(plan.candidate?.aggregates) ||
      JSON.stringify(plan.baseline.aggregates) !== JSON.stringify(plan.candidate.aggregates)) issues.push("aggregate_mismatch");
  return issues;
}
