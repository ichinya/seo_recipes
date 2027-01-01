"""Offline IP fixture and optional DuckDB check; never calls Cloudflare.

This is a deliberately bounded local profile, not an implementation of Basin.
Expected values live in a separate, hand-labelled fixture. In particular,
ipaddress.is_private is NOT the definition used by Basin ip_is_private.
"""
import argparse
import ipaddress
import json
from pathlib import Path
import platform

HERE = Path(__file__).resolve().parent
PRIVATE = tuple(ipaddress.ip_network(cidr) for cidr in
                ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', 'fc00::/7'))
FIELDS = ('ip_version', 'is_ipv4', 'is_ipv6', 'ip_is_private', 'in_v4', 'in_v6')


def address(value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError('IP must be a string or null')
    if len(value) > 128 or '%' in value:
        raise ValueError('IP outside the local unscoped-input profile')
    try:
        return ipaddress.ip_address(value)
    except ValueError:
        return None


def in_cidr(value, literal):
    """Local parameter validation; does not emulate Basin's SQL planner."""
    if not isinstance(literal, str) or len(literal) > 128 or literal.count('/') != 1:
        raise ValueError('CIDR requires an explicit prefix length')
    prefix = literal.rsplit('/', 1)[1]
    if not prefix or any(c not in '0123456789' for c in prefix) or '%' in literal:
        raise ValueError('CIDR requires an unscoped numeric prefix')
    network = ipaddress.ip_network(literal, strict=False)
    ip = address(value)
    return None if ip is None else ip.version == network.version and ip in network


def local_values(value):
    ip = address(value)
    return dict(
        ip_version=None if ip is None else ip.version,
        is_ipv4=None if value is None else ip is not None and ip.version == 4,
        is_ipv6=None if value is None else ip is not None and ip.version == 6,
        ip_is_private=None if ip is None else any(
            ip.version == network.version and ip in network for network in PRIVATE),
        ip_normalize=None if ip is None else str(ip),
        in_v4=in_cidr(value, '10.1.2.3/8'),
        in_v6=in_cidr(value, '2001:db8::/32'))


def corpus():
    rows = json.loads((HERE / 'fixtures.json').read_text(encoding='utf8'))
    if not isinstance(rows, list) or not 1 <= len(rows) <= 1000:
        raise ValueError('fixture must contain 1..1000 rows')
    if len({row['event_id'] for row in rows}) != len(rows):
        raise ValueError('duplicate fixture event ID')
    return rows


def compare_values(observed, expected):
    if not isinstance(observed, dict) or not set(FIELDS + ('ip_normalize',)) <= observed.keys():
        raise ValueError('missing result field')
    for name in FIELDS:
        if type(observed.get(name)) is not type(expected[name]) or observed[name] != expected[name]:
            raise ValueError(f'{name} mismatch')
    normalized = observed.get('ip_normalize')
    if expected['ip_normalize'] is None:
        if normalized is not None:
            raise ValueError('invalid IP must retain null normalization')
    else:
        ip = address(expected['ip_normalize'])
        if not isinstance(normalized, str) or address(normalized) != ip:
            raise ValueError('normalized address mismatch')
        canonical = {str(ip)}
        if ip.version == 6 and ip.ipv4_mapped is not None:
            # Explicit local compatibility profile: compressed lowercase hex
            # or compressed lowercase prefix plus canonical dotted IPv4.
            # No expanded or uppercase spelling is a normalized result.
            canonical.add('::ffff:' + str(ip.ipv4_mapped))
            mapped = int(ip.ipv4_mapped)
            canonical.add(f'::ffff:{mapped >> 16:x}:{mapped & 0xffff:x}')
        if normalized not in canonical:
            raise ValueError('noncanonical normalized address')


def check_local(rows):
    for row in rows:
        try:
            compare_values(local_values(row['client_ip']), row['expected'])
        except ValueError as exc:
            raise ValueError(f"{row['event_id']}: {exc}") from exc


def check_basin_export(rows, exported):
    """Compare a caller-supplied export without sending requests or inferring provenance."""
    if not isinstance(exported, list) or len(exported) != len(rows):
        raise ValueError('Basin export must preserve every fixture row')
    expected = {row['event_id']: row for row in rows}
    seen = set()
    for actual in exported:
        if not isinstance(actual, dict) or not isinstance(actual.get('event_id'), str) or 'ip_hash_hint' not in actual:
            raise ValueError('export requires event ID and hash field')
        event_id = actual.get('event_id')
        if event_id not in expected or event_id in seen:
            raise ValueError('unknown or duplicate event ID in export')
        seen.add(event_id)
        compare_values(actual, expected[event_id]['expected'])
        hint = actual.get('ip_hash_hint')
        if expected[event_id]['expected']['ip_normalize'] is None:
            if hint is not None:
                raise ValueError('null IP hash expected')
        elif not isinstance(hint, str) or not hint.isascii() or not hint.isdigit() or not 0 <= int(hint) < 2**64:
            raise ValueError('hash hint must preserve an unsigned 64-bit decimal string')


def duckdb_check(rows):
    import duckdb
    with duckdb.connect(':memory:') as con:
        con.execute('''create table events (
            site varchar, source varchar, event_id varchar, payload varchar,
            ip_normalize varchar, ip_version integer, ip_is_private boolean,
            hash_hint varchar, primary key (site, source, event_id))''')

        def ingest(page):
            if len(page) > 1000:
                raise ValueError('page exceeds fixture limit')
            con.execute('begin')
            try:
                for event in page:
                    key = tuple(event.get(k) for k in ('site', 'source', 'event_id'))
                    if not all(isinstance(k, str) and k.strip() for k in key):
                        raise ValueError('stable site/source/event ID required')
                    payload = json.dumps(event, sort_keys=True)
                    old = con.execute('select payload from events where site=? and source=? and event_id=?', key).fetchone()
                    if old is not None:
                        if old[0] != payload:
                            raise ValueError('conflicting event')
                        continue
                    values = local_values(event['client_ip'])
                    # Constant hints deliberately simulate a collision, not actual XXH3 output.
                    con.execute('insert into events values (?,?,?,?,?,?,?,?)',
                                (*key, payload, values['ip_normalize'], values['ip_version'],
                                 values['ip_is_private'], '0'))
                con.execute('commit')
            except Exception:
                con.execute('rollback')
                raise

        events = [dict(site='fixture', source='edge', event_id=r['event_id'], client_ip=r['client_ip']) for r in rows]
        ingest(events)
        ingest(events)
        total, hints = con.execute('select count(*), count(distinct hash_hint) from events').fetchone()
        if total != len(rows) or hints != 1:
            raise ValueError('replay or collision changed event counts')
        if con.execute("select count(*) from events where ip_normalize='2001:db8::1'").fetchone()[0] != 2:
            raise ValueError('separate requests were lost after normalization')
        groups = con.execute('''select ip_version, ip_is_private, count(*) from events
                                group by ip_version, ip_is_private
                                order by ip_version nulls last, ip_is_private nulls last''').fetchall()
        expected_groups = [(4, False, 8), (4, True, 4), (6, False, 5), (6, True, 2), (None, None, 4)]
        if groups != expected_groups:
            raise ValueError(f'aggregation mismatch: {groups}')
        try:
            ingest([events[0] | {'event_id': 'new'}, events[0] | {'client_ip': '192.0.2.9'}])
        except ValueError as exc:
            if str(exc) != 'conflicting event':
                raise
        else:
            raise ValueError('conflicting replay accepted')
        if con.execute('select count(*) from events').fetchone()[0] != total:
            raise ValueError('partial page survived rollback')
        # Identical local ID in another source and site must remain distinct.
        ingest([events[0] | {'source': 'origin'}, events[0] | {'site': 'other-fixture'}])
        if con.execute('select count(*) from events').fetchone()[0] != total + 2:
            raise ValueError('event identity lost source/site scope')
    return dict(version=duckdb.__version__, rows=total, groups=groups,
                replay='unchanged', simulated_hash_collision='preserved all events',
                conflicting_page='rolled back', scoped_ids='distinct')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--duckdb', action='store_true', help='run local SQL using installed duckdb')
    parser.add_argument('--basin-export', type=Path, help='check a manually supplied JSON result; no requests')
    args = parser.parse_args()
    rows = corpus()
    check_local(rows)
    report = dict(python=platform.python_version(), cases=len(rows), local_profile='PASS',
                  duckdb='NOTRUN', basin='NOTRUN', network_calls=0)
    if args.duckdb:
        report['duckdb'] = duckdb_check(rows)
    if args.basin_export:
        if args.basin_export.stat().st_size > 1_000_000:
            raise ValueError('export exceeds 1 MB fixture limit')
        check_basin_export(rows, json.loads(args.basin_export.read_text(encoding='utf8')))
        report['basin'] = 'supplied export matches fixture; provenance not verified'
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
