"""Offline application policy contract, NOT a PHP Cookie/CookiePlugin implementation.

This deliberately narrow ASCII-DNS profile uses an explicit allowlist of cookie
Domain scopes. It does not implement a public suffix list, IDNA or a cookie jar.
"""

from dataclasses import dataclass
import ipaddress
import re

LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", re.ASCII)


def host(value):
    if not isinstance(value, str) or not value.isascii() or not 1 <= len(value) <= 253:
        raise ValueError("Expected an ASCII DNS hostname")
    value = value.lower()
    labels = value.split(".")
    if not all(LABEL.fullmatch(label) for label in labels):
        raise ValueError("Invalid DNS label")
    if any(label.startswith("xn--") for label in labels):
        raise ValueError("IDNA labels require a separate profile")
    try:
        ipaddress.ip_address(value)
    except ValueError:
        pass
    else:
        raise ValueError("IP addresses are outside this policy")
    # URL stacks can interpret numeric tails as legacy IPv4 forms. Reject them
    # rather than normalizing shorthand, decimal/octal integers or hex labels.
    if re.fullmatch(r"(?:[0-9]+|0x[0-9a-f]+)", labels[-1]):
        raise ValueError("Ambiguous numeric host is outside this policy")
    return value


def domain_matches(request_host, cookie_domain):
    request_host, cookie_domain = host(request_host), host(cookie_domain)
    return request_host == cookie_domain or request_host.endswith("." + cookie_domain)


@dataclass(frozen=True)
class CookieScope:
    origin: str
    domain: str
    host_only: bool


def accept_scope(origin_host, domain_attribute, permitted_domain_scopes):
    """Model intake of a cookie scope; None means the Domain attribute was absent."""
    origin = host(origin_host)
    if domain_attribute is None:
        return CookieScope(origin, origin, True)
    if not isinstance(domain_attribute, str):
        raise ValueError("Invalid Domain attribute")
    # One optional leading dot is accepted; empty, repeated and trailing dots fail.
    domain = host(domain_attribute.removeprefix("."))
    allowed = {host(value) for value in permitted_domain_scopes}
    if "." not in domain or domain not in allowed or not domain_matches(origin, domain):
        raise ValueError("Origin cannot set this cookie scope")
    return CookieScope(origin, domain, False)


def eligible(scope, request_host):
    """Only the domain decision: expiry, path, Secure and jar isolation are separate."""
    request = host(request_host)
    return request == scope.origin if scope.host_only else domain_matches(request, scope.domain)
