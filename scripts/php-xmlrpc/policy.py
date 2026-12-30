"""Offline gate for one static XML-RPC contract. Never generates or imports code."""
import json
import re
import sys
from pathlib import Path

PACKAGE = 'phpxmlrpc/phpxmlrpc'
ENDPOINT = 'https://catalog.test/rpc'
CONTRACT = {'catalog.title': [['string', 'int']], 'catalog.count': [['int']]}


def release(value):
    if not isinstance(value, str) or not re.fullmatch(r'v?(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}', value):
        return None
    return tuple(map(int, value.removeprefix('v').split('.')))


def review(report):
    if not isinstance(report, dict) or report.get('package') != PACKAGE:
        return 'UNKNOWN_PACKAGE'
    versions = [release(report.get(k)) for k in ('locked', 'installed')]
    if None in versions or report.get('official_release') is not True:
        return 'UNKNOWN_BUILD'
    if versions[0] != versions[1]:
        return 'MISMATCH'
    if versions[0] < (4, 11, 8):
        return 'UPDATE'
    if report.get('endpoint') != ENDPOINT or report.get('redirected') is not False:
        return 'UNAPPROVED_ENDPOINT'
    if report.get('return_source') is not False or report.get('loads_generated_code') is not False:
        return 'CODEGEN_REVIEW'
    # Compare data to a local contract, including all overloads and return types.
    if report.get('signatures') != CONTRACT:
        return 'SCHEMA_DRIFT'
    return 'STATIC_CLIENT'


if __name__ == '__main__':
    try:
        if len(sys.argv) != 2:
            raise ValueError
        decision = review(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')))
    except (OSError, ValueError):
        sys.exit(2)
    print(decision)
    sys.exit(0 if decision == 'STATIC_CLIENT' else 1)
