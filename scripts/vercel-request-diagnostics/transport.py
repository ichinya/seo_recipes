"""Bounded subprocess harness for the documented dispatch contract, NOT Vercel CLI.

Tests provide fake executables in a temporary directory. There is deliberately no
public CLI entry point: deployment lookup and protection credentials are not
implemented here. This helper never retries a process that actually started.
"""
import os
from pathlib import Path
import subprocess
import tempfile

from evidence import public_url, version

MAX_OUTPUT = 65536


def dispatch(target, *, executable_dir, environment, forwarded=(), cli_version='69.6.0', timeout_seconds=5):
    if target is None or target == '':
        return {'state': 'MISSING_TARGET', 'tool': None, 'attempts': [], 'exit_code': None}
    target = public_url(target)
    if not target.startswith('https://'):
        raise ValueError('the transport harness requires HTTPS')
    if not isinstance(forwarded, (tuple, list)) or not all(isinstance(arg, str) and '\x00' not in arg for arg in forwarded):
        raise ValueError('forwarded arguments must be a list of strings')
    if type(timeout_seconds) not in (int, float) or not 0 < timeout_seconds <= 30:
        raise ValueError('invalid process timeout')
    root = Path(executable_dir).resolve()
    if not root.is_dir() or not isinstance(environment, dict):
        raise ValueError('explicit executable directory and environment required')
    attempts = []
    def run(tool, args):
        attempts.append(tool)
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
            try:
                result = subprocess.run([str(root / tool), *args], shell=False,
                    stdout=output, stderr=errors, stdin=subprocess.DEVNULL,
                    cwd=root, env=environment, timeout=timeout_seconds, check=False)
            except FileNotFoundError:
                return {'state': 'START_FAILED' if (root / tool).exists() else 'MISSING_EXECUTABLE', 'tool': tool, 'exit_code': None}
            except subprocess.TimeoutExpired:
                return {'state': 'PROCESS_TIMEOUT', 'tool': tool, 'exit_code': None}
            except OSError:
                return {'state': 'START_FAILED', 'tool': tool, 'exit_code': None}
            output.seek(0)
            errors.seek(0)
            stdout, stderr = output.read(MAX_OUTPUT + 1), errors.read(MAX_OUTPUT + 1)
            if len(stdout) > MAX_OUTPUT or len(stderr) > MAX_OUTPUT:
                return {'state': 'OUTPUT_LIMIT', 'tool': tool, 'exit_code': result.returncode}
            return {'state': 'COMPLETED' if result.returncode == 0 else 'TOOL_FAILED',
                'tool': tool, 'exit_code': result.returncode, 'stdout': stdout, 'stderr': stderr}
    result = run('httpstat', [target, *forwarded])
    if result['state'] == 'MISSING_EXECUTABLE':
        baseline = version(cli_version)
        if forwarded:
            result['state'] = 'FORWARDED_FLAGS_REQUIRE_HTTPSTAT'
        elif baseline is None or baseline < (69, 5, 0):
            result['state'] = 'FALLBACK_VERSION_NOT_CONFIRMED'
        else:
            result = run('curl', ['--disable', '--silent', '--show-error', '--output', os.devnull,
                '--max-time', str(timeout_seconds), '--connect-timeout', str(min(timeout_seconds, 3)),
                '--proto', '=https', '--write-out', '%{json}', target])
    return {**result, 'attempts': attempts, 'live_qualification': 'NOT_RUN'}
