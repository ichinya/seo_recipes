"""Exercise Radar's HTTP envelopes without tokens or network access."""
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.error import HTTPError


spec = spec_from_file_location('radar', Path(__file__).parents[1] / 'cloudflare-radar-cve-monitoring.py')
radar = module_from_spec(spec)
spec.loader.exec_module(radar)
KEY = 'CVE-2099-0001'
NOW = '2026-12-29T12:00:00Z'
PRIOR = {'id': KEY, 'state': 'PUBLISHED', 'updated': '2026-12-28T01:00:00Z', 'score': 7}


def reply(**result):
    return BytesIO(json.dumps({'success': True, 'result': result}).encode())


def missing(state=None, *, status=404, raw=None):
    error = {'code': 7003, 'message': 'Not found'}
    if state is not None:
        error['state'] = state
    body = raw if raw is not None else json.dumps({'success': False, 'errors': [error]}).encode()
    return HTTPError(radar.API + '/' + KEY, status, 'not found', {}, BytesIO(body))


class RadarWatch(unittest.TestCase):
    def run_watch(self, detail, rows=()):
        page = reply(cves=rows, totalCount=len(rows))
        with patch.dict(os.environ, {'CLOUDFLARE_API_TOKEN': 'fake'}), patch.object(radar, 'build_opener') as opener:
            opener.return_value.open.side_effect = [page, detail]
            report = radar.collect(radar.get, '2026-12-29T00:00:00Z', NOW, [KEY, KEY])
            self.assertEqual(opener.return_value.open.call_count, 2)
        return radar.triage(report, {}, NOW)

    def test_withdrawal_outside_publication_window(self):
        report = self.run_watch(missing('REJECTED'))
        self.assertEqual(report['status'], 'complete')
        row = report['rows'][KEY]
        self.assertEqual(row['state'], 'REJECTED')
        self.assertEqual(row['decision'], 'review-withdrawal')
        self.assertEqual(row['observed_at'], NOW)
        self.assertIsNone(row['updated'])

    def test_withdrawal_supersedes_dated_list_entry(self):
        report = self.run_watch(missing('REJECTED'), [PRIOR])
        self.assertEqual(report['status'], 'complete')
        self.assertEqual(report['rows'][KEY]['decision'], 'review-withdrawal')
        self.assertIsNone(report['rows'][KEY]['updated'])
        self.assertIsNone(report['rows'][KEY]['score'])
        self.assertEqual([row['updated'] for row in report['history']], [PRIOR['updated']])

        old = report['history'][0]
        self.assertEqual((old['observed_at'], old['score_source']), (NOW, radar.API))
        self.assertIsNone(report['rows'][KEY]['score_source'])

    def test_revision_retains_score_provenance(self):
        changed = dict(PRIOR, updated=NOW, score=0, cvssVersion='3.1')
        report = self.run_watch(reply(cve=changed), [PRIOR])
        old, = report['history']
        self.assertEqual((old['score'], old['source']), (7, radar.API + '/' + KEY))
        current = report['rows'][KEY]
        self.assertEqual((current['score'], current['cvssVersion']), (0, '3.1'))
        self.assertEqual(current['score_source'], radar.API + '/' + KEY)
        self.assertEqual(current['observed_at'], old['observed_at'])

    def test_duplicate_detail_is_not_a_revision(self):
        self.assertEqual(self.run_watch(reply(cve=PRIOR), [PRIOR])['history'], [])

    def test_list_failure_is_not_a_detail_withdrawal(self):
        with patch.dict(os.environ, {'CLOUDFLARE_API_TOKEN': 'fake'}), patch.object(radar, 'build_opener') as opener:
            opener.return_value.open.side_effect = missing('REJECTED')
            report = radar.collect(radar.get, '2026-12-29T00:00:00Z', NOW)
        self.assertEqual(report['status'], 'error')
        self.assertEqual(report['rows'], {})

    def test_detail_for_another_id_is_ignored(self):
        report = self.run_watch(reply(cve={'id': 'CVE-2099-0002', 'state': 'REJECTED'}))
        self.assertEqual(report['status'], 'partial')
        self.assertEqual(report['rows'], {})

    def test_other_errors_never_imply_withdrawal(self):
        cases = {
            'no state': missing(),
            'reserved': missing('RESERVED'),
            'published': missing('PUBLISHED'),
            'wrong status': missing('REJECTED', status=403),
            'invalid JSON': missing(raw=b'not JSON'),
            'empty errors': missing(raw=b'{"errors":[]}'),
            'invalid error': missing(raw=b'{"errors":[null]}'),
            'wrong index': missing(raw=b'{"errors":[{},{"state":"REJECTED"}]}'),
            'oversized': missing(raw=b'{"errors":[{"state":"REJECTED"}]}' + b' ' * radar.MAX_ERROR_BYTES),
        }
        for case, error in cases.items():
            with self.subTest(case=case):
                report = self.run_watch(error)
                self.assertEqual(report['status'], 'partial')
                self.assertEqual(report['rows'], {})

    def test_failed_watch_keeps_list_entry(self):
        report = self.run_watch(missing(), [PRIOR])
        self.assertEqual(report['status'], 'partial')
        self.assertEqual(report['rows'][KEY]['state'], 'PUBLISHED')
        self.assertEqual(report['history'], [])

    def test_older_detail_does_not_replace_newer_list_entry(self):
        older = dict(PRIOR, updated='2026-12-27T01:00:00Z', score=4)
        report = self.run_watch(reply(cve=older), [PRIOR])
        self.assertEqual(report['rows'][KEY]['score'], 7)
        self.assertEqual(report['history'], [])
