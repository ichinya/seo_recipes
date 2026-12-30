"""Fail on ambiguous offers. Stale observations must remain explicitly archival."""
from datetime import date
import json
from pathlib import Path
import re
import subprocess
import unittest

PROVIDERS = Path(__file__).resolve().parents[2] / 'docs/hosting/providers'


def valid(row):
    return (re.fullmatch(r'[a-z0-9-]+', row['slug']) is not None
            and all(type(row[f]) in (int,float) and row[f] > 0 for f in ('cpu','ram','disk'))
            and (row['line'] is None or type(row['line']) is int and row['line'] > 0)
            and bool(row['name'] and row['note'])
            and row['kind'] in {'VPS','VDS'}
            and not row.get('promotional')
            and ((row['price'] is None and row['currency'] is row['period'] is None) or
                 (type(row['price']) in (int,float) and row['price'] > 0 and
                  row['currency']=='RUB' and row['period']=='month')))


class Offers(unittest.TestCase):
    def test_archive(self):
        rows = json.loads((PROVIDERS/'offers.json').read_text(encoding='utf-8'))
        # Source line numbers belong to the immutable links in the comparison table.
        component = (PROVIDERS/'ProviderComparison.vue').read_text(encoding='utf-8')
        source = re.search(
            r'https://github\.com/ichinya/seo_recipes/blob/([0-9a-f]{40})/docs/hosting/providers/',
            component,
        )
        self.assertIsNotNone(source, 'Expected a pinned GitHub source for the offers archive')
        revision = source.group(1)
        self.assertGreaterEqual(len(rows),5)
        self.assertEqual(len(set(row['slug'] for row in rows)),len(rows))
        self.assertIn('архив наблюдений', (PROVIDERS/'compare.md').read_text(encoding='utf-8'))
        for row in rows:
            with self.subTest(slug=row['slug']):
                self.assertTrue(valid(row))
                self.assertLessEqual(date.fromisoformat(row['checked']),date(2026,12,29))
                filename = row['slug'] + '.md'
                self.assertTrue((PROVIDERS/filename).is_file())
                snapshot = subprocess.check_output(
                    ['git', 'cat-file', 'blob', f'{revision}:docs/hosting/providers/{filename}'],
                    cwd=PROVIDERS, encoding='utf-8',
                ).splitlines()
                if row['line']:
                    self.assertLessEqual(row['line'], len(snapshot))
                    self.assertTrue(snapshot[row['line']-1].strip())
        for delta in [dict(currency='EUR'),dict(period='year'),dict(promotional=True),
                      dict(price=None),dict(slug='../other'),dict(ram=None)]:
            self.assertFalse(valid(rows[0] | delta))
