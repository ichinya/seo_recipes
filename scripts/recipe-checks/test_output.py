from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import json
from output_manifest import manifest


class Output(unittest.TestCase):
    def test_artifact(self):
        with TemporaryDirectory() as folder:
            project = Path(folder)
            out = project / 'output'
            worker = out/'workers/default'
            (worker/'bundle').mkdir(parents=True)
            for item in ['cloudflare.config.ts','package-lock.json','vite.config.js','worker.js']:
                (project/item).write_text('input')
            (out/'config.json').write_text('{}')
            config = worker/'worker.config.json'
            data = dict(name='recipe-fixture-staging', env={'COLOR':{'type':'text','value':'green'}},
                        exports={'Counter':{'storage':'sqlite'}})
            config.write_text(json.dumps(data))
            bundle = worker/'bundle/index.js'
            bundle.write_text('reviewed')
            original = manifest(out,project,'staging')
            with self.assertRaises(ValueError):
                manifest(out,project,'default')
            bundle.write_text('changed')
            self.assertNotEqual(original['sha256'],manifest(out,project,'staging')['sha256'])
            config.write_text(json.dumps(data | {'env':{}}))
            with self.assertRaises(ValueError):
                manifest(out,project,'staging')
            config.write_text(json.dumps(data))
            (out/'unplanned.txt').write_text('private canary')
            with self.assertRaises(ValueError):
                manifest(out,project,'staging')
