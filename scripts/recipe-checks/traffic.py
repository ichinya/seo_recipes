"""Synthetic log, durable deduplication, Parquet and public report."""
from pathlib import Path
from hashlib import sha256
import json
import tempfile
from time import perf_counter_ns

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
    if not isinstance(r.get('event_id'), str) or not r['event_id'].isdigit():
        raise ValueError('missing synthetic event id')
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


def snapshot_benchmark(con, directory):
    """Local reference for three immutable snapshots. Keep the original table intact."""
    con.execute('set threads = 1')
    con.execute('create temp table sample as select * from events')
    sql = """select p.route, count(s.id), count(s.latency_ms), sum(s.response_bytes)
             from (values ('blog'), ('product'), ('empty')) as p(route)
             left join exported_sample s on p.route=s.route group by p.route order by p.route"""
    results = []
    for name, changes, expected in [
        ('base', [], [('blog',2,2,600), ('empty',0,0,None), ('product',5,4,1200)]),
        ('append', ["insert into sample select * replace ('100' as id) from sample where id='0'"],
         [('blog',2,2,600), ('empty',0,0,None), ('product',6,5,1500)]),
        ('update-delete', ["update sample set response_bytes=250 where id='100'",
                           "delete from sample where id='3'"],
         [('blog',1,1,300), ('empty',0,0,None), ('product',6,5,1450)])]:
        for statement in changes:
            con.execute(statement)
        path = Path(directory) / (name + '.parquet')
        target = path.as_posix().replace("'", "''")
        con.execute(f"copy (select * from sample order by id) to '{target}' (format parquet)")
        if path.stat().st_size > 100_000_000:
            raise ValueError('snapshot too large')
        con.execute(f"create or replace temp view exported_sample as select * from read_parquet('{target}')")
        timings = []
        for _ in range(30):
            start = perf_counter_ns()
            observed = con.execute(sql).fetchall()
            timings.append((perf_counter_ns()-start)/1e6)
            if observed != expected:
                raise ValueError('snapshot mismatch')
        timings.sort()
        results.append(dict(snapshot=name, sha256=sha256(path.read_bytes()).hexdigest(),
                            rows=observed, p50_ms=round(timings[14],3),
                            p95_ms=round(timings[28],3), n=len(timings)))
    return dict(sql=sql, local=results, basin='NOTRUN')


def ingest(db, page_id, page):
    if len(page) > 1000:
        raise ValueError('page too large')
    with duckdb.connect(db) as con:
        con.execute('begin')
        try:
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
            con.execute("insert or replace into checkpoint values ('edge',?)", [page_id])
            con.execute('commit')
        except Exception:
            con.execute('rollback')
            raise


def process(directory):
    db = str(Path(directory) / 'events.duckdb')
    rows = list(fixture())
    with duckdb.connect(db) as con:
        con.execute("""create table events (
          site varchar, source varchar, id varchar, day date, route varchar, verb varchar,
          bot varchar, identity_state varchar, bot_role varchar, status int, requested varchar,
          sent varchar, response_bytes bigint, latency_ms int, cache_state varchar,
          lag_s int, stale boolean, primary key (site, source, id))""")
        con.execute("create table checkpoint(source varchar primary key, page_id varchar)")
    # Restart the reader between exports. A late event arrives after the first page.
    for page_id, page, count in [('first',rows[:5],5),('rotated',rows[4:],7),('replay',rows,7)]:
        ingest(db, page_id, page)
        if page_id == 'first':
            # A new row precedes a conflicting replay. Neither it nor the cursor may survive.
            try:
                ingest(db, 'broken', [rows[5], dict(rows[0], status=503)])
            except ValueError as exc:
                if str(exc) != 'conflicting event':
                    raise
            else:
                raise AssertionError('conflicting page accepted')
        with duckdb.connect(db) as con:
            assert con.execute("select page_id from checkpoint where source='edge'").fetchone() == (page_id,)
            assert con.execute('select count(*) from events').fetchone()[0] == count
    with duckdb.connect(db) as con:
        assert con.execute("select page_id from checkpoint where source='edge'").fetchone() == ('replay',)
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
        benchmark = snapshot_benchmark(con, directory)
    result = [dict(zip(names,row)) for row in rows]
    assert sum(r['requests'] for r in result) == 7
    assert {r['p95_ms'] for r in result} == {0, 12, None}
    assert not any(token in json.dumps(result) for token in ('192.0.2.', 'sentinel','private','admin','other'))
    return dict(duckdb=duckdb.__version__, sampling=1, source='edge', rows=result, benchmark=benchmark,
                conflicting_page='rolled back',
                unverified=sum(r['requests'] for r in result if r['identity_state']!='verified'))


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(process(tmp), indent=2))
