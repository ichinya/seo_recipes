"""Offline admission model for an HTTPS audit with a fixed set of test domains."""
import ipaddress
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

# Only this application profile. Do not copy patterns into SDK settings.
EXACT = {'shop.test'}
CHILD_OF = {'shop.test', 'static.test'}
BLOCK = {'admin.shop.test', 'private.static.test'}
LABEL = re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')
REDIRECTS = {301, 302, 303, 307, 308}


def hostname(url):
    if (not isinstance(url, str) or not url.isascii() or '\\' in url
            or any(ord(char) <= 32 or ord(char) == 127 for char in url)):
        return None
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return None
    if (parts.scheme != 'https' or not host or len(host) > 253
            or parts.netloc.lower() not in (host, host + ':443')):
        return None
    if any(not LABEL.fullmatch(label) or label.startswith('xn--') for label in host.split('.')):
        return None
    if any(host == name or host.endswith('.' + name) for name in BLOCK):
        return None
    if host in EXACT or host.partition('.')[2] in CHILD_OF:
        return host
    return None


def addresses(values):
    if not isinstance(values, list) or not values:
        return set()
    result = set()
    for raw in values:
        if not isinstance(raw, str) or '%' in raw:
            return set()
        try:
            ip = ipaddress.ip_address(raw)
        except ValueError:
            return set()
        if (not ip.is_global or ip.is_multicast or ip.is_reserved
                or getattr(ip, 'ipv4_mapped', None) is not None):
            return set()
        result.add(ip)
    return result


def evaluate(chain):
    if not isinstance(chain, list) or not 1 <= len(chain) <= 4:
        return 'LENGTH'
    seen = set()
    for index, hop in enumerate(chain):
        if not isinstance(hop, dict):
            return 'INVALID'
        url = hop.get('url')
        host = hostname(url)
        if host is None:
            return 'DOMAIN'
        # hostname() allows only HTTPS on port 443. Fragments never reach the server.
        parts = urlsplit(url)
        request = (host, parts.path or '/', parts.query)
        if request in seen:
            return 'LOOP'
        seen.add(request)
        allowed = addresses(hop.get('answers'))
        if not allowed or hop.get('resolved_host') != host:
            return 'DNS'
        if not (addresses([hop.get('peer')]) & allowed) or hop.get('tls_verified') is not True:
            return 'CONNECTION'
        status = hop.get('status')
        if type(status) is not int:
            return 'HTTP'
        if index + 1 == len(chain):
            return 'ACCEPT' if status == 200 and 'location' not in hop else 'HTTP'
        following = chain[index + 1]
        if (status not in REDIRECTS or not isinstance(following, dict)
                or not hop.get('location') or hop['location'] != following.get('url')):
            return 'REDIRECT'
    return 'INVALID'


if __name__ == '__main__':
    try:
        if len(sys.argv) != 2:
            raise ValueError
        decision = evaluate(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')))
    except (OSError, ValueError):
        sys.exit(2)
    print(decision)
    sys.exit(0 if decision == 'ACCEPT' else 1)
