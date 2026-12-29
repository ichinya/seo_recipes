from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from evidence import load_json, strict_json
import latency
from transport import dispatch

HERE = Path(__file__).parent
BASE = load_json(HERE / 'fixtures' / 'latency.json')['captures'][0]


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.trace = self.root / 'calls.jsonl'
        self.environment = {'PATH': str(self.root), 'TRACE_FILE': str(self.trace)}
        if os.name == 'nt':
            # Windows cannot launch a shebang directly. Only adapt the two
            # generated Python fixtures, keeping real subprocess I/O and timeouts.
            self.environment['SystemRoot'] = os.environ['SystemRoot']
            run = subprocess.run

            def launch(argv, **kwargs):
                tool = Path(argv[0])
                if tool.is_file() and tool.read_bytes().startswith(b'#!'):
                    argv = [sys.executable, '-I', '-S', *argv]
                return run(argv, **kwargs)

            launcher = patch('transport.subprocess.run', side_effect=launch)
            launcher.start()
            self.addCleanup(launcher.stop)

    def executable(self, name, exit_code=0, output='{}', delay=0, stderr=''):
        code = '#!' + sys.executable + '\n' + '\n'.join([
            'import json, os, sys, time',
            'with open(os.environ["TRACE_FILE"], "a") as f: f.write(json.dumps({"tool": ' + repr(name) + ', "args": sys.argv[1:]}) + "\\n")',
            'time.sleep(' + repr(delay) + ')',
            'sys.stdout.write(' + repr(output) + ')',
            'sys.stderr.write(' + repr(stderr) + ')',
            'sys.exit(' + str(exit_code) + ')',
        ]) + '\n'
        path = self.root / name
        path.write_text(code)
        path.chmod(0o700)

    def run_tools(self, **kwargs):
        return dispatch('https://fixture-deployment.example.test/health', executable_dir=self.root, environment=self.environment, **kwargs)

    def calls(self):
        return [json.loads(line) for line in self.trace.read_text().splitlines()] if self.trace.exists() else []

    def test_installed_httpstat_runs_once_without_curl(self):
        self.executable('httpstat')
        self.executable('curl')
        report = self.run_tools()
        self.assertEqual(report['state'], 'COMPLETED')
        self.assertEqual([row['tool'] for row in self.calls()], ['httpstat'])

    def test_missing_httpstat_uses_curl_and_real_json_normalization(self):
        self.executable('curl', output=json.dumps(BASE['metrics']))
        result = self.run_tools()
        self.assertEqual(result['attempts'], ['httpstat', 'curl'])
        self.assertEqual([row['tool'] for row in self.calls()], ['curl'])
        self.assertIn('%{json}', self.calls()[0]['args'])
        self.assertNotIn('--insecure', self.calls()[0]['args'])
        self.assertNotIn('-L', self.calls()[0]['args'])
        capture = deepcopy(BASE)
        capture['metrics'] = strict_json(result['stdout'].decode())
        capture['command']['exit_code'] = result['exit_code']
        self.assertEqual(latency.capture_view(capture)['phase_state'], 'SINGLE_CONNECTION_DECOMPOSITION')

    def test_started_httpstat_failure_never_retries_with_curl(self):
        self.executable('httpstat', exit_code=28)
        self.executable('curl')
        result = self.run_tools()
        self.assertEqual(result['state'], 'TOOL_FAILED')
        self.assertEqual(result['exit_code'], 28)
        self.assertEqual([row['tool'] for row in self.calls()], ['httpstat'])

    def test_httpstat_process_timeout_never_retries(self):
        self.executable('httpstat', delay=2)
        self.executable('curl')
        # A timeout may kill the child before it writes the trace. Count real
        # launches in the parent instead, without replacing subprocess execution.
        with patch('transport.subprocess.run', wraps=subprocess.run) as run:
            result = self.run_tools(timeout_seconds=0.15)
        self.assertEqual(result['state'], 'PROCESS_TIMEOUT')
        self.assertEqual(result['attempts'], ['httpstat'])
        run.assert_called_once()
        self.assertEqual(Path(run.call_args.args[0][0]), self.root / 'httpstat')

    def test_forwarded_flags_require_actual_httpstat(self):
        self.executable('curl')
        result = self.run_tools(forwarded=['-I'])
        self.assertEqual(result['state'], 'FORWARDED_FLAGS_REQUIRE_HTTPSTAT')
        self.assertEqual(self.calls(), [])
        self.executable('httpstat')
        flags = ['-I', 'literal-$(not-executed)']
        # This test checks argument forwarding, not the child startup deadline.
        result = self.run_tools(forwarded=flags, timeout_seconds=30)
        self.assertEqual(result['state'], 'COMPLETED')
        calls = self.calls()
        self.assertEqual([row['tool'] for row in calls], ['httpstat'])
        self.assertEqual(calls[0]['args'][-2:], flags)

    def test_old_cli_profile_does_not_claim_supported_fallback(self):
        self.executable('curl')
        result = self.run_tools(cli_version='69.4.0')
        self.assertEqual(result['state'], 'FALLBACK_VERSION_NOT_CONFIRMED')
        self.assertEqual(self.calls(), [])

    def test_missing_both_tools_is_not_a_zero_latency_measurement(self):
        result = self.run_tools()
        self.assertEqual(result['state'], 'MISSING_EXECUTABLE')
        self.assertIsNone(result['exit_code'])
        self.assertEqual(self.calls(), [])

    def test_non_executable_httpstat_is_start_failure_not_fallback(self):
        blocked = self.root / 'httpstat'
        blocked.write_text('not an executable')
        blocked.chmod(0o600)
        self.executable('curl')
        result = self.run_tools()
        self.assertEqual(result['state'], 'START_FAILED')
        self.assertEqual(self.calls(), [])

    def test_curl_failure_is_not_retried_or_replaced_by_http_200(self):
        metrics = deepcopy(BASE['metrics'])
        metrics['exitcode'] = 28
        self.executable('curl', exit_code=28, output=json.dumps(metrics), stderr='Synthetic timeout')
        result = self.run_tools()
        self.assertEqual([row['tool'] for row in self.calls()], ['curl'])
        capture = deepcopy(BASE)
        capture['metrics'] = strict_json(result['stdout'].decode())
        capture['command']['exit_code'] = result['exit_code']
        view = latency.capture_view(capture)
        self.assertEqual(view['transport_state'], 'TIMEOUT')
        self.assertFalse(view['comparison_ready'])

    def test_missing_target_does_not_start_a_process(self):
        self.executable('httpstat')
        result = dispatch(None, executable_dir=self.root, environment=self.environment)
        self.assertEqual(result['state'], 'MISSING_TARGET')
        self.assertEqual(self.calls(), [])

    def test_excessive_subprocess_output_is_explicitly_unusable(self):
        self.executable('httpstat', output='x' * 65537)
        self.executable('curl')
        result = self.run_tools()
        self.assertEqual(result['state'], 'OUTPUT_LIMIT')
        self.assertNotIn('stdout', result)
        self.assertEqual([row['tool'] for row in self.calls()], ['httpstat'])


if __name__ == '__main__':
    unittest.main()
