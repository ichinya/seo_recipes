from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import json
from output_manifest import manifest


def deployment_status(expected, receipt, active):
    """Reconcile a synthetic upload with independently read active deployment data."""
    if active is not None and active.get('environment') == expected['environment']:
        if active.get('deployment_id') and active.get('sha256') == expected['sha256']:
            if receipt is None:
                return 'unknown'
            if (receipt.get('deployment_id') == active['deployment_id']
                    and receipt.get('status') == 'accepted'):
                return 'verified'
            return 'unknown'
        if receipt and receipt.get('status') == 'failed' and active == expected['before']:
            return 'failed'
    return 'unknown'


def audit_status(events, expected_id, checkpoint):
    seen = {}
    for event in events:
        key = event['event_id']
        if key in seen and seen[key] != event:
            return 'conflict', checkpoint
        seen[key] = event
    matches = [e for e in seen.values() if e['deployment_id'] == expected_id
               and e['action'] == 'activate']
    if not matches:
        return 'gap', checkpoint
    return 'observed', max([checkpoint] + [e['sequence'] for e in matches])


class Reconciliation(unittest.TestCase):
    def test_upload_and_readback(self):
        before = dict(environment='staging', deployment_id='old', sha256='previous')
        expected = dict(environment='staging', sha256='approved', before=before)
        active = dict(environment='staging', deployment_id='new', sha256='approved')
        accepted = dict(status='accepted', deployment_id='new')
        # A timeout may happen after a successful upload. Re-read the receipt, never retry here.
        self.assertEqual(deployment_status(expected, None, active), 'unknown')
        self.assertEqual(deployment_status(expected, accepted, active), 'verified')
        self.assertEqual(deployment_status(expected, dict(status='failed'), before), 'failed')
        for other in (None, before, active | dict(environment='default'),
                      active | dict(sha256='other'), active | dict(deployment_id='unrelated')):
            self.assertEqual(deployment_status(expected, accepted, other), 'unknown')

    def test_audit_lag_and_backfill(self):
        event = dict(event_id='e7', deployment_id='new', action='activate', sequence=7)
        other = dict(event_id='e8', deployment_id='other', action='activate', sequence=8)
        self.assertEqual(audit_status([], 'new', 6), ('gap', 6))
        self.assertEqual(audit_status([other], 'new', 6), ('gap', 6))
        self.assertEqual(audit_status([other, event, event], 'new', 6), ('observed', 7))
        self.assertEqual(audit_status([event], 'new', 8), ('observed', 8))
        self.assertEqual(audit_status([event, event | dict(action='delete')], 'new', 6),
                         ('conflict', 6))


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
