"""Inspect trusted local copies of the v1 demonstration Worker only. No deploy."""
import argparse
from hashlib import sha256
import json
from pathlib import Path


def digest(root):
    if root.is_symlink() or root.is_junction():
        raise ValueError('linked root')
    base = root.resolve(strict=True)
    records = {}
    for entry in sorted(base.rglob('*')):
        if entry.is_symlink() or entry.is_junction() or not entry.resolve().is_relative_to(base):
            raise ValueError('linked output')
        if entry.is_dir():
            continue
        if not entry.is_file() or entry.stat().st_nlink != 1:
            raise ValueError('unexpected file type')
        records[entry.relative_to(base).as_posix()] = sha256(entry.read_bytes()).hexdigest()
    return records


def manifest(root, project, mode):
    files = digest(root)
    config = 'workers/default/worker.config.json'
    if set(files) != {'config.json', config, 'workers/default/bundle/index.js'}:
        raise ValueError('unexpected output layout for this fixture')
    target = json.loads((root/config).read_text(encoding='utf-8'))
    production = mode == 'default'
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
    if target['exports']['Counter']['storage'] != 'sqlite':
        raise ValueError('unexpected storage')
    inputs = {}
    for item in ['cloudflare.config.ts','package-lock.json','vite.config.js','worker.js']:
        p = project/item
        if p.is_symlink() or not p.is_file():
            raise ValueError('missing or linked input')
        inputs[item] = sha256(p.read_bytes()).hexdigest()
    details = dict(name=name,mode=mode,files=files,inputs=inputs,deploy=False)
    return dict(details=details, sha256=sha256(json.dumps(details,sort_keys=True).encode()).hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('root', type=Path)
    parser.add_argument('project', type=Path)
    parser.add_argument('mode', choices=['default','staging'])
    args = parser.parse_args()
    print(json.dumps(manifest(args.root,args.project,args.mode), indent=2))
