from datetime import timedelta
import json
from pathlib import Path
import unittest

import journal


HERE = Path(__file__).parent
GEO = 'geocables'
CF = 'cloudflare'
PHX = CF, '0cff0oosv7m5'
CABLE = GEO, '2026122801'
MAINTENANCE = [
    ('utd2gzmst078', 'YUL', '30T02:27', '06:00', '07:20'),
    ('irzwz0qki7bt', 'MIA', '29T18:15', '07:30', '10:00'),
    ('d0lxav9ybk6f', 'DFW', '29T18:22', '10:00', '13:00'),
]
WINDOWS = [
    ('saint-petersburg', '08:13', '10:13'),
    ('saint-petersburg', '11:13', '12:26'),
    ('moscow', '12:55', '14:13'),
]


def read(day):
    return json.loads((HERE / f'fixtures/2026-12-{day}.json').read_text(encoding='utf8'))


def daily(day):
    return GEO, f'local:ru:2026-12-{day}:city-measurements'


def counts(row):
    fields = ('latency_city_count', 'traceroute_city_count', 'unresponsive_city_count')
    return ' / '.join(json.dumps(row['metrics'][field]) for field in fields)


class December31(unittest.TestCase):
    def setUp(self):
        self.previous = read(30)
        self.current = read(31)
        self.before = {journal.key(row): row for row in journal.validate(self.previous)}
        self.rows = {journal.key(row): row for row in journal.validate(self.current)}
        self.doc = (HERE.parents[1] / self.rows[PHX]['document']).read_text(encoding='utf8')

    def test_identity_across_snapshots(self):
        delta = journal.compare_snapshots(self.previous, self.current)
        fresh = [PHX, ('selectel', '419174'), ('contabo', 'local:2026-12-29:vps-vds-security:18:00')]
        fresh.extend((CF, card) for card, *_ in MAINTENANCE)
        fresh.extend((GEO, f'local:ru:2026-12-30:{city}:{start}') for city, start, _ in WINDOWS)
        self.assertEqual(delta['new'], sorted(fresh))
        self.assertEqual(delta['updated'], [daily(d) for d in range(17, 31) if d != 29])
        self.assertEqual(delta['unchanged'], [CABLE, daily(29)])
        self.assertEqual(delta['not_reobserved'], sorted(k for k in self.before if k[0] != GEO))
        for path in (HERE / 'fixtures').glob('2026-12-*.json'):
            if path.stem < '2026-12-31':
                history = json.loads(path.read_text(encoding='utf8'))
                self.assertFalse(set(fresh).intersection(map(journal.key, history['records'])))

    def test_phoenix_reports_do_not_bound_customer_impact(self):
        row = self.rows[PHX]
        self.assertEqual((row['kind'], row['status']), ('incident', 'RESOLVED'))
        self.assertIn('PHX', row['scope'])
        self.assertIn('CNI', row['scope'])
        self.assertEqual(journal.confirmed_impact_records(self.current), [row])
        times = row['times']
        self.assertEqual(times['published_at'], '2026-12-30T08:49Z')
        self.assertEqual(times['closed_at'], '2026-12-30T14:07Z')
        elapsed = journal.moment(times['closed_at']) - journal.moment(times['published_at'])
        self.assertEqual(elapsed, timedelta(hours=5, minutes=18))
        self.assertFalse({'impact_started_at', 'impact_ended_at'} & times.keys())
        # Synthetic prior state of the same official card, not a saved capture.
        started = times['published_at']
        initial = dict(row, provider_status='Investigating', status='INVESTIGATING',
                       times={'published_at': started}, source_updated_at=started, checked_at=started)
        prior = dict(self.previous, records=[initial])
        self.assertEqual(journal.compare_snapshots(prior, self.current)['updated'], [PHX])

    def test_maintenance_closure_requires_a_provider_update(self):
        for card, airport, posted, start, end in MAINTENANCE:
            row = self.rows[CF, card]
            self.assertIn(airport, row['scope'])
            self.assertEqual((row['kind'], row['status'], row['impact']),
                             ('maintenance', 'COMPLETED', 'possible'))
            times = row['times']
            self.assertEqual(times['published_at'], f'2026-12-{posted}Z')
            self.assertEqual(times['scheduled_start'], f'2026-12-30T{start}Z')
            self.assertEqual(times['scheduled_end'], f'2026-12-30T{end}Z')
            self.assertEqual(times['closed_at'], times['scheduled_end'])
            self.assertEqual(row['provider_status'], 'Completed')
            no_closure = dict(times)
            del no_closure['closed_at']
            with self.assertRaisesRegex(ValueError, 'closure requires'):
                journal.validate_record(dict(row, times=no_closure))

    def test_separate_city_windows_and_duplicate_corrections(self):
        for city, start, end in WINDOWS:
            row = self.rows[GEO, f'local:ru:2026-12-30:{city}:{start}']
            self.assertIn(f'2026-12-30 {start}–{end} UTC', row['scope'])
            self.assertIn(f'| {start}–{end} |', self.doc)
            self.assertNotIn('metrics', row)
            with self.assertRaisesRegex(ValueError, 'duplicate event'):
                journal.validate(dict(self.current, records=[row, dict(row, scope='corrected end')]))

    def test_city_revisions_preserve_keys_and_nulls(self):
        self.assertEqual(counts(self.before[daily(30)]), '2 / null / null')
        self.assertEqual(counts(self.rows[daily(30)]), '6 / 3 / 1')
        self.assertEqual(counts(self.rows[daily(24)]), '12 / 6 / null')
        self.assertNotIn(daily(31), self.rows)
        for day in range(17, 31):
            current, prior = self.rows[daily(day)], self.before[daily(day)]
            self.assertEqual(current, dict(prior, checked_at=current['checked_at'], metrics=current['metrics']))
            self.assertIn(f'| {day}.12 | {counts(prior)} | {counts(current)} |', self.doc)

    def test_measurements_are_separate_from_confirmed_impact(self):
        self.assertEqual(self.rows[CABLE]['provider_status'], 'Monitoring')
        for (provider, _), row in self.rows.items():
            if provider == GEO:
                self.assertEqual((row['status'], row['impact'], row['evidence']),
                                 ('OBSERVED', 'unknown', 'measurement'))
                self.assertFalse(row['times'])
                self.assertIsNone(row['source_updated_at'])
                with self.assertRaisesRegex(ValueError, 'observations'):
                    journal.validate_record(dict(row, impact='confirmed'))

    def test_retrieval_and_official_sources(self):
        self.assertEqual(self.current['checked_on'], '2026-12-31')
        for (provider, card), row in self.rows.items():
            self.assertEqual(journal.moment(row['checked_at']).date().isoformat(),
                             self.current['checked_on'])
            if provider == CF:
                self.assertEqual(row['source_urls'], ['https://www.cloudflarestatus.com/incidents/' + card])
                self.assertEqual(row['source_updated_at'], row['times']['last_update_at'])
                self.assertEqual(row['source_updated_at'], row['times']['closed_at'])
            doc = (HERE.parents[1] / row['document']).read_text(encoding='utf8')
            for source in row['source_urls']:
                self.assertIn(source, doc)
