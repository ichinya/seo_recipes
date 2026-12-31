"""Read npm v2/v3 locks and build inputs without loading any JS or npm packages."""
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
LOCKS = {'package-lock.json', 'scripts/browser-run-seo-audit/package-lock.json',
         'scripts/workers-fetch-redirect-security/package-lock.json'}
NAMES = {'html-minifier', 'html-minifier-next', 'html-minifier-terser'}
OPTIONS = re.compile(
    r'\b(?:html-minifier(?:-next|-terser)?|decodeEntities|minify(?:HTML|CSS|JS|JSON|SVG|URLs)'
    r'|processScripts|customAttrCollapse|collapseWhitespace|removeComments|removeEmptyElements'
    r'|ignoreCustomFragments|transformIndexHtml|render:html|render:response)\b', re.I)
CONFIG = re.compile(r'(?:(?:vuepress|nuxt|vite|nitro|webpack)\.config\.[cm]?[jt]s|'
                    r'\.vuepress/config\.[cm]?[jt]s|vercel\.json)$')


def decision(name, version):
    if not isinstance(version, str) or not re.fullmatch(r'(?:0|[1-9][0-9]{0,6})(?:\.(?:0|[1-9][0-9]{0,6})){2}', version):
        return 'REVIEW'
    v = tuple(map(int, version.split('.')))
    if name == 'html-minifier':
        return 'AFFECTED_RANGE' if v < (5, 6, 4) else 'AT_OR_ABOVE_5.6.4'
    last = {'html-minifier-next': (9, 1, 4), 'html-minifier-terser': (8, 0, 0)}
    return 'AFFECTED_RANGE' if v <= last[name] else 'REVIEW'


def lock_rows(lock):
    packages = lock['packages']
    if lock['lockfileVersion'] not in (2, 3) or not isinstance(packages, dict) or '' not in packages:
        raise ValueError('expected npm lock v2/v3 with a root package')
    for path, entry in packages.items():
        if not isinstance(entry, dict):
            raise ValueError('invalid package entry')
        if not path:
            continue
        # npm stores the real name in "name" for aliases, including nested aliases.
        name = entry.get('name', path.rsplit('node_modules/', 1)[-1])
        if name in NAMES:
            version = entry.get('version')
            yield dict(path=path, name=name, version=version, result=decision(name, version))


def alias_target(packages, owner, alias):
    # Nearest installed dependency wins, including a hoisted alias.
    directory = Path(owner)
    for parent in (directory, *directory.parents):
        if parent.name == 'node_modules':
            continue
        candidate = (parent / 'node_modules' / alias).as_posix()
        if candidate in packages:
            return candidate
    return None


def unresolved_aliases(lock, resolved):
    installed = {(row['path'], row['name']) for row in resolved}
    for path, entry in lock['packages'].items():
        for field in ('dependencies', 'devDependencies', 'optionalDependencies', 'peerDependencies'):
            for alias, spec in entry.get(field, {}).items():
                if not isinstance(spec, str) or not spec.startswith('npm:'):
                    continue
                name = spec[4:].split('@', 1)[0]
                if name in NAMES and (alias_target(lock['packages'], path, alias), name) not in installed:
                    yield dict(path=path, alias=alias, name=name, version=None, result='REVIEW')


def inventory(root):
    report = dict(locks={}, inputs=[], review=[])

    def stop(error):
        raise error

    for base, dirs, files in os.walk(root, onerror=stop):
        dirs[:] = sorted(set(dirs) - {'.git', 'node_modules', 'dist', '.nuxt', '.output', '.temp', '.cache'})
        for filename in sorted(files):
            path = Path(base) / filename
            key = path.relative_to(root).as_posix()
            if filename == 'package-lock.json':
                lock = json.loads(path.read_text(encoding='utf8'))
                rows = list(lock_rows(lock))
                report['locks'][key] = rows + list(unresolved_aliases(lock, rows))
            elif filename == 'package.json' or CONFIG.search(key) or key.startswith('.github/workflows/'):
                report['inputs'].append(key)
                for number, line in enumerate(path.read_text(encoding='utf8').splitlines(), 1):
                    for match in OPTIONS.finditer(line):
                        report['review'].append(dict(file=key, line=number, term=match.group()))
    if not LOCKS.issubset(report['locks']):
        raise ValueError('missing a tracked package-lock.json')
    return report


if __name__ == '__main__':
    try:
        result = inventory(ROOT)
    except (OSError, KeyError, TypeError, ValueError, AttributeError) as error:
        print(error, file=sys.stderr)
        sys.exit(2)
    print(json.dumps(result, indent=2, sort_keys=True))
    sys.exit(int(bool(result['review']) or any(result['locks'].values())))
