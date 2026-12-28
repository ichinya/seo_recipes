import { createHash } from 'node:crypto';

// Normalized offline evidence, not the Cloudflare token policy/API schema.
const tag = value => typeof value === 'string' && /^[a-f0-9]{32}$/.test(value);
const label = value => typeof value === 'string' && /^[a-zA-Z0-9_.-]{1,80}$/.test(value);
const own = (value, key) => Object.hasOwn(value ?? {}, key);
const instant = value => typeof value === 'string' && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{3})?Z$/.test(value) && Number.isFinite(Date.parse(value)) && new Date(value).toISOString() === value.replace(/Z$/, value.includes('.') ? 'Z' : '.000Z');
const outcome = (state, reason, extra = {}) => ({ state, reason, ...extra, providerQualification: 'NOT_RUN' });
const uniqueTags = values => Array.isArray(values) && values.every(tag) && new Set(values).size === values.length;
const clone = value => structuredClone(value);

/** Ordinary SQL API commands only: deploy Build Output account rules are different. */
export function resolveSqlAccount(context) {
  if (!context || typeof context !== 'object') return outcome('UNKNOWN', 'account_context_missing');
  for (const [field, source] of [['envAccountId', 'environment'], ['configuredAccountId', 'configuration']]) {
    if (own(context, field)) return tag(context[field])
      ? outcome('RESOLVED', 'explicit_account', { accountId: context[field], source })
      : outcome('BLOCKED', 'invalid_explicit_account');
  }
  if (context.accountsComplete !== true || !uniqueTags(context.accessibleAccounts)) return outcome('UNKNOWN', 'account_inventory_incomplete');
  if (context.accessibleAccounts.length !== 1) return outcome('BLOCKED', context.accessibleAccounts.length ? 'account_choice_required' : 'no_accessible_account');
  return outcome('RESOLVED', 'sole_accessible_account', { accountId: context.accessibleAccounts[0], source: 'credential_inventory' });
}

/** A deliberately small migration contract. It does not parse a shell command. */
export function migrateSqlFlags(command, flags = {}, effectiveAccountId) {
  if (!['query', 'datasets'].includes(command) || !tag(effectiveAccountId) || !flags || typeof flags !== 'object' || Array.isArray(flags)) return outcome('BLOCKED', 'invalid_command_or_flags');
  const allowed = command === 'query' ? ['scopeAccount', 'scopeZone'] : ['accountTag', 'includeAttributes', 'includeCustomAttributes'];
  if (Object.keys(flags).some(key => !allowed.includes(key))) return outcome('BLOCKED', 'unsupported_flag');
  if (own(flags, 'accountTag')) return outcome('BLOCKED', 'account_tag_removed');
  const warnings = [];
  if (own(flags, 'scopeAccount')) {
    if (flags.scopeAccount !== effectiveAccountId) return outcome('BLOCKED', 'scope_account_mismatch');
    warnings.push('scope_account_deprecated_assertion');
  }
  if (own(flags, 'scopeZone') && !tag(flags.scopeZone)) return outcome('BLOCKED', 'invalid_zone');
  for (const field of ['includeAttributes', 'includeCustomAttributes']) if (own(flags, field) && typeof flags[field] !== 'boolean') return outcome('BLOCKED', 'invalid_attributes_flag');
  if (own(flags, 'includeAttributes') && own(flags, 'includeCustomAttributes') && flags.includeAttributes !== flags.includeCustomAttributes) return outcome('BLOCKED', 'conflicting_attributes_flags');
  if (own(flags, 'includeCustomAttributes')) warnings.push('include_custom_attributes_deprecated');
  return outcome('READY', 'flags_normalized', { zoneId: flags.scopeZone ?? null, includeAttributes: flags.includeAttributes ?? flags.includeCustomAttributes ?? false, warnings });
}

const READ = ['accountAnalytics.read', 'zoneAnalytics.read', 'dashboards.read', 'workersAnalytics.read', 'workersObservability.read', 'zoneObservability.read', 'logpushJobs.read', 'notifications.read'];
const CRUD = ['create', 'update', 'delete'];
const WRITE = [...READ, ...['dashboards', 'workersObservability', 'zoneObservability', 'logs', 'logpushJobs', 'notifications'].flatMap(resource => CRUD.map(action => `${resource}.${action}`))];
const ROLE_OPERATIONS = {
  'Observability Read': READ,
  'Observability Write': WRITE,
  'Dashboards': ['accountAnalytics.read', 'zoneAnalytics.read', 'dashboards.read', ...CRUD.map(action => `dashboards.${action}`)],
  'Account Analytics Read': ['accountAnalytics.read', 'zoneAnalytics.read'],
  'Zone Analytics Read': ['zoneAnalytics.read'],
  'Zone Observability Read': ['zoneObservability.read'],
  'Zone Observability Write': ['zoneObservability.read', ...CRUD.map(action => `zoneObservability.${action}`)],
  'Logs Read': ['logs.read'],
  'Logs Write': ['logs.read', ...CRUD.map(action => `logs.${action}`)]
};
const ZONE_ROLES = new Set(['Zone Analytics Read', 'Zone Observability Read', 'Zone Observability Write', 'Logs Read', 'Logs Write']);
const OPERATIONS = new Set(Object.values(ROLE_OPERATIONS).flat());

function principalProblem(principal) {
  if (!principal || !['member', 'api_token'].includes(principal.kind) || !label(principal.profile) || !label(principal.revision) || principal.inventoryComplete !== true || !Array.isArray(principal.grants)) return 'principal_inventory_incomplete';
  for (const grant of principal.grants) {
    if (!grant || !tag(grant.accountId) || !own(ROLE_OPERATIONS, grant.role)) return 'unsupported_or_invalid_grant';
    if (grant.role === 'Dashboards' && principal.kind !== 'member') return 'dashboards_member_only';
    if (ZONE_ROLES.has(grant.role)) {
      if (!uniqueTags(grant.zoneIds) || !grant.zoneIds.length) return 'zone_grant_inventory_missing';
    } else if (own(grant, 'zoneIds')) return 'account_role_cannot_be_zone_limited';
  }
  return null;
}

function reviewZoneOwner(zoneId, accountId, inventory) {
  if (inventory?.complete !== true || !Array.isArray(inventory.zones) || inventory.zones.some(row => !tag(row?.zoneId) || !tag(row?.accountId)) || new Set(inventory.zones.map(row => row.zoneId)).size !== inventory.zones.length) return outcome('UNKNOWN', 'zone_owner_inventory_incomplete');
  const zone = inventory.zones.find(row => row.zoneId === zoneId);
  if (!zone) return outcome('UNKNOWN', 'zone_owner_unknown');
  return zone.accountId === accountId ? null : outcome('BLOCKED', 'zone_account_mismatch');
}

/** Local allowlist review only. No dashboard, Logpush, policy or notification mutation. */
export function reviewObservabilityAccess({ principal, operation, accountId, zoneId = null, zoneInventory } = {}) {
  if (!tag(accountId) || (zoneId !== null && !tag(zoneId))) return outcome('UNKNOWN', 'invalid_resource');
  if (!OPERATIONS.has(operation)) return outcome('BLOCKED', 'operation_outside_local_allowlist');
  const problem = principalProblem(principal);
  if (problem) return outcome('UNKNOWN', problem);
  if (operation.startsWith('zone') && zoneId === null) return outcome('UNKNOWN', 'zone_required');
  if (zoneId) { const ownerProblem = reviewZoneOwner(zoneId, accountId, zoneInventory); if (ownerProblem) return ownerProblem; }
  // Permissions add up; a Read grant does not remove a separate Write grant.
  const matching = principal.grants.filter(grant => grant.accountId === accountId && (!ZONE_ROLES.has(grant.role) || (zoneId !== null && grant.zoneIds.includes(zoneId))));
  const allowed = matching.some(grant => ROLE_OPERATIONS[grant.role].includes(operation));
  return outcome(allowed ? 'ALLOWED_IN_MODEL' : 'DENIED_IN_MODEL', allowed ? 'matching_normalized_grant' : 'no_matching_normalized_grant');
}

export const SQL_TEMPLATES = Object.freeze({
  'http-status-count-v1': 'SELECT edgeResponseStatus AS status, COUNT(*) AS requests FROM events.httpRequests GROUP BY edgeResponseStatus ORDER BY requests DESC LIMIT 5',
  'http-total-count-v1': 'SELECT COUNT(*) AS requests FROM events.httpRequests'
});
const APPROVED_DATASETS = new Set(['events.httpRequests']);
const queryEvidence = (principal, accountId, zoneId, queryId) => Array.isArray(principal.queryAccessEvidence) && principal.queryAccessEvidence.some(row => row?.accountId === accountId && own(row, 'zoneId') && row.zoneId === zoneId && row?.queryId === queryId && row?.state === 'CONFIRMED');

function scopePermission(principal, accountId, zoneId) {
  const matching = principal.grants.filter(grant => grant.accountId === accountId);
  if (matching.some(grant => grant.role === 'Account Analytics Read')) return 'ALLOWED';
  if (zoneId && matching.some(grant => grant.role === 'Zone Analytics Read' && grant.zoneIds.includes(zoneId))) return 'ALLOWED';
  // The new role release alone is not evidence that a specific SQL operation is granted.
  if (matching.some(grant => ['Observability Read', 'Observability Write'].includes(grant.role))) return 'UNKNOWN';
  return 'DENIED';
}

/** Builds only introspection and two fixed read-only SQL templates. No arbitrary SQL. */
export function prepareSqlRequest(input, principal) {
  const problem = principalProblem(principal);
  if (problem || principal.kind !== 'api_token') return outcome('UNKNOWN', problem ?? 'api_token_required');
  const account = resolveSqlAccount(input?.context);
  if (account.state !== 'RESOLVED') return account;
  const accountId = account.accountId;
  const migrated = migrateSqlFlags(input?.command, input?.flags, accountId);
  if (migrated.state !== 'READY') return migrated;
  const zoneId = migrated.zoneId;
  if (zoneId) {
    const ownerProblem = reviewZoneOwner(zoneId, accountId, input.zoneInventory);
    if (ownerProblem) return ownerProblem;
  }
  const permission = scopePermission(principal, accountId, zoneId);
  if (permission !== 'ALLOWED') return outcome(permission === 'DENIED' ? 'BLOCKED' : 'UNKNOWN', 'sql_scope_permission_unconfirmed');
  const base = `https://api.cloudflare.com/client/v4/accounts/${accountId}/analytics/sql`;
  let url = base; let method; let body = null; let queryId = null; let window = null;
  if (input.command === 'datasets') {
    if (own(input, 'queryId') || own(input, 'window') || own(input, 'query')) return outcome('BLOCKED', 'query_fields_in_introspection');
    if (own(input, 'datasetName') && !APPROVED_DATASETS.has(input.datasetName)) return outcome('BLOCKED', 'unapproved_dataset');
    if (migrated.includeAttributes) {
      if (!input.datasetName) return outcome('BLOCKED', 'attributes_require_dataset');
      queryId = `attributes:${input.datasetName}`;
      if (!queryEvidence(principal, accountId, null, queryId)) return outcome('UNKNOWN', 'attributes_data_permissions_unconfirmed');
    }
    url += `/introspection?include_columns=true&include_attributes=${migrated.includeAttributes}`;
    if (input.datasetName) url += `&dataset_name=${encodeURIComponent(input.datasetName)}`;
    method = 'GET';
  } else {
    queryId = input.queryId;
    if (!own(SQL_TEMPLATES, queryId) || own(input, 'query')) return outcome('BLOCKED', 'unapproved_query');
    if (!instant(input.window?.start) || !instant(input.window?.end) || Date.parse(input.window.end) <= Date.parse(input.window.start)) return outcome('BLOCKED', 'invalid_time_window');
    window = { start: input.window.start, end: input.window.end };
    if (!queryEvidence(principal, accountId, zoneId, queryId)) return outcome('UNKNOWN', 'dataset_field_permissions_unconfirmed');
    body = { query: SQL_TEMPLATES[queryId], time_range: window };
    if (zoneId) body.scope = { zoneTag: zoneId };
    method = 'POST';
  }
  // No token material in the partition. Rotation changes the non-secret revision.
  const partition = { accountId, profile: principal.profile, credentialRevision: principal.revision, zoneId, method, url, queryId, window, body };
  const cacheKey = createHash('sha256').update(JSON.stringify(partition)).digest('hex');
  return outcome('READY', 'read_only_plan', { accountId, accountSource: account.source, profile: principal.profile, credentialRevision: principal.revision, zoneId, method, url, body, queryId, window, cacheKey, warnings: migrated.warnings });
}

function summarizeResponse(plan, response) {
  const status = response?.status;
  const summary = { httpStatus: Number.isInteger(status) && status >= 100 && status <= 599 ? status : null, rows: null, datasetCount: null };
  if (status === 401 || status === 403) return { ...summary, state: 'ACCESS_DENIED' };
  if (status === 422) return { ...summary, state: 'QUERY_REJECTED' };
  if (status === 429) return { ...summary, state: 'RATE_LIMITED' };
  if (summary.httpStatus === null || status !== 200) return { ...summary, state: 'HTTP_ERROR' };
  const data = response.json;
  if (!data || typeof data !== 'object' || Array.isArray(data) || data.error || (own(data, 'errors') && (!Array.isArray(data.errors) || data.errors.length)) || data.success === false) return { ...summary, state: 'INVALID_RESPONSE' };
  if (plan.method === 'GET') {
    if (!Array.isArray(data.datasets) || data.datasets.some(row => !row || typeof row.name !== 'string' || !row.name.length) || new Set(data.datasets.map(row => row.name)).size !== data.datasets.length) return { ...summary, state: 'INVALID_RESPONSE' };
    return { ...summary, state: data.datasets.length ? 'DATA' : 'EMPTY', datasetCount: data.datasets.length };
  }
  if (!Array.isArray(data.data) || !Number.isSafeInteger(data.rows) || data.rows < 0 || data.rows !== data.data.length || data.data.some(row => !row || typeof row !== 'object' || Array.isArray(row))) return { ...summary, state: 'INVALID_RESPONSE' };
  if (data.data.some(row => !Number.isFinite(row.requests) || row.requests < 0)) return { ...summary, state: 'INVALID_RESPONSE' };
  if (plan.queryId === 'http-status-count-v1' && (data.rows > 5 || data.data.some(row => !Number.isInteger(row.status) || row.status < 0 || row.status > 599) || new Set(data.data.map(row => row.status)).size !== data.rows)) return { ...summary, state: 'INVALID_RESPONSE' };
  if (plan.queryId === 'http-total-count-v1' && data.rows > 1) return { ...summary, state: 'INVALID_RESPONSE' };
  return { ...summary, state: data.rows ? 'DATA' : 'EMPTY', rows: data.rows };
}

/** No default fetch: transport is explicit and tests use an in-memory implementation. */
export function createSqlCollector({ principal, token, transport } = {}) {
  if (principalProblem(principal) || principal.kind !== 'api_token' || typeof token !== 'string' || !token.length || /[\r\n]/.test(token) || typeof transport !== 'function') throw new Error('Invalid isolated collector configuration');
  const snapshot = clone(principal);
  return Object.freeze({
    async collect(input) {
      const plan = prepareSqlRequest(clone(input), snapshot);
      if (plan.state !== 'READY') return { ...plan, requestSent: false, rows: null };
      const report = { accountId: plan.accountId, profile: plan.profile, credentialRevision: plan.credentialRevision, zoneId: plan.zoneId, queryId: plan.queryId, window: plan.window, cacheKey: plan.cacheKey, warnings: plan.warnings, requestSent: true, providerQualification: 'NOT_RUN' };
      try {
        // A fresh object for every call, no process-global mutable headers or credential fallback.
        const headers = Object.freeze({ Authorization: `Bearer ${token}`, ...(plan.method === 'POST' ? { 'Content-Type': 'application/json' } : {}) });
        const request = Object.freeze({ url: plan.url, method: plan.method, headers, body: plan.body === null ? null : JSON.stringify(plan.body), redirect: 'error' });
        return { ...report, ...summarizeResponse(plan, await transport(request)) };
      } catch {
        // Transport exceptions can contain headers, request bodies and tokens. Never echo them.
        return { ...report, state: 'TRANSPORT_ERROR', httpStatus: null, rows: null, datasetCount: null };
      }
    }
  });
}
