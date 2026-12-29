"""Synthetic log, durable deduplication, Parquet and public report."""
from pathlib import Path
import json
import tempfile

import duckdb


def fixture():
    base = dict(site='demo', source='edge', route='product', method='GET', status=200,
                bot='FixtureBot', proof='fresh', requested='html', sent='html',
                bytes=300, latency=12, cache='hit', role='crawler', lag=3,
                day='2026-12-28', ip='192.0.2.1', uri='/private?token=sentinel')
    for i, patch in enumerate([
        {}, {}, dict(proof='failed', status=404, cache='miss'),
        dict(proof='stale', requested='markdown', route='blog'),
        dict(bot=None, proof=None, status=503, latency=None, bytes=None),
        dict(role='assistant', requested='markdown', sent='markdown', lag=240,
             day='2026-12-27', route='blog', latency=0),
        dict(proof='absent', status=429), dict(site='other'), dict(route='admin')
    ]):
        yield base | patch | {'event_id': str(i)}


def normalize(r):
    if (r['site'], r['source']) != ('demo', 'edge') or r['route'] not in ('blog', 'product'):
        return
    if r['bot'] != 'FixtureBot':
        identity = 'unknown'
    else:
        identity = {'fresh':'verified', 'failed':'verification_failed'}.get(r['proof'], 'self_declared')

    def enum(field, allowed):
        return r[field] if r[field] in allowed else 'unknown'

    role = enum('role', ('crawler', 'assistant')) if identity == 'verified' else 'unknown'
    return ('demo','edge',r['event_id'],r['day'],r['route'],enum('method',('GET','HEAD')),
            'FixtureBot' if r['bot']=='FixtureBot' else 'unknown',identity,role,
            int(r['status']),enum('requested', ('markdown','html')),enum('sent', ('markdown','html')),
            r['bytes'],r['latency'],enum('cache', ('hit','miss')),int(r['lag']),r['proof']=='stale')


def process(directory):
    db = str(Path(directory) / 'events.duckdb')
    rows = list(fixture())
    with duckdb.connect(db) as con:
        con.execute("""create table events (
          site varchar, source varchar, id varchar, day date, route varchar, verb varchar,
          bot varchar, identity_state varchar, bot_role varchar, status int, requested varchar,
          sent varchar, response_bytes bigint, latency_ms int, cache_state varchar,
          lag_s int, stale boolean, primary key (site, source, id))""")
    # Restart the reader between exports. A late event arrives after the first page.
    for page, count in [(rows[:5],5),(rows[4:],7),(rows,7)]:
        with duckdb.connect(db) as con:
            con.execute('begin')
            for item in page:
                row = normalize(item)
                if row:
                    old = con.execute('select * from events where site=? and source=? and id=?',
                                      row[:3]).fetchone()
                    if old:
                        if (*old[:3],str(old[3]),*old[4:]) != row:
                            raise ValueError('conflicting event')
                    else:
                        con.execute('insert into events values (' + ','.join('?'*len(row)) + ')', row)
            con.execute('commit')
            assert con.execute('select count(*) from events').fetchone()[0] == count
    with duckdb.connect(db) as con:
        parquet = (Path(directory) / 'demo.parquet').as_posix().replace("'", "''")
        con.execute(f"copy events to '{parquet}' (format parquet)")
        con.execute(f"create view exported as select * from read_parquet('{parquet}')")
        query = """select day::varchar as utc_day,route,verb,bot,identity_state,bot_role,status,
                   requested,sent,cache_state,stale,count(*) as requests,sum(response_bytes) as total_bytes,
                   count(latency_ms) as timed,quantile_disc(latency_ms,0.95) as p95_ms,max(lag_s) as lag_s
                   from {} group by all order by all"""
        rows = con.execute(query.format('exported')).fetchall()
        names = [c[0] for c in con.description]
        assert rows == con.execute(query.format('events')).fetchall()
    result = [dict(zip(names,row)) for row in rows]
    assert sum(r['requests'] for r in result) == 7
    assert {r['p95_ms'] for r in result} == {0, 12, None}
    assert not any(token in json.dumps(result) for token in ('192.0.2.', 'sentinel','private','admin','other'))
    return dict(duckdb=duckdb.__version__, sampling=1, source='edge', rows=result,
                unverified=sum(r['requests'] for r in result if r['identity_state']!='verified'))


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(process(tmp), indent=2))
