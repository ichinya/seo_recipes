"""Small adapters over the existing local log-export evidence contract."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit, urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'vercel-log-export'))
import log_export
from log_export import known, strict_json, timestamp, utc, window

MAX_BYTES = 1024 * 1024
MAX_CAPTURES = 256


def load_json(path):
    with Path(path).open('rb') as stream:
        body = stream.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        raise ValueError('local JSON exceeds byte budget')
    return strict_json(body.decode('utf-8', errors='strict'))


def unique_captures(bundle):
    if not isinstance(bundle, dict) or type(bundle.get('schema_version')) is not int or bundle['schema_version'] != 1:
        raise ValueError('unsupported local evidence schema')
    captures = bundle.get('captures')
    if not isinstance(captures, list) or not 1 <= len(captures) <= MAX_CAPTURES:
        raise ValueError('invalid capture count')
    seen, signatures, repeats = {}, {}, []
    for row in captures:
        if not isinstance(row, dict) or not known(row.get('capture_id')):
            raise ValueError('local capture identity required')
        identity = row['capture_id']
        canonical = json.dumps(row, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        if identity in seen:
            if signatures[identity] != canonical:
                raise ValueError('conflicting local capture identity')
            repeats.append(identity)
        else:
            seen[identity] = deepcopy(row)
            signatures[identity] = canonical
    return list(seen.values()), repeats


def load_cdn(path):
    """Use the existing parser, hashes, paging and observation identities unchanged."""
    path = Path(path).resolve()
    root = path.parent
    def read(relative):
        target = (root / relative).resolve()
        if not target.is_relative_to(root):
            raise ValueError('CDN artifact escapes manifest directory')
        with target.open('rb') as stream:
            return stream.read(log_export.MAX_FILE_BYTES + 1)
    return log_export.analyze(load_json(path), read)


def public_url(value):
    """This local profile uses public diagnostic paths without userinfo/query/fragment."""
    if not known(value) or any(ord(char) < 33 for char in value):
        raise ValueError('invalid diagnostic URL')
    parsed = urlsplit(value)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        raise ValueError('unsupported diagnostic URL')
    port = parsed.port
    if port is not None and not 1 <= port <= 65535:
        raise ValueError('invalid URL port')
    host = parsed.hostname.lower()
    if ':' in host:
        host = '[' + host + ']'
    if port and port != {'http': 80, 'https': 443}[parsed.scheme]:
        host += ':' + str(port)
    return urlunsplit((parsed.scheme, host, parsed.path or '/', '', ''))


def version(value):
    if not isinstance(value, str) or len(value) > 64:
        return None
    parts = value.split('.')
    if len(parts) != 3 or not all(p.isascii() and p.isdigit() for p in parts):
        return None
    return tuple(map(int, parts))
