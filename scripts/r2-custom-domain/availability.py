"""Offline R2 domain checks on redacted observations. Makes no network calls."""
import json
import re
import sys
from datetime import datetime
from pathlib import Path


def configuration(target, zone, binding):
    if (zone.get('success') is not True or binding.get('success') is not True
            or zone.get('errors') or binding.get('errors')):
        return 'UNKNOWN'
    if (zone.get('account', {}).get('id') != target['account']
            or binding.get('account') != target['account']
            or zone.get('id') != target['zone'] or binding.get('zoneId') != target['zone']
            or binding.get('bucket') != target['bucket'] or binding.get('domain') != target['domain']):
        return 'MISMATCH'
    if binding.get('enabled') is False:
        return 'DISABLED'
    status = binding.get('status', {})
    if (zone.get('status') != 'active' or binding.get('enabled') is not True
            or status.get('ownership') != 'active' or status.get('ssl') != 'active'):
        return 'NOT_READY'
    return 'READY'


def delivery(target, probe):
    if probe.get('url') != 'https://' + target['domain'] + target['path']:
        return 'WRONG_URL'
    if probe.get('dns') is not True or probe.get('tls') is not True:
        return 'TRANSPORT'
    code = probe.get('get')
    if code in (502, 522):
        return f'HTTP_{code}'
    if code != 200 or probe.get('head') != 200 or probe.get('redirected') is not False:
        return 'HTTP_CHECK'
    mime = probe.get('mime')
    if (not isinstance(mime, str) or mime.lower() != target['mime'].lower()
            or type(probe.get('bytes')) is not int
            or any(probe.get(key) != target[key] for key in ('sha256', 'bytes'))):
        return 'WRONG_OBJECT'
    return 'VERIFIED'


def evaluate(report):
    target = report['target']
    for key in ('account', 'zone', 'bucket', 'domain', 'path', 'mime', 'sha256', 'page'):
        if not isinstance(target[key], str) or not target[key].strip():
            raise ValueError(key)
    if (not target['page'].startswith('https://') or not re.fullmatch('[0-9a-f]{64}', target['sha256']) or not target['path'].startswith('/')
            or type(target['bytes']) is not int or target['bytes'] <= 0):
        raise ValueError('baseline')
    zone = report['zone']
    config = configuration(target, zone, report['binding'])
    paused = zone.get('paused')
    mode = ('PAUSED' if paused else 'UNPAUSED') if type(paused) is bool else 'UNKNOWN'
    if config in ('MISMATCH', 'UNKNOWN'):
        mode = 'UNKNOWN'
    results = []
    successful_networks = set()
    last_time = None
    last_failure = None
    failed = False
    observed = datetime.fromisoformat(report['observed_at'].replace('Z', '+00:00'))
    if observed.tzinfo is None or not isinstance(report['probes'], list):
        raise ValueError('observation')
    for probe in report['probes']:
        timestamp = datetime.fromisoformat(probe['utc'].replace('Z', '+00:00'))
        network = probe['network']
        if (timestamp.tzinfo is None or timestamp > observed or (last_time and timestamp <= last_time)
                or not isinstance(network, str) or not network.strip()):
            raise ValueError('probe order or identity')
        last_time = timestamp
        result = delivery(target, probe)
        results.append(result)
        if result == 'VERIFIED' and (observed - timestamp).total_seconds() <= 300:
            successful_networks.add(network.strip().lower())
        else:
            if result != 'VERIFIED':
                last_failure = timestamp
                failed |= result in ('HTTP_502', 'HTTP_522')
            successful_networks.clear()
    verified = len(successful_networks) >= 2
    state = ('RECOVERED' if failed else 'AVAILABLE') if verified else 'UNCONFIRMED'
    page = report.get('page', {})
    try:
        page_time = datetime.fromisoformat(page['utc'].replace('Z', '+00:00'))
        fresh = (page_time.tzinfo is not None and 0 <= (observed - page_time).total_seconds() <= 300
                 and (last_failure is None or page_time > last_failure))
    except (KeyError, AttributeError, ValueError):
        fresh = False
    seo = (fresh and page.get('status') == 200
           and page.get('url') == target['page'] and page.get('canonical') == target['page']
           and page.get('asset') == 'https://' + target['domain'] + target['path']
           and page.get('indexable') is True and page.get('rendered') is True)
    return dict(api=config, zone=mode, probes=results, delivery=state, seo=seo,
                passed=config == 'READY' and mode != 'UNKNOWN' and verified and seo)


if __name__ == '__main__':
    try:
        if len(sys.argv) != 2:
            raise ValueError('expected one report')
        verdict = evaluate(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')))
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        sys.exit(2)
    print(json.dumps(verdict))
    sys.exit(0 if verdict['passed'] else 1)
