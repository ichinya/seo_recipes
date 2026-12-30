import copy
from datetime import timedelta
from decimal import Decimal
import json
from pathlib import Path
import unittest

import journal


HERE = Path(__file__).parent
GEO = 'geocables'
SPB = 'local:ru:2026-12-27:saint-petersburg:13:14'
CITIES = [('chelyabinsk', '20:40', '21:40'), ('ryazan', '22:03', '23:03')]


def snapshot(day):
    return json.loads((HERE / f'fixtures/2026-12-{day}.json').read_text(encoding='utf8'))


def daily(day):
    return GEO, f'local:ru:2026-12-{day}:city-measurements'


def index(bundle):
    return {journal.key(record): record for record in journal.validate(bundle)}


def interval(row, start, end):
    return journal.moment(row['times'][end]) - journal.moment(row['times'][start])


class December30(unittest.TestCase):
    def setUp(self):
        self.archive = snapshot(29)
        self.current = snapshot(30)
        self.before = index(self.archive)
        self.rows = index(self.current)

    def test_selectel_same_id_on_resolution(self):
        key = ('selectel', '419027')
        row = self.rows[key]
        self.assertEqual(row['status'], 'RESOLVED')
        self.assertEqual(interval(row, 'published_at', 'closed_at'), timedelta(hours=13, minutes=45))
        self.assertNotIn('impact_started_at', row['times'])
        # Simulate the opening notice without claiming a historical capture.
        opening = copy.deepcopy(row)
        start = opening['times']['published_at']
        opening.update(provider_status='Issue', status='UNRESOLVED', source_updated_at=start,
                       times={'published_at': start, 'last_update_at': start})
        old = dict(self.archive, records=[opening])
        delta = journal.compare_snapshots(old, self.current)
        self.assertEqual(delta['updated'], [key])
        self.assertNotIn(key, delta['new'])

    def test_firstvds_literal_clocks_and_separate_window(self):
        rows = [r for (provider, _), r in self.rows.items() if provider == 'firstvds']
        incidents = [r for r in rows if r['kind'] == 'incident']
        self.assertEqual(len(incidents), 4)
        for row in incidents:
            self.assertIsNone(row['source_timezone'])
            self.assertEqual(row['status'], 'RESOLVED')
            self.assertFalse(row['times'])
            self.assertNotIn(journal.key(row), index(snapshot(23)))
        site = self.rows['firstvds', 'local:2026-12-28:site-monitoring:13:02']
        self.assertEqual(site['source_clock'], {'opened': '2026-12-28T13:02', 'closed': '2026-12-28T13:11'})
        with self.assertRaises(ValueError):
            journal.validate_record(dict(site, source_timezone='MSK'))
        backup = self.rows['firstvds', 'local:2027-01-12:cyber-backup:10:00']
        self.assertEqual(backup['status'], 'SCHEDULED')
        self.assertEqual(backup['times']['scheduled_start'], '2027-01-12T10:00+03:00')
        self.assertEqual(interval(backup, 'scheduled_start', 'scheduled_end'), timedelta(hours=1))
        self.assertIn('15 minutes', backup['scope'])
        self.assertNotIn(backup, journal.confirmed_impact_records(self.current))

    def test_changes_are_not_incidents(self):
        hours = self.rows['firstvds', 'local:holiday-hours:2026-12-31']
        prices = self.rows['cloudru', 'local:7.EVO.11.2:261229']
        self.assertEqual(hours['effective_on'], '2026-12-31')
        self.assertEqual(prices['effective_on'], '2026-12-29')
        self.assertIn('261127', prices['scope'])
        for row in (hours, prices):
            self.assertEqual(row['kind'], 'change')
            self.assertEqual(row['impact'], 'unknown')
        doc = (HERE.parents[1] / prices['document']).read_text(encoding='utf8')
        for label, amount in [('Haiku 4.5', '196.42/982.10'), ('Sonnet 4.6', '589.26/2946.30'),
                              ('Opus 4.6', '982.10/4910.50')]:
            self.assertIn(f'{label} {amount}', prices['scope'])
            price_in, price_out = amount.split('/')
            formatted = [f'{Decimal(value):,.2f}'.replace(',', ' ').replace('.', ',')
                         for value in (price_in, price_out)]
            self.assertIn(f'| Claude {label} | {formatted[0]} | {formatted[1]} |', doc)
            if label == 'Sonnet 4.6':
                self.assertEqual(Decimal(price_in) + Decimal(price_out) / 10, Decimal('883.89'))

    def test_three_cloudflare_ids_do_not_share_impact(self):
        billing, leak, custom = (self.rows['cloudflare', key] for key in
                                 ('4m4ump8uy66q', 'kxgowb1vekx6', '0f4y1p51axmn'))
        self.assertEqual(billing['impact'], 'possible')
        self.assertNotIn(billing, journal.confirmed_impact_records(self.current))
        self.assertIn('South America', leak['scope'])
        self.assertEqual(leak['source_updated_at'], '2026-12-28T18:26Z')
        self.assertEqual(leak['times']['closed_at'], '2026-12-28T18:10Z')
        for row in (leak, billing):
            self.assertNotIn('impact_started_at', row['times'])
        self.assertIn('paused zones only', custom['scope'])
        self.assertEqual(custom['impact_start_precision'], 'exact')
        self.assertEqual(interval(custom, 'impact_started_at', 'impact_ended_at'), timedelta(minutes=835))
        self.assertEqual(interval(custom, 'published_at', 'closed_at'), timedelta(minutes=81))
        self.assertEqual(interval(custom, 'impact_ended_at', 'closed_at'), timedelta(minutes=59))
        for row in (billing, leak, custom):
            self.assertEqual(row['status'], 'RESOLVED')
            self.assertEqual(row['source_urls'], ['https://www.cloudflarestatus.com/incidents/' + row['id']])

    def test_geocables_archive_and_current_revisions(self):
        first = journal.compare_snapshots(snapshot(28), self.archive)
        self.assertEqual(first['updated'], [daily(d) for d in (24, 25, 26)])
        self.assertIn((GEO, SPB), first['not_reobserved'])
        # December 17–22 were omitted on December 28 but have earlier identities.
        self.assertEqual(journal.compare_snapshots(snapshot(23), self.archive)['updated'],
                         [daily(d) for d in range(17, 23)])
        delta = journal.compare_snapshots(self.archive, self.current)
        self.assertEqual(delta['unchanged'], [daily(27), daily(28)])
        self.assertEqual(delta['updated'], [daily(d) for d in range(17, 27)] + [daily(29)])
        self.assertIn(daily(30), delta['new'])
        self.assertEqual(len(delta['new']), 13)
        self.assertEqual(len(delta['not_reobserved']), 2)

    def test_city_aggregates_match_published_history(self):
        doc = (HERE.parents[1] / self.rows[daily(30)]['document']).read_text(encoding='utf8')
        def render(row):
            fields = ('latency_city_count', 'traceroute_city_count', 'unresponsive_city_count')
            return ' / '.join(json.dumps(row['metrics'][k]) for k in fields)

        prior = {**index(snapshot(23)), **index(snapshot(28))}
        for d in range(17, 31):
            key = daily(d)
            values = [render(rows[key]) if key in rows else '—' for rows in (prior, self.before, self.rows)]
            self.assertIn(f'| {d}.12 | ' + ' | '.join(values) + ' |', doc)
        self.assertEqual(render(self.before[daily(29)]), '7 / 4 / null')
        self.assertEqual(render(self.rows[daily(29)]), '8 / 4 / 1')
        self.assertEqual(render(self.rows[daily(30)]), '2 / null / null')

    def test_geocables_observations_are_not_outages(self):
        for name, start, end in CITIES:
            row = self.before[GEO, f'local:ru:2026-12-28:{name}:{start}']
            self.assertIn(f'{start}–{end} UTC', row['scope'])
            self.assertNotIn('metrics', row)
        cable = self.rows[GEO, '2026122801']
        self.assertEqual(cable['identity_kind'], 'upstream')
        self.assertIn('15:31 UTC', cable['note'])
        self.assertIn('17:31 UTC', cable['note'])
        self.assertEqual(cable['provider_status'], 'Monitoring')
        for row in [*self.archive['records'], *self.current['records']]:
            if row['provider'] == GEO:
                self.assertEqual((row['status'], row['impact']), ('OBSERVED', 'unknown'))
                self.assertFalse(row['times'])
        with self.assertRaisesRegex(ValueError, 'duplicate event'):
            journal.validate(dict(self.current, records=[cable, dict(cable, scope='revised RTT')]))

    def test_sources_and_provenance(self):
        for row in [*self.archive['records'], *self.current['records']]:
            doc = (HERE.parents[1] / row['document']).read_text(encoding='utf8')
            for source in row['source_urls']:
                self.assertIn(source, doc)
            self.assertEqual(journal.moment(row['checked_at']).date().isoformat(), '2026-12-30')
