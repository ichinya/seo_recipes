"""Exercise two local Laravel workers. Supply a disposable Composer install, never an app."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time


def run(root, project):
    env = {k: os.environ[k] for k in ('PATH', 'SystemRoot', 'TEMP', 'TMP') if k in os.environ}
    env['FIXTURE_AUTOLOAD'] = str((project / 'vendor/autoload.php').resolve(strict=True))
    for release in ('A', 'B'):
        folder = root / release
        (folder / 'bootstrap/cache').mkdir(parents=True)
        (folder / 'config').mkdir()
        (folder / 'composer.json').write_text('{}')
        shutil.copyfile(Path(__file__).with_name('artisan.php'), folder / 'artisan')
    (root / 'jobs.sqlite').touch()
    php = shutil.which('php')
    if not php:
        raise RuntimeError('PHP CLI required')

    def artisan(release, *args):
        subprocess.run([php, 'artisan', *args], cwd=root / release, env=env, check=True, timeout=15)

    def pending():
        db = sqlite3.connect(root / 'jobs.sqlite')
        try:
            return db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0]
        finally:
            db.close()

    artisan('A', 'fixture:seed')
    work = ['queue:work', 'database', '--queue=sitemap', '--timeout=30', '--tries=2', '--sleep=1']
    with subprocess.Popen([php, 'artisan', *work], cwd=root / 'A', env=env) as old:
        try:
            deadline = time.monotonic() + 15
            while not (root / 'running').exists():
                if old.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError(f'A did not start job 41 (exit code {old.returncode})')
                time.sleep(0.05)
            artisan('B', 'queue:restart')
            if old.poll() is not None or pending() != 2:
                raise RuntimeError('A stopped before finishing its job')
            (root / 'finish').touch()
            if old.wait(timeout=15) != 0 or pending() != 1:
                raise RuntimeError('A must finish only job 41')
        finally:
            if old.poll() is None:
                old.kill()
    artisan('B', *work, '--stop-when-empty')
    events = [json.loads(line) for line in (root / 'events').read_text().splitlines()]
    expected = [['start:41', 'A'], ['done:41', 'A'], ['stop:ReceivedRestartSignal', 'A'],
                ['start:42', 'B'], ['done:42', 'B'], ['stop:QueueEmpty', 'B']]
    if [row[:2] for row in events] != expected or pending() != 0:
        raise RuntimeError(events)
    if ({r[2] for r in events[:3]} != {old.pid} or len({r[2] for r in events[3:]}) != 1
            or old.pid == events[3][2] or any(r[5] is not True for r in events)):
        raise RuntimeError('Worker identity or restart polling mismatch')
    print(json.dumps(dict(events=events, pending=0,
                          lock_sha256=hashlib.sha256((project / 'composer.lock').read_bytes()).hexdigest())))


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('Usage: python run.py PATH_TO_DISPOSABLE_COMPOSER_PROJECT')
    with tempfile.TemporaryDirectory(prefix='sitemap-queue-') as tmp:
        run(Path(tmp), Path(sys.argv[1]).resolve())
