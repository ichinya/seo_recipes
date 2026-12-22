import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { reviewWarpConditionalAccess } from './warp-conditional-access.mjs';

const fixture = JSON.parse(readFileSync(new URL('./sql-observability-2026-12-22.json', import.meta.url), 'utf8'));
globalThis.fetch = () => { throw new Error('External network forbidden'); };
const review = change => { const input = structuredClone(fixture.warpBase); change?.(input); return reviewWarpConditionalAccess(input); };

test('successful transport and a correlated IdP denial are independent outcomes', () => {
  const result = review(); assert.equal(result.transport, 'AVAILABLE'); assert.equal(result.conditionalAccess, 'DENIED');
  assert.equal(result.application, 'CONTENT_NOT_CONFIRMED'); assert.equal(result.providerIncidentAttribution, 'NOT_ESTABLISHED');
});
test('HTTP 200 sign-in page does not mean application content or allowed policy', () => {
  const result = review(input => { input.transport.httpStatus = 200; });
  assert.equal(result.transport, 'AVAILABLE'); assert.equal(result.conditionalAccess, 'DENIED'); assert.equal(result.application, 'CONTENT_NOT_CONFIRMED');
});
test('HTTP 403 without IdP policy evidence does not diagnose Conditional Access', () => {
  const result = review(input => { delete input.identityDecision; });
  assert.equal(result.transport, 'AVAILABLE'); assert.equal(result.conditionalAccess, 'UNKNOWN');
});
for (const field of ['requestId', 'applicationId', 'deviceId', 'observedAt']) test(`unrelated or stale IdP ${field} cannot be attributed to this connection`, () => {
  assert.equal(review(input => { input.identityDecision[field] = 'fixture-other'; }).conditionalAccess, 'UNKNOWN');
});
test('successful control URL does not establish transport to a different application', () => {
  const result = review(input => { input.transport.applicationId = 'fixture-control-app'; });
  assert.equal(result.transport, 'UNKNOWN'); assert.equal(result.conditionalAccess, 'DENIED');
});
test('transport failure does not erase independently correlated identity evidence', () => {
  const result = review(input => { input.transport.tcpConnected = false; });
  assert.equal(result.transport, 'FAILED'); assert.equal(result.conditionalAccess, 'DENIED');
});
test('unverified TLS never becomes successful transport because an HTTP code exists', () => {
  assert.equal(review(input => { input.transport.tlsVerified = false; }).transport, 'FAILED');
  assert.equal(review(input => { delete input.transport.tlsVerified; }).transport, 'UNKNOWN');
});
test('Conditional Access allow alone does not deliver expected application content', () => {
  const result = review(input => { input.identityDecision.decision = 'allow'; });
  assert.equal(result.conditionalAccess, 'ALLOWED'); assert.equal(result.application, 'CONTENT_NOT_CONFIRMED');
});
test('unknown identity source or absent policy evidence cannot qualify a denial', () => {
  assert.equal(review(input => { input.identityDecision.source = 'http_status_guess'; }).conditionalAccess, 'UNKNOWN');
  assert.equal(review(input => { delete input.identityDecision.policyId; }).conditionalAccess, 'UNKNOWN');
  assert.equal(review(input => { delete input.identityDecision.evidenceId; }).conditionalAccess, 'UNKNOWN');
});
test('unknown timestamp and incomplete request context leave observations unknown', () => {
  assert.equal(review(input => { input.context.observedAt = '2026-02-30T00:00:00Z'; }).transport, 'UNKNOWN');
  assert.equal(review(input => { delete input.context.requestId; }).conditionalAccess, 'UNKNOWN');
});
test('normalized report omits personal/raw IdP data and cannot mutate policy', () => {
  const input = structuredClone(fixture.warpBase); input.identityDecision.rawToken = 'fixture-private-token'; input.identityDecision.email = 'fixture-private@example.test';
  const before = structuredClone(input); const report = reviewWarpConditionalAccess(input);
  assert.deepEqual(input, before); assert.doesNotMatch(JSON.stringify(report), /fixture-private|policyId|deviceId/);
  assert.equal(report.action, 'REPORT_ONLY'); assert.equal(report.providerQualification, 'NOT_RUN');
});
