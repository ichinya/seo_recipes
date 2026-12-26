// Offline qualification helpers. No default transport, credential storage, or policy replay.
export const DEVICE_GRANT = 'urn:ietf:params:oauth:grant-type:device_code';
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const text = value => typeof value === 'string' && value.trim().length > 0;
const positive = value => Number.isSafeInteger(value) && value > 0;

function httpsUrl(value) {
  if (!text(value)) throw new TypeError('HTTPS URL required');
  const parsed = new URL(value);
  if (parsed.protocol !== 'https:' || parsed.username || parsed.password || parsed.hash) {
    throw new TypeError('HTTPS URL without credentials or fragment required');
  }
  return parsed.href;
}

// Operates on a retrieved configuration copy; does not send an API request.
export function enableDeviceFlowCopy(application) {
  if (!object(application)) throw new TypeError('Application configuration required');
  const copy = structuredClone(application);
  if (copy.oauth_configuration !== undefined && !object(copy.oauth_configuration)) {
    throw new TypeError('Invalid OAuth configuration');
  }
  const oauth = copy.oauth_configuration ?? {};
  if (oauth.device_authorization !== undefined && !object(oauth.device_authorization)) {
    throw new TypeError('Invalid device authorization configuration');
  }
  copy.oauth_configuration = {
    ...oauth, enabled: true,
    device_authorization: { ...oauth.device_authorization, enabled: true },
  };
  return copy;
}

// kind and endpointOrigins are our inventory/qualification annotations, not vendor fields.
export function prepareDeviceRequest({ application, metadata, clientId, resource, trustedIssuer, endpointOrigins }) {
  if (!object(application) || !['self_hosted', 'mcp_server'].includes(application.kind)) {
    throw new TypeError('Unsupported application kind for device flow');
  }
  if (application.oauth_configuration?.enabled !== true || application.oauth_configuration?.device_authorization?.enabled !== true) {
    throw new TypeError('Device flow not enabled on this application');
  }
  if (!object(metadata) || metadata.issuer !== trustedIssuer || !text(trustedIssuer)) {
    throw new TypeError('Authorization server issuer mismatch');
  }
  httpsUrl(trustedIssuer);
  if (!Array.isArray(metadata.grant_types_supported) || !metadata.grant_types_supported.includes(DEVICE_GRANT)) {
    throw new TypeError('Device grant missing from metadata');
  }
  if (!text(clientId) || !Array.isArray(endpointOrigins) || endpointOrigins.length === 0) {
    throw new TypeError('Client and independently approved endpoint origins required');
  }
  const approved = new Set(endpointOrigins.map(value => {
    const url = new URL(httpsUrl(value));
    if (url.pathname !== '/' || url.search) throw new TypeError('Endpoint origin must not contain a path or query');
    return url.origin;
  }));
  const deviceEndpoint = httpsUrl(metadata.device_authorization_endpoint);
  const tokenEndpoint = httpsUrl(metadata.token_endpoint);
  for (const endpoint of [deviceEndpoint, tokenEndpoint]) {
    if (!approved.has(new URL(endpoint).origin)) throw new TypeError('Unapproved endpoint origin');
  }
  const applicationResource = httpsUrl(resource);
  if (application.resource !== applicationResource) throw new TypeError('Resource outside qualified application inventory');
  return {
    url: deviceEndpoint, tokenEndpoint, method: 'POST', redirect: 'error',
    headers: { 'content-type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({ client_id: clientId, resource: applicationResource }).toString(),
  };
}

export function describeAuthorizationContext(evidence) {
  const expected = evidence?.expected;
  const browser = evidence?.approvingBrowser;
  const observed = evidence?.evaluation;
  const issues = [];
  if (!object(expected) || !object(browser) || !object(observed)) issues.push('missing_context');
  for (const key of ['applicationId', 'clientId', 'resource', 'policyRevision']) {
    if (!text(expected?.[key]) || expected[key] !== observed?.[key]) issues.push(key + '_mismatch_or_missing');
  }
  if (!text(browser?.contextId) || observed?.contextId !== browser.contextId || observed?.contextSource !== 'approving_browser') {
    issues.push('evaluation_not_bound_to_approving_browser');
  }
  if (!text(browser?.sourceIp) || !text(browser?.deviceId)) issues.push('browser_identity_evidence_missing');
  if (!['allow', 'deny'].includes(observed?.decision)) issues.push('policy_decision_unknown');
  return {
    state: issues.length ? 'INCOMPLETE_CONTEXT' : 'MATCHED_CONTEXT', issues,
    observedDecision: ['allow', 'deny'].includes(observed?.decision) ? observed.decision : null,
    policyReplayed: false, remoteCliPostureVerified: false, liveQualification: 'NOTRUN',
  };
}

// Injected transport returns {status, body}. It must honor request.timeoutMs/signal.
// now() is a monotonic millisecond clock; wait(ms) must not resolve before ms elapses.
// An embedding client is responsible for transport deadlines and approved endpoint discovery.
export async function pollDeviceGrant({ deviceResponse, clientId, tokenEndpoint, transport, now, wait, signal, onPrompt = () => {}, onEvent = () => {}, maxPolls = 128 }) {
  if (!object(deviceResponse) || !text(clientId) || !text(deviceResponse.device_code) || !text(deviceResponse.user_code)) {
    throw new TypeError('Device response and registered client required');
  }
  const endpoint = httpsUrl(tokenEndpoint);
  const verificationUri = httpsUrl(deviceResponse.verification_uri);
  const completeUri = deviceResponse.verification_uri_complete === undefined ? undefined : httpsUrl(deviceResponse.verification_uri_complete);
  if (completeUri && new URL(completeUri).origin !== new URL(verificationUri).origin) {
    throw new TypeError('Verification URI origins differ');
  }
  const seconds = deviceResponse.interval === undefined ? 5 : deviceResponse.interval;
  const deviceCode = deviceResponse.device_code;
  if (!positive(seconds) || !positive(deviceResponse.expires_in) || !positive(maxPolls) || maxPolls > 10000) {
    throw new TypeError('Positive bounded polling parameters required');
  }
  if (typeof transport !== 'function' || typeof now !== 'function' || typeof wait !== 'function') {
    throw new TypeError('Explicit transport, monotonic clock and wait required');
  }
  let intervalMs = seconds * 1000;
  let lastTime = now();
  const expiresAt = lastTime + deviceResponse.expires_in * 1000;
  if (!Number.isSafeInteger(lastTime) || lastTime < 0 || !Number.isSafeInteger(expiresAt) || !Number.isSafeInteger(intervalMs)) {
    throw new TypeError('Clock or duration out of range');
  }
  const readClock = () => {
    const value = now();
    if (!Number.isSafeInteger(value) || value < lastTime) throw new TypeError('Invalid monotonic clock');
    lastTime = value;
    return value;
  };
  let polls = 0;
  const finish = (state, extra = {}) => {
    onEvent({ state, polls, intervalMs });
    return { state, polls, intervalMs, ...extra };
  };
  if (signal?.aborted) return finish('CANCELLED');
  onPrompt({ verification_uri: verificationUri, user_code: deviceResponse.user_code, ...(completeUri ? { verification_uri_complete: completeUri } : {}) });
  while (polls < maxPolls) {
    if (signal?.aborted) return finish('CANCELLED');
    const beforeWait = readClock();
    if (beforeWait >= expiresAt) return finish('EXPIRED');
    // At the expiry boundary no new token request is made.
    const delay = Math.min(intervalMs, expiresAt - beforeWait);
    try {
      await wait(delay);
    } catch {
      return finish(signal?.aborted ? 'CANCELLED' : 'WAIT_ERROR');
    }
    if (signal?.aborted) return finish('CANCELLED');
    const started = readClock();
    if (started < beforeWait + delay) throw new TypeError('Wait returned before polling interval');
    if (started >= expiresAt) return finish('EXPIRED');
    polls += 1;
    let response;
    try {
      response = await transport({
        url: endpoint, method: 'POST', redirect: 'error', signal,
        timeoutMs: expiresAt - started,
        headers: { 'content-type': 'application/x-www-form-urlencoded' },
        body: new URLSearchParams({ client_id: clientId, grant_type: DEVICE_GRANT, device_code: deviceCode }).toString(),
      });
    } catch (error) {
      if (signal?.aborted) return finish('CANCELLED');
      if (readClock() >= expiresAt) return finish('EXPIRED');
      if (error?.code !== 'ETIMEDOUT') return finish('TRANSPORT_ERROR');
      intervalMs = Math.min(intervalMs * 2, expiresAt - lastTime);
      onEvent({ state: 'TIMEOUT_BACKOFF', polls, intervalMs });
      continue;
    }
    if (signal?.aborted) return finish('CANCELLED');
    if (readClock() >= expiresAt) return finish('EXPIRED');
    if (!object(response) || !Number.isInteger(response.status) || !object(response.body)) return finish('INVALID_RESPONSE');
    const body = response.body;
    if (Object.hasOwn(body, 'error') && Object.hasOwn(body, 'access_token')) return finish('INVALID_RESPONSE');
    if (response.status === 200) {
      if (Object.hasOwn(body, 'error') || !text(body.access_token) || typeof body.token_type !== 'string' || body.token_type.toLowerCase() !== 'bearer') {
        return finish('INVALID_RESPONSE');
      }
      if (body.expires_in !== undefined && (!positive(body.expires_in) || !Number.isSafeInteger(lastTime + body.expires_in * 1000))) {
        return finish('INVALID_RESPONSE');
      }
      return finish('AUTHORIZED', { token: { accessToken: body.access_token, tokenType: 'Bearer', expiresAtMs: body.expires_in === undefined ? null : lastTime + body.expires_in * 1000 } });
    }
    if (response.status !== 400) return finish('HTTP_ERROR');
    if (body.error === 'authorization_pending') {
      onEvent({ state: 'PENDING', polls, intervalMs });
      continue;
    }
    if (body.error === 'slow_down') {
      intervalMs += 5000;
      onEvent({ state: 'SLOW_DOWN', polls, intervalMs });
      continue;
    }
    const errors = { access_denied: 'DENIED', expired_token: 'EXPIRED', unauthorized_client: 'UNAUTHORIZED_CLIENT' };
    return finish(typeof body.error === 'string' && Object.hasOwn(errors, body.error) ? errors[body.error] : 'OAUTH_ERROR');
  }
  return finish('POLL_LIMIT');
}
