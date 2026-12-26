const label = value => typeof value === 'string' && /^[a-zA-Z0-9_.-]{1,80}$/.test(value);
const instant = value => typeof value === 'string' && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(value) && Number.isFinite(Date.parse(value)) && new Date(value).toISOString() === value.replace('Z', '.000Z');

/** Normalized observations, not the schema of WARP, Access, or Entra sign-in logs. */
export function reviewWarpConditionalAccess(input) {
  const context = input?.context;
  const known = context && ['requestId', 'applicationId', 'deviceId'].every(key => label(context[key])) && instant(context.observedAt);
  const bound = observation => known && observation && ['requestId', 'applicationId', 'deviceId', 'observedAt'].every(key => observation[key] === context[key]);
  const connection = input?.transport;
  let transport = 'UNKNOWN';
  if (bound(connection)) {
    if (connection.tcpConnected === false || connection.tlsVerified === false) transport = 'FAILED';
    else if (connection.tcpConnected === true && connection.tlsVerified === true && Number.isInteger(connection.httpStatus) && connection.httpStatus >= 100 && connection.httpStatus <= 599) transport = 'AVAILABLE';
  }
  const identity = input?.identityDecision;
  let conditionalAccess = 'UNKNOWN';
  if (bound(identity) && identity.source === 'idp_conditional_access' && label(identity.policyId) && label(identity.evidenceId)) {
    if (identity.decision === 'deny') conditionalAccess = 'DENIED';
    if (identity.decision === 'allow') conditionalAccess = 'ALLOWED';
  }
  // HTTP 200 may be the sign-in/challenge page. Identity allowance is not content delivery.
  const content = input?.applicationResponse;
  const application = bound(content) && typeof content.expectedMarkerPresent === 'boolean'
    ? content.expectedMarkerPresent ? 'EXPECTED_CONTENT' : 'CONTENT_NOT_CONFIRMED' : 'UNKNOWN';
  return { transport, conditionalAccess, application, providerIncidentAttribution: 'NOT_ESTABLISHED', action: 'REPORT_ONLY', providerQualification: 'NOT_RUN' };
}
