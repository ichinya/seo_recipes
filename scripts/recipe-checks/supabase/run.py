"""Opt-in SQL experiment. No host database, credentials, mounts, ports or image pull."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
IMAGE = 'postgres@sha256:5bf055c7e002b432aea71501b03b09c53097f68e4456a87529efb48637fae579'
BOOT = """
set -eu
initdb -D /tmp/pg -A trust --no-locale -E UTF8 >/dev/null
pg_ctl -D /tmp/pg -l /tmp/server.log -o "-h '' -k /tmp" -w start >/dev/null
psql -X -h /tmp -d postgres -v ON_ERROR_STOP=1 -Atq
"""


def run(sql):
    return subprocess.run(['docker', 'run', '--rm', '-i', '--pull=never', '--network=none',
                           '--read-only', '--user=postgres', '--cap-drop=ALL',
                           '--security-opt=no-new-privileges', '--tmpfs=/tmp:rw,size=192m,mode=1777',
                           '--entrypoint=sh', IMAGE, '-c', BOOT],
                          input=sql, text=True, encoding='utf-8', capture_output=True, timeout=60)


def require_failure(sql, injected, expected):
    marker = "SELECT lab.check_case('missing actor'"
    rejected = run(sql.replace(marker, injected + '\n' + marker))
    if rejected.returncode != 3 or expected not in rejected.stderr:
        raise SystemExit('Expected failure was not reproduced:\n' + rejected.stderr)


def main():
    migration = (HERE / 'migration.sql').read_text(encoding='utf-8')
    checks = (HERE / 'checks.sql').read_text(encoding='utf-8')
    sql = "BEGIN;\nSHOW server_version_num;\n" + migration + '\n' + checks + "\nROLLBACK;\n"
    result = run(sql)
    passed = [line for line in result.stderr.splitlines() if 'NOTICE:  ok ' in line]
    if result.returncode or result.stdout.strip() != '180007' or len(passed) != 32:
        raise SystemExit('PostgreSQL 18.7 or SQL checks failed:\n' + result.stdout + result.stderr)
    # A second permissive policy can widen the original one. Require a specific failure.
    require_failure(sql, 'CREATE POLICY too_wide ON lab.pages FOR SELECT TO authenticated USING (true);',
                    'case missing actor failed (state 00000, count 2')
    require_failure(sql, "UPDATE lab.memberships SET tenant='b' WHERE actor='member-a';",
                    'case member failed (state 00000, count 1, IDs {2}')
    # Keep SELECT and UPDATE USING intact. Each write check must fail independently.
    require_failure(sql, 'ALTER POLICY add_page ON lab.pages WITH CHECK (true);',
                    'case foreign insert without returning failed (state 00000, count 1, IDs <NULL>, snapshot match f)')
    require_failure(sql, 'ALTER POLICY edit ON lab.pages WITH CHECK (true);',
                    'case tenant move without returning failed (state 00000, count 1, IDs <NULL>, snapshot match f)')
    require_failure(sql, 'ALTER POLICY remove ON lab.pages USING (true);',
                    'case delete without returning failed (state 00000, count 2, IDs <NULL>, snapshot match f)')
    print(json.dumps(dict(postgres='18.7', image=IMAGE, sql_cases=len(passed),
                          migration_sha256=sha256(migration.encode()).hexdigest(),
                          checks_sha256=sha256(checks.encode()).hexdigest(),
                          permissive_policy='rejected', wrong_tenant='rejected',
                          permissive_insert='rejected', permissive_update='rejected', permissive_delete='rejected',
                          supabase_api='NOTRUN', realtime='NOTRUN')))


if __name__ == '__main__':
    main()
