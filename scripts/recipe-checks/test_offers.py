"""Fail on ambiguous offers. Stale observations must remain explicitly archival."""
from datetime import date
import json
from pathlib import Path
import re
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
        self.assertGreaterEqual(len(rows),5)
        self.assertEqual(len(set(row['slug'] for row in rows)),len(rows))
        self.assertIn('архив наблюдений', (PROVIDERS/'compare.md').read_text(encoding='utf-8'))
        for row in rows:
            with self.subTest(slug=row['slug']):
                self.assertTrue(valid(row))
                self.assertLessEqual(date.fromisoformat(row['checked']),date(2026,12,29))
                source = (PROVIDERS/(row['slug']+'.md')).read_text(encoding='utf-8')
                if row['line']:
                    self.assertTrue(source.splitlines()[row['line']-1].strip())
        for delta in [dict(currency='EUR'),dict(period='year'),dict(promotional=True),
                      dict(price=None),dict(slug='../other'),dict(ram=None)]:
            self.assertFalse(valid(rows[0] | delta))
