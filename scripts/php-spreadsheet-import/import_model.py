"""Offline regression model. Inputs are synthetic observations, never spreadsheet files."""
import hashlib
import json

LIMITS = {
    'sheet_count': 1,
    'input_bytes': 1024 * 1024,
    'archive_entries': 64,
    'expanded_bytes': 8 * 1024 * 1024,
    'elapsed_ms': 5000,
    'peak_rss_bytes': 128 * 1024 * 1024,
    'temp_bytes': 16 * 1024 * 1024,
}
MAX_ROWS = 3
MAX_CELL_BYTES = 64


def initialize(db):
    db.executescript("""
        CREATE TABLE catalog (slug TEXT PRIMARY KEY, title TEXT NOT NULL);
        CREATE TABLE published (job TEXT PRIMARY KEY NOT NULL, digest TEXT NOT NULL);
        INSERT INTO catalog VALUES ('before', 'Previous title');
    """)


def publish(db, job, report, *, before_commit=lambda: None):
    """Single writer fixture, one report per job. SQLite rollback also covers worker exit."""
    if not isinstance(job, str) or not job.strip():
        raise ValueError('job id')
    for field, cap in LIMITS.items():
        seen = report.get(field)
        minimum = 0 if field in ('temp_bytes', 'elapsed_ms') else 1
        if type(seen) is not int or not minimum <= seen <= cap:
            raise ValueError(field)
    if report['expanded_bytes'] > 40 * report['input_bytes']:
        raise ValueError('expansion ratio')
    rows = report.get('rows')
    if not isinstance(rows, list) or not rows:
        raise ValueError('empty batch')

    db.execute('CREATE TEMP TABLE IF NOT EXISTS stage (slug TEXT PRIMARY KEY, title TEXT NOT NULL)')
    with db:
        db.execute('DELETE FROM stage')
        digest = hashlib.sha256()
        for number, row in enumerate(rows, start=1):
            if number > MAX_ROWS:
                raise ValueError('row limit')
            if not isinstance(row, list) or len(row) != 2:
                raise ValueError('column count')
            if any(not isinstance(v, str) or not v.strip() or len(v.encode()) > MAX_CELL_BYTES for v in row):
                raise ValueError('cell')
            db.execute('INSERT INTO stage VALUES (?, ?)', row)
            digest.update(json.dumps(row).encode() + b'\n')
        if report.get('eof') is not True or type(report.get('worker_exit')) is not int or report['worker_exit'] != 0:
            raise ValueError('incomplete import')
        previous = db.execute('SELECT digest FROM published WHERE job = ?', (job,)).fetchone()
        if previous:
            if previous[0] != digest.hexdigest():
                raise ValueError('job conflict')
            db.execute('DELETE FROM stage')
            return 'REPLAY'
        db.execute('DELETE FROM catalog')
        db.execute('INSERT INTO catalog SELECT slug, title FROM stage')
        db.execute('INSERT INTO published VALUES (?, ?)', (job, digest.hexdigest()))
        db.execute('DELETE FROM stage')
        before_commit()
    return 'COMMITTED'
