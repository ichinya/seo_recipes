/** Read-only calculations on normalized operator evidence, not a Cloudflare API schema.
 * No DNS, remote requests, route changes, Access decisions or region switching.
 */
import { isIP } from 'node:net';
import { domainToUnicode } from 'node:url';
import { X509Certificate } from 'node:crypto';

const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const text = value => typeof value === 'string' && value.trim().length > 0;
const unique = values => Array.isArray(values) && values.length > 0 && values.every(text) && new Set(values).size === values.length;
function time(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{3})?Z$/.test(value)) return NaN;
  const parsed = Date.parse(value);
  if (!Number.isFinite(parsed)) return NaN;
  return new Date(parsed).toISOString().replace('.000Z', 'Z') === value.replace('.000Z', 'Z') ? parsed : NaN;
}
const verdict = (failures, unknown) => failures.length ? 'FAIL' : unknown.length ? 'UNKNOWN' : 'PASS';
const validId = value => typeof value === 'string' && /^[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}$/.test(value);

/** Local syntax check for already-stored standard hostnames. Reserved vendor names
 * and account permissions still require provider validation. No suffix-input rewriting.
 */
export function standardHostname(value) {
  if (typeof value !== 'string' || !value || value.length > 255 || value !== value.toLowerCase() || isIP(value)) return false;
  const labels = value.split('.');
  return labels.every(label => /^[a-z0-9_](?:[a-z0-9_-]*[a-z0-9_])?$/.test(label) && label.length <= 63
    && (!label.startsWith('xn--') || (domainToUnicode(label) && domainToUnicode(label) !== label)));
}

/** Create omission defaults to suffix; PATCH omission retains the previous type. */
export function effectiveMatchType(change, { operation, previous } = {}) {
  if (!object(change) || !['create', 'patch'].includes(operation)) return 'UNKNOWN';
  if (Object.hasOwn(change, 'match_type')) return ['exact', 'suffix'].includes(change.match_type) ? change.match_type : 'UNKNOWN';
  if (operation === 'create') return 'suffix';
  return ['exact', 'suffix'].includes(previous) ? previous : 'UNKNOWN';
}

export function selectHostnameRoute(hostname, inventory) {
  const result = { state: 'UNKNOWN', selected: null, candidates: [], issues: [], authorization: 'NOT_EVALUATED' };
  if (!standardHostname(hostname)) { result.issues.push('hostname_not_in_standard_form'); return result; }
  if (!object(inventory) || inventory.complete !== true || !text(inventory.accountRef) || !text(inventory.revision)
    || !Number.isFinite(time(inventory.appliedAt)) || !Array.isArray(inventory.routes) || inventory.routes.length > 256) {
    result.issues.push('route_inventory_incomplete'); return result;
  }
  const ids = new Set(), names = new Set(), routes = [];
  for (const route of inventory.routes) {
    const type = object(route) && Object.hasOwn(route, 'match_type') ? route.match_type : route?.confirmedLegacySuffix === true ? 'suffix' : 'UNKNOWN';
    if (!object(route) || !validId(route.id) || !standardHostname(route.hostname) || !['exact', 'suffix'].includes(type)
      || !validId(route.connectorId) || !['tunnel', 'mesh'].includes(route.connectorType)) { result.issues.push('route_record_unknown'); continue; }
    if (ids.has(route.id) || names.has(route.hostname)) result.issues.push('duplicate_route_id_or_hostname');
    ids.add(route.id); names.add(route.hostname);
    routes.push({ id: route.id, hostname: route.hostname, match_type: type, connectorId: route.connectorId, connectorType: route.connectorType });
  }
  if (result.issues.length) return result;
  const matches = routes.filter(route => route.hostname === hostname || (route.match_type === 'suffix' && hostname.endsWith(`.${route.hostname}`)));
  matches.sort((a, b) => Number(b.match_type === 'exact') - Number(a.match_type === 'exact') || b.hostname.length - a.hostname.length);
  result.candidates = matches.map(route => route.id);
  result.selected = matches[0] ?? null;
  result.state = result.selected ? 'SELECTED' : 'NO_ROUTE';
  return result;
}

/** A route prediction cannot substitute for an observed Access event or new connection. */
export function reviewHostnameConnection({ target, inventory, observation, expectedDecision } = {}) {
  const failures = [], unknown = [];
  const output = { verdict: 'UNKNOWN', hostnameTargetMatch: 'UNKNOWN', route: null, access: 'UNKNOWN', failures, unknown, action: 'REPORT_ONLY' };
  if (target?.type !== 'hostname' || !standardHostname(target?.hostname) || !validId(target?.id)
    || !validId(target?.applicationId) || !text(target?.policyRevision)) { unknown.push('hostname_target_unknown'); return output; }
  if (!object(observation) || !['hostname', 'ipv4', 'ipv6'].includes(observation.kind)) { unknown.push('connection_path_unknown'); return output; }
  if (observation.kind !== 'hostname') {
    const family = observation.kind === 'ipv4' ? 4 : 6;
    if (isIP(observation.destination ?? '') !== family) { unknown.push('ip_destination_unknown'); return output; }
    return { ...output, verdict: 'SEPARATE_CONTROL_REQUIRED', hostnameTargetMatch: 'NO_MATCH', access: 'NOT_APPLICABLE' };
  }
  if (!standardHostname(observation.destination) || typeof observation.dnsViaGateway !== 'boolean') { unknown.push('hostname_resolution_unknown'); return output; }
  if (observation.destination !== target.hostname || observation.dnsViaGateway === false) {
    return { ...output, verdict: 'SEPARATE_CONTROL_REQUIRED', hostnameTargetMatch: 'NO_MATCH', access: 'NOT_APPLICABLE' };
  }
  output.hostnameTargetMatch = 'MATCH';
  output.route = selectHostnameRoute(observation.destination, inventory);
  if (output.route.state === 'UNKNOWN') unknown.push('route_prediction_unknown');
  if (output.route.state === 'NO_ROUTE') failures.push('hostname_has_no_route');
  if (observation.newConnection !== true || !validId(observation.connectionId)
    || !Number.isFinite(time(observation.startedAt)) || !(time(observation.startedAt) >= time(inventory?.appliedAt))) unknown.push('new_connection_unconfirmed');
  if (output.route.selected && (observation.routeId !== output.route.selected.id || observation.connectorId !== output.route.selected.connectorId)) unknown.push('route_observation_mismatch');
  if (!['allow', 'deny'].includes(expectedDecision)) unknown.push('expected_access_decision_unknown');
  const event = observation.access;
  const correlated = event?.connectionId === observation.connectionId && validId(observation.connectionId)
    && event?.targetId === target.id && event?.applicationId === target.applicationId && event?.policyRevision === target.policyRevision
    && event?.protocol === observation.protocol && event?.port === observation.port
    && ['ssh', 'rdp'].includes(observation.protocol) && Number.isInteger(observation.port) && observation.port > 0 && observation.port <= 65535;
  if (!correlated || !['allow', 'deny'].includes(event.decision)) unknown.push('access_event_not_correlated');
  else {
    output.access = event.decision === 'allow' ? 'OBSERVED_ALLOW' : 'OBSERVED_DENY';
    if (event.decision !== expectedDecision) failures.push('unexpected_access_decision');
    if (event.decision === 'allow' && observation.outcome !== 'connected') unknown.push('allowed_application_connection_unconfirmed');
    if (event.decision === 'deny' && observation.outcome !== 'denied') (observation.outcome === 'connected' ? failures : unknown).push('denial_outcome_inconsistent');
  }
  output.verdict = verdict(failures, unknown);
  return output;
}

/** Audit explicitly enumerated alternative paths. Missing IPv4/IPv6 evidence is not a pass.
 * `route_removed` needs a complete, correlated route-test result, not a timeout alone.
 */
export function reviewAlternativePaths(input) {
  const failures = [], unknown = [], paths = [];
  if (input?.inventoryComplete !== true || !text(input?.inventoryRevision) || !Array.isArray(input?.requiredPaths)
    || !input.requiredPaths.length || input.requiredPaths.length > 32 || !Array.isArray(input?.observations)) {
    return { verdict: 'UNKNOWN', paths, failures, unknown: ['alternative_path_inventory_incomplete'], action: 'REPORT_ONLY' };
  }
  const expectedIds = input.requiredPaths.map(path => path?.id);
  if (!unique(expectedIds) || input.observations.some(observation => !expectedIds.includes(observation?.pathId))
    || new Set(input.observations.map(observation => observation?.pathId)).size !== input.observations.length) unknown.push('path_inventory_mismatch');
  for (const path of input.requiredPaths) {
    const missing = [], failed = [];
    const observation = input.observations.find(row => row?.pathId === path?.id);
    const family = path?.kind === 'ipv4' ? 4 : path?.kind === 'ipv6' ? 6 : 0;
    if (!validId(path?.id) || !(family ? isIP(path.destination ?? '') === family : path?.kind === 'local_dns' && standardHostname(path.destination))) missing.push('path_definition_unknown');
    if (!['ssh', 'rdp'].includes(path?.protocol) || !Number.isInteger(path?.port) || path.port < 1 || path.port > 65535) missing.push('path_protocol_unknown');
    if (!object(observation) || observation.destination !== path?.destination || observation.kind !== path?.kind || !validId(observation?.connectionId)
      || observation?.newConnection !== true || !Number.isFinite(time(observation?.startedAt)) || !(time(observation.startedAt) >= time(path?.controlAppliedAt))) missing.push('fresh_path_observation_missing');
    if (observation?.protocol !== path?.protocol || observation?.port !== path?.port) missing.push('path_protocol_mismatch');
    if (path?.kind === 'local_dns' && (observation?.dnsViaGateway !== false || !isIP(path.resolvedIp ?? '') || observation?.resolvedIp !== path.resolvedIp)) missing.push('local_dns_path_unconfirmed');
    if (path?.control === 'ip_target') {
      const event = observation?.access;
      if (!validId(path.targetId) || !validId(path.applicationId) || !text(path.policyRevision)
        || event?.targetType !== 'ip' || event?.targetId !== path.targetId || event?.applicationId !== path.applicationId
        || event?.policyRevision !== path.policyRevision || event?.connectionId !== observation?.connectionId
        || event?.protocol !== path.protocol || event?.port !== path.port
        || observation?.testPrincipal !== 'unauthorized') missing.push('independent_ip_target_evidence_missing');
      else if (event?.decision !== 'deny') (event?.decision === 'allow' ? failed : missing).push('alternative_path_not_denied');
      if (observation?.outcome !== 'denied') (observation?.outcome === 'connected' ? failed : missing).push('alternative_denial_unconfirmed');
    } else if (path?.control === 'route_removed') {
      if (observation?.routeTest?.complete !== true || observation?.routeTest?.inventoryRevision !== input.inventoryRevision
        || observation?.routeTest?.destination !== path.destination || observation?.routeTest?.result !== 'no_route'
        || !(time(observation.routeTest.observedAt) >= time(path.controlAppliedAt))) missing.push('route_removal_unconfirmed');
      if (observation?.outcome === 'connected') failed.push('removed_path_still_connected');
      else if (observation?.outcome !== 'network_unreachable') missing.push('route_removal_probe_unknown');
    } else missing.push('alternative_control_unknown');
    paths.push({ id: validId(path?.id) ? path.id : null, verdict: verdict(failed, missing), failures: failed, unknown: missing });
    const alias = validId(path?.id) ? path.id : 'unknown_path';
    failures.push(...failed.map(reason => `${alias}:${reason}`));
    unknown.push(...missing.map(reason => `${alias}:${reason}`));
  }
  return { verdict: verdict(failures, unknown), paths, failures, unknown, action: 'REPORT_ONLY' };
}

/** Parse a public certificate with Node's established X.509 implementation.
 * Region assignment/Geo Key Manager enforcement cannot be read from its subject name.
 */
export function inspectPublicCertificate(pem, at) {
  if (typeof pem !== 'string' || Buffer.byteLength(pem) > 65536 || pem.includes('PRIVATE KEY') || !Number.isFinite(time(at))) return { verdict: 'UNKNOWN' };
  try {
    const certificate = new X509Certificate(pem);
    const begins = Date.parse(certificate.validFrom), ends = Date.parse(certificate.validTo);
    const currentlyValid = time(at) >= begins && time(at) < ends;
    return { verdict: currentlyValid && certificate.ca ? 'PASS' : 'FAIL', ca: certificate.ca,
      notBefore: new Date(begins).toISOString(), notAfter: new Date(ends).toISOString(),
      fingerprint256: certificate.fingerprint256, validAt: currentlyValid, region: 'NOT_IN_CERTIFICATE_EVIDENCE' };
  } catch { return { verdict: 'UNKNOWN' }; }
}

/** Evaluate one captured regional inspection configuration. PASS is evidence consistency,
 * not a cloud deployment approval, geographic measurement or certificate-chain validation.
 */
export function reviewRegionalSnapshot(snapshot, plan) {
  const failures = [], unknown = [];
  const result = { verdict: 'UNKNOWN', regionKey: plan?.regionKey ?? null, certificateId: null, scope: 'UNKNOWN', failures, unknown, action: 'REPORT_ONLY' };
  if (!object(plan) || !['prepared', 'active'].includes(plan.phase) || !text(plan.regionKey) || !text(plan.accountRef)
    || !unique(plan.allowedRegionKeys) || plan.allowedRegionKeys.length > 64 || !unique(plan.requiredStoreIds) || plan.requiredStoreIds.length > 32
    || !plan.requiredStoreIds.every(validId) || typeof plan.requireRegionalKey !== 'boolean'
    || !Number.isSafeInteger(plan.maxEvidenceAgeMs) || plan.maxEvidenceAgeMs < 1 || plan.maxEvidenceAgeMs > 86_400_000
    || (plan.phase === 'active' && !Number.isFinite(time(plan.after)))) { unknown.push('regional_plan_incomplete'); return result; }
  if (snapshot?.accountRef !== plan.accountRef || snapshot?.complete !== true || !text(snapshot?.revision) || !Number.isFinite(time(snapshot?.observedAt))
    || !unique(snapshot?.availableRegionKeys) || snapshot.availableRegionKeys.length > 64 || !text(snapshot?.earthRegionKey) || !Array.isArray(snapshot?.settings) || snapshot.settings.length > 64
    || !Array.isArray(snapshot?.certificates) || snapshot.certificates.length > 128 || !Array.isArray(snapshot?.trustStores) || snapshot.trustStores.length > 256
    || !Array.isArray(snapshot?.probes) || snapshot.probes.length > 32) { unknown.push('regional_inventory_incomplete'); return result; }
  if (!plan.allowedRegionKeys.includes(plan.regionKey)) failures.push('processing_region_outside_policy');
  if (!snapshot.availableRegionKeys.includes(plan.regionKey)) failures.push('region_not_entitled');
  result.scope = plan.regionKey === snapshot.earthRegionKey ? 'EARTH_UNRESTRICTED' : 'REGIONAL_CONFIGURATION';
  if (result.scope === 'EARTH_UNRESTRICTED' && plan.requireRegionalKey) failures.push('earth_does_not_preserve_regional_restriction');
  const settings = snapshot.settings.filter(row => row?.regionKey === plan.regionKey);
  if (settings.length !== 1) { unknown.push('region_settings_missing_or_duplicated'); result.verdict = verdict(failures, unknown); return result; }
  const setting = settings[0];
  if (setting.tlsEnabled !== true) {
    (setting.tlsEnabled === false ? failures : unknown).push('tls_inspection_not_enabled');
    result.verdict = verdict(failures, unknown); return result;
  }
  if (plan.phase === 'active' && snapshot.activeRegionKey !== plan.regionKey) failures.push('destination_region_not_active');
  if (plan.phase === 'active' && !(time(snapshot.observedAt) >= time(plan.after))) unknown.push('snapshot_precedes_switch');
  const certificates = snapshot.certificates.filter(row => row?.id === setting.certificateId);
  if (!validId(setting.certificateId) || certificates.length !== 1) { unknown.push('selected_certificate_missing_or_duplicated'); result.verdict = verdict(failures, unknown); return result; }
  const certificate = certificates[0];
  result.certificateId = certificate.id;
  if (certificate.regionKey !== plan.regionKey) failures.push('certificate_assigned_to_other_region');
  if (plan.requireRegionalKey && certificate.keyScope !== 'regional') (certificate.keyScope === 'global' ? failures : unknown).push('regional_key_scope_unconfirmed');
  if (!['cloudflare_managed', 'customer_managed'].includes(certificate.management)) unknown.push('certificate_management_unknown');
  if (!Number.isFinite(time(certificate.notBefore)) || !Number.isFinite(time(certificate.notAfter)) || !(time(certificate.notAfter) > time(certificate.notBefore))) unknown.push('certificate_validity_unknown');
  else if (time(snapshot.observedAt) < time(certificate.notBefore) || time(snapshot.observedAt) >= time(certificate.notAfter)) failures.push('certificate_not_currently_valid');
  if (!['available', 'selected', 'in_use'].includes(certificate.status)) unknown.push('certificate_state_unknown');
  if (plan.phase === 'active' && certificate.status !== 'in_use') unknown.push('selected_certificate_not_confirmed_in_use');
  if (certificate.status === 'in_use' && snapshot.activeRegionKey !== plan.regionKey) failures.push('in_use_state_contradicts_active_region');
  const fresh = observedAt => Number.isFinite(time(observedAt)) && time(observedAt) <= time(snapshot.observedAt)
    && time(snapshot.observedAt) - time(observedAt) <= plan.maxEvidenceAgeMs;
  for (const id of plan.requiredStoreIds) {
    const stores = snapshot.trustStores.filter(row => row?.storeId === id && row?.certificateId === certificate.id);
    if (stores.length !== 1 || !fresh(stores[0]?.observedAt)) unknown.push(`${id}:trust_inventory_missing_or_stale`);
    else if (stores[0].trusted !== true) (stores[0].trusted === false ? failures : unknown).push(`${id}:certificate_not_trusted`);
    if (plan.phase === 'active') {
      const probes = snapshot.probes.filter(row => row?.storeId === id);
      if (probes.length !== 1 || !validId(probes[0]?.connectionId) || !fresh(probes[0]?.observedAt)
        || !(time(probes[0]?.startedAt) >= time(plan.after)) || !(time(probes[0]?.observedAt) >= time(probes[0]?.startedAt))) { unknown.push(`${id}:fresh_probe_missing`); continue; }
      const probe = probes[0];
      if (probe.certificateId !== certificate.id) unknown.push(`${id}:probe_certificate_not_correlated`);
      if (probe.tlsVerified !== true) (probe.tlsVerified === false ? failures : unknown).push(`${id}:tls_verification_unconfirmed`);
      if (probe.inspectionObserved !== true) (probe.inspectionObserved === false ? failures : unknown).push(`${id}:inspection_unconfirmed`);
      if (probe.httpStatus !== 200 || probe.contentMatches !== true) unknown.push(`${id}:expected_application_response_unconfirmed`);
    }
  }
  result.verdict = verdict(failures, unknown);
  return result;
}

/** Separate preparation, newly established connections after switch, and rollback. */
export function reviewRegionalSwitch(input) {
  const failures = [], unknown = [];
  const plan = input?.plan;
  if (!object(plan) || !text(plan.fromRegionKey) || !text(plan.toRegionKey) || plan.fromRegionKey === plan.toRegionKey
    || !Number.isFinite(time(plan.changedAt)) || !(time(plan.rollbackAt) > time(plan.changedAt))) {
    return { verdict: 'UNKNOWN', failures, unknown: ['switch_plan_incomplete'], action: 'REPORT_ONLY' };
  }
  const common = { accountRef: plan.accountRef, allowedRegionKeys: plan.allowedRegionKeys, requiredStoreIds: plan.requiredStoreIds,
    requireRegionalKey: plan.requireRegionalKey, maxEvidenceAgeMs: plan.maxEvidenceAgeMs };
  const prepared = reviewRegionalSnapshot(input.before, { ...common, regionKey: plan.toRegionKey, phase: 'prepared' });
  const active = reviewRegionalSnapshot(input.after, { ...common, regionKey: plan.toRegionKey, phase: 'active', after: plan.changedAt });
  const rollback = reviewRegionalSnapshot(input.rollback, { ...common, regionKey: plan.fromRegionKey, phase: 'active', after: plan.rollbackAt });
  if (input.before?.activeRegionKey !== plan.fromRegionKey || !(time(input.before?.observedAt) < time(plan.changedAt))) unknown.push('before_snapshot_unconfirmed');
  if (!(time(input.after?.observedAt) < time(plan.rollbackAt))) unknown.push('after_snapshot_not_between_switches');
  if (prepared.certificateId && active.certificateId && prepared.certificateId !== active.certificateId) failures.push('certificate_changed_after_preparation');
  const previous = Array.isArray(input.before?.settings) ? input.before.settings.find(row => row?.regionKey === plan.fromRegionKey)?.certificateId : null;
  const retained = Array.isArray(input.after?.settings) ? input.after.settings.find(row => row?.regionKey === plan.fromRegionKey)?.certificateId : null;
  const retainedCertificates = Array.isArray(input.after?.certificates) ? input.after.certificates.filter(row => row?.id === previous) : [];
  if (!validId(previous) || retained !== previous || retainedCertificates.length !== 1
    || retainedCertificates[0]?.regionKey !== plan.fromRegionKey || !['available', 'selected'].includes(retainedCertificates[0]?.status)
    || rollback.certificateId !== previous) unknown.push('rollback_certificate_not_retained');
  const activeIds = Array.isArray(input.after?.probes) ? new Set(input.after.probes.map(row => row?.connectionId)) : new Set();
  if (Array.isArray(input.rollback?.probes) && input.rollback.probes.some(row => activeIds.has(row?.connectionId))) unknown.push('connection_reused_across_switches');
  for (const [phase, result] of [['prepared', prepared], ['active', active], ['rollback', rollback]]) {
    failures.push(...result.failures.map(reason => `${phase}:${reason}`));
    unknown.push(...result.unknown.map(reason => `${phase}:${reason}`));
  }
  return { verdict: verdict(failures, unknown), phases: { prepared, active, rollback }, failures, unknown,
    action: 'REPORT_ONLY', geographicEnforcement: 'NOT_MEASURED', providerQualification: 'NOTRUN' };
}
