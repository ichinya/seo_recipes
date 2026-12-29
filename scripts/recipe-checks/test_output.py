from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import json
from output_manifest import manifest


def deployment_status(expected, receipt, active):
    """Reconcile a synthetic upload with independently read active deployment data."""
    if not receipt or not active:
        return 'unknown'
    for field in ('operation_id', 'environment'):
        value = expected.get(field)
        if not isinstance(value, str) or not value.strip() or receipt.get(field) != value:
            return 'unknown'
    deployment_id = active.get('deployment_id')
    if active.get('environment') != expected['environment']:
        return 'unknown'
    if not isinstance(deployment_id, str) or not deployment_id.strip():
        return 'unknown'

    # A rejected redeploy can leave the same approved bytes serving under the old ID.
    before = expected.get('before')
    if receipt.get('status') == 'failed':
        return 'failed' if active == before else 'unknown'
    if receipt.get('status') != 'accepted' or receipt.get('deployment_id') != deployment_id:
        return 'unknown'
    if before and deployment_id == before.get('deployment_id'):
        return 'unknown'

    digest = expected.get('sha256')
    if not isinstance(digest, str) or not digest.strip():
        return 'unknown'
    if active.get('sha256') != digest or receipt.get('sha256', digest) != digest:
        return 'unknown'
    return 'verified'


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
    def setUp(self):
        self.before = dict(environment='staging', deployment_id='old', sha256='previous')
        self.expected = dict(operation_id='upload-2', environment='staging',
                             sha256='approved', before=self.before)
        self.active = dict(environment='staging', deployment_id='new', sha256='approved')
        self.accepted = dict(operation_id='upload-2', environment='staging',
                             status='accepted', deployment_id='new')
        self.failed = dict(operation_id='upload-2', environment='staging', status='failed')

    def test_upload_and_readback(self):
        # A timeout may happen after a successful upload. Re-read the receipt, never retry here.
        self.assertEqual(deployment_status(self.expected, None, self.active), 'unknown')
        self.assertEqual(deployment_status(self.expected, self.accepted, self.active), 'verified')
        self.assertEqual(deployment_status(self.expected, self.failed, self.before), 'failed')
        self.assertEqual(deployment_status(self.expected, self.failed, self.active), 'unknown')
        for other in (None, self.before, self.active | dict(environment='default'),
                      self.active | dict(sha256='other'), self.active | dict(deployment_id='unrelated')):
            self.assertEqual(deployment_status(self.expected, self.accepted, other), 'unknown')

    def test_receipt_must_belong_to_this_operation_and_environment(self):
        for receipt, state in [(self.accepted, self.active), (self.failed, self.before)]:
            for field, invalid in [('operation_id', 'upload-1'), ('environment', 'default')]:
                with self.subTest(status=receipt['status'], field=field):
                    self.assertEqual(deployment_status(self.expected, receipt | {field: invalid}, state),
                                     'unknown')
                    incomplete = {key: value for key, value in receipt.items() if key != field}
                    self.assertEqual(deployment_status(self.expected, incomplete, state), 'unknown')
                    self.assertEqual(deployment_status(self.expected | {field: ' '},
                                                       receipt | {field: ' '}, state), 'unknown')

    def test_redeploy_identical_artifact(self):
        before = self.before | dict(sha256='approved')
        expected = self.expected | dict(before=before)
        previous = self.accepted | dict(operation_id='upload-1', deployment_id='old')
        self.assertEqual(deployment_status(expected, previous, before), 'unknown')
        self.assertEqual(deployment_status(expected, self.accepted | dict(deployment_id='old'), before),
                         'unknown')
        self.assertEqual(deployment_status(expected, self.failed, before), 'failed')
        self.assertEqual(deployment_status(expected, self.accepted, self.active), 'verified')

    def test_incomplete_or_conflicting_readback(self):
        incomplete = dict(environment='staging')
        self.assertEqual(deployment_status(self.expected | dict(before=incomplete),
                                           self.failed, incomplete), 'unknown')
        self.assertEqual(deployment_status(self.expected, self.accepted | dict(sha256='other'),
                                           self.active), 'unknown')
        self.assertEqual(deployment_status(self.expected | dict(sha256=None), self.accepted,
                                           self.active | dict(sha256=None)), 'unknown')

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
