"""Offline assertions for a redacted verifier trace. Never accepts or verifies a JWT."""
from dataclasses import dataclass

ISSUER = 'https://team.example.test'
KEYS = ISSUER + '/cdn-cgi/access/keys'
CERTS = ISSUER + '/cdn-cgi/access/certs'


@dataclass(frozen=True)
class Application:
    audience: str
    algorithm: str
    endpoint: str = KEYS
    validator: str = 'origin'


def text(value):
    return isinstance(value, str) and bool(value.strip())


def contains(values, required):
    return isinstance(values, list) and all(map(text, values)) and required in values


def lookup(snapshot, endpoint, now, kid, algorithm):
    if not isinstance(snapshot, dict) or snapshot.get('source') != endpoint:
        return 'KEY_SOURCE'
    deadline = snapshot.get('expires_at')
    if type(deadline) is not int or now >= deadline:
        return 'STALE'
    keys = snapshot.get('keys')
    if not isinstance(keys, list) or not all(isinstance(k, dict) and text(k.get('kid')) for k in keys):
        return 'KEY_SET'
    matches = [key for key in keys if key['kid'] == kid]
    if not matches:
        return 'MISSING'
    if len(matches) != 1 or matches[0].get('algorithm') != algorithm:
        return 'KEY_BINDING'
    return 'FOUND'


def check(app, trace, snapshot, refresh, now):
    """Check one simulated request for an editor page. Only PASS meets this profile."""
    if (not text(app.audience) or app.algorithm not in ('RS256', 'ML-DSA-44')
            or app.endpoint not in (KEYS, CERTS) or app.validator not in ('origin', 'cloudflared')
            or type(now) is not int):
        return 'CONFIG'
    if app.algorithm == 'ML-DSA-44' and (app.validator == 'cloudflared' or app.endpoint != KEYS):
        return 'UNSUPPORTED'
    if not isinstance(trace, dict) or trace.get('algorithm') != app.algorithm:
        return 'ALGORITHM'
    kid = trace.get('kid')
    if not text(kid):
        return 'KID'
    status = lookup(snapshot, app.endpoint, now, kid, app.algorithm)
    if status in ('MISSING', 'STALE'):
        try:
            snapshot = refresh(app.endpoint)
        except OSError:
            return 'REFRESH_FAILED'
        status = lookup(snapshot, app.endpoint, now, kid, app.algorithm)
    if status != 'FOUND':
        return status
    # In production the verifier must return claims from this exact successful call.
    proof = trace.get('verification')
    if (not isinstance(proof, dict) or proof.get('verified') is not True
            or proof.get('kid') != kid or proof.get('algorithm') != app.algorithm):
        return 'SIGNATURE'
    claims = proof.get('claims')
    if not isinstance(claims, dict) or claims.get('iss') != ISSUER:
        return 'ISSUER'
    aud = claims.get('aud')
    if not contains([aud] if isinstance(aud, str) else aud, app.audience):
        return 'AUDIENCE'
    if claims.get('type') != 'app' or not text(claims.get('sub')):
        return 'IDENTITY'
    if (any(type(claims.get(k)) is not int for k in ('exp', 'iat', 'nbf'))
            or not max(claims['iat'], claims['nbf']) <= now < claims['exp']):
        return 'TIME'
    # Local profile uses a normalized group list. No implicit roles on omission.
    if not contains(claims.get('groups'), 'editors'):
        return 'PERMISSION'
    return 'PASS'
