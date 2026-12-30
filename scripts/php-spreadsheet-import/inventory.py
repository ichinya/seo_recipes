"""Compare a release lock with the OpenSpout version reported by a worker."""
import json
import re
import sys
from pathlib import Path


def release(value):
    if not isinstance(value, str) or not re.fullmatch(r'v?(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}', value):
        return None
    return tuple(map(int, value.removeprefix('v').split('.')))


def classify(version):
    if version is None:
        return 'UNKNOWN'
    if (3, 4, 0) <= version < (4, 33, 1) or (5, 0, 0) <= version < (5, 16, 1):
        return 'AFFECTED'
    if version[0] in (4, 5):
        return 'PATCHED'
    return 'OUTSIDE_MATRIX'


def assess(lock, installed):
    packages = lock.get('packages') if isinstance(lock, dict) else None
    if not isinstance(packages, list) or not all(isinstance(p, dict) and p.get('name') for p in packages):
        return 'UNKNOWN'
    matches = [p for p in packages if p['name'] == 'openspout/openspout']
    if len(matches) != 1:
        return 'UNKNOWN'
    locked, runtime = release(matches[0].get('version')), release(installed)
    if locked is None or runtime is None:
        return 'UNKNOWN'
    if locked != runtime:
        return 'MISMATCH'
    return classify(locked)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        print('Usage: inventory.py composer.lock INSTALLED_VERSION', file=sys.stderr)
        sys.exit(2)
    try:
        result = assess(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')), sys.argv[2])
    except (OSError, ValueError):
        sys.exit(2)
    print(result)
    sys.exit(0 if result == 'PATCHED' else 1)
