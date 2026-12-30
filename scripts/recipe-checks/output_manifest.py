"""Inspect trusted local copies of the v1 demonstration Worker only. No deploy."""
import argparse
from hashlib import sha256
import json
from pathlib import Path


INPUTS = ('cloudflare.config.ts', 'package.json', 'package-lock.json',
          'vite.config.js', 'worker.js', 'wrangler.jsonc')


def file_hash(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError('missing or linked file')
    return sha256(path.read_bytes()).hexdigest()


def digest(root):
    if not root.is_dir() or root.is_symlink() or root.is_junction():
        raise ValueError('linked root')
    base = root.resolve(strict=True)
    records = {}
    for entry in sorted(base.rglob('*')):
        if entry.is_symlink() or entry.is_junction() or not entry.resolve().is_relative_to(base):
            raise ValueError('linked output')
        if entry.is_dir():
            continue
        records[entry.relative_to(base).as_posix()] = file_hash(entry)
    return records


def manifest(root, project, mode):
    if mode not in ('default', 'staging') or project.is_symlink() or project.is_junction():
        raise ValueError('unexpected project or mode')
    files = digest(root)
    config = 'workers/default/worker.config.json'
    if set(files) != {'config.json', config, 'workers/default/bundle/index.js'}:
        raise ValueError('unexpected output layout for this fixture')
    target = json.loads((root/config).read_text(encoding='utf-8'))
    production = mode == 'default'
    build = json.loads((root/'config.json').read_text(encoding='utf-8'))
    expected_build = dict(producer=dict(name='@cloudflare/vite-plugin', version='2.2.3'),
                          settings=dict(accountId='a' * 32),
                          buildContext=dict(isPreview=False, mode='production' if production else mode))
    if build != expected_build:
        raise ValueError('unexpected producer, account or build mode')
    host = 'demo' if production else 'staging'
    schedule = '15 2 * * *' if production else '45 3 * * *'
    triggers = [dict(type='fetch', pattern=f'{host}.example.org/recipe/*', zone='example.org'),
                dict(type='scheduled', schedule=schedule)]
    if target.get('triggers') != triggers:
        raise ValueError('unexpected route, zone or schedule')
    if (target.get('compatibilityDate') != '2026-12-01'
            or target.get('compatibilityFlags') != ['nodejs_compat']):
        raise ValueError('unexpected compatibility settings')
    name = 'recipe-fixture' if production else 'recipe-fixture-staging'
    if target['name'] != name:
        raise ValueError('unexpected Worker')
    expected = {'COLOR': {'type':'text', 'value':'blue' if production else 'green'}}
    if production:
        expected.update(DEMO_KV={'type':'kv','id':'1'*32},
                        DEMO_BUCKET={'type':'r2','name':'local-demo-bucket'},
                        COUNTER={'type':'durable-object','worker':name,'exportName':'Counter'})
    if target['env'] != expected:
        raise ValueError('unexpected bindings')
    if target.get('exports') != {'Counter': {'type': 'durable-object', 'storage': 'sqlite'}}:
        raise ValueError('unexpected exports')
    if (target.get('manifest') != dict(type='partial', mainModule='index.js', modules={})
            or set(target) != {'name', 'compatibilityDate', 'compatibilityFlags', 'triggers',
                               'env', 'exports', 'manifest'}):
        raise ValueError('unexpected Worker configuration')
    inputs = {item: file_hash(project/item) for item in INPUTS}
    details = dict(name=name,mode=mode,files=files,inputs=inputs,deploy=False)
    return dict(details=details, sha256=sha256(json.dumps(details,sort_keys=True).encode()).hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root', type=Path)
    parser.add_argument('project', type=Path)
    parser.add_argument('mode', choices=['default','staging'])
    args = parser.parse_args()
    print(json.dumps(manifest(args.root,args.project,args.mode), indent=2))
