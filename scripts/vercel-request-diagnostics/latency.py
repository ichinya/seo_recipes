"""Interpret an explicit curl --write-out JSON profile; never measure a network.

CLI httpstat's human output is not this schema. All context outside `metrics`
is local capture evidence. Timings are cumulative seconds, not additive phases.
"""
from decimal import Decimal, InvalidOperation

from evidence import known, public_url, timestamp, utc, unique_captures

TIME_KEYS = ('time_namelookup', 'time_connect', 'time_appconnect', 'time_pretransfer',
             'time_starttransfer', 'time_total', 'time_redirect')
SCOPE_FIELDS = ('team_id', 'project_id', 'environment', 'deployment_id')
CLIENT_FIELDS = ('vantage_id', 'network_profile', 'address_family', 'proxy_profile')
CACHE_STATUSES = frozenset(('HIT', 'MISS', 'STALE', 'PRERENDER', 'REVALIDATED', 'BYPASS'))


def seconds(value):
    if type(value) not in (str, int, float):
        return None
    try:
        number = Decimal(str(value))
        return number if number.is_finite() and 0 <= number <= 86400 and number.as_tuple().exponent >= -6 else None
    except InvalidOperation:
        return None


def integer(value, minimum=0):
    return value if type(value) is int and value >= minimum else None


def text_number(value):
    return format(value, 'f') if value is not None else None


def cache_header(headers):
    if not isinstance(headers, dict):
        return None
    matches = [value for key, value in headers.items() if isinstance(key, str) and key.lower() == 'x-vercel-cache']
    if len(matches) != 1 or not known(matches[0]):
        return None
    return matches[0]


def capture_view(capture):
    metrics = capture.get('metrics')
    if not isinstance(metrics, dict):
        raise ValueError('curl metrics object required')
    command = capture.get('command') if isinstance(capture.get('command'), dict) else {}
    request = capture.get('request') if isinstance(capture.get('request'), dict) else {}
    client = capture.get('client') if isinstance(capture.get('client'), dict) else {}
    scope = capture.get('scope') if isinstance(capture.get('scope'), dict) else {}
    resolution = capture.get('deployment_resolution') if isinstance(capture.get('deployment_resolution'), dict) else {}
    issues = []
    requested_url, effective_url = None, None
    try:
        requested_url = public_url(request.get('url'))
        effective_url = public_url(metrics.get('url_effective'))
    except ValueError:
        issues.append('request_or_effective_url_unknown')
    measured_at = None
    try:
        measured_at = timestamp(capture.get('observed_at'))
    except ValueError:
        issues.append('observation_time_unknown')
    identity = 'UNKNOWN'
    if all(known(scope.get(key)) for key in SCOPE_FIELDS) and known(capture.get('scope_evidence')):
        try:
            resolved_url = public_url(resolution.get('url'))
            resolved_at = timestamp(resolution.get('observed_at'))
            age_limit = seconds(resolution.get('max_age_seconds'))
            if not known(resolution.get('evidence')) or measured_at is None or age_limit is None or age_limit <= 0:
                raise ValueError('resolution evidence incomplete')
            age = Decimal(str((measured_at - resolved_at).total_seconds()))
            if resolution.get('mode') != 'pinned_deployment_url':
                identity = 'NOT_PINNED'
            elif age < 0 or age > age_limit:
                identity = 'STALE_OR_FUTURE_RESOLUTION'
            elif resolution.get('deployment_id') != scope['deployment_id'] or resolved_url != requested_url or effective_url != resolved_url:
                identity = 'MISMATCH'
            else:
                identity = 'CONFIRMED_FROM_CAPTURE_EVIDENCE'
        except ValueError:
            pass
    if identity != 'CONFIRMED_FROM_CAPTURE_EVIDENCE':
        issues.append('deployment_identity_' + identity.lower())
    exit_code = integer(command.get('exit_code'))
    if exit_code is None:
        transport = 'UNKNOWN_EXIT'
    elif exit_code == 28:
        transport = 'TIMEOUT'
    elif exit_code in (35, 60):
        transport = 'TLS_FAILURE'
    elif exit_code != 0:
        transport = 'TRANSFER_FAILED'
    else:
        transport = 'TRANSFER_COMPLETED'
    if transport != 'TRANSFER_COMPLETED':
        issues.append('transport_' + transport.lower())
    if 'exitcode' in metrics and (type(metrics['exitcode']) is not int or metrics['exitcode'] != exit_code):
        issues.append('writeout_and_process_exit_conflict')
    status = integer(metrics.get('response_code'))
    if status is None and 'response_code' not in metrics:
        status = integer(metrics.get('http_code'))
    if 'response_code' in metrics and 'http_code' in metrics and metrics['response_code'] != metrics['http_code']:
        issues.append('http_status_fields_conflict')
    if status is not None and not 100 <= status <= 599:
        status = None
    expected_status = integer(request.get('expected_http_status'), 100)
    if expected_status is not None and expected_status > 599:
        expected_status = None
    http_state = 'UNKNOWN'
    if status is not None:
        http_state = 'HTTP_ERROR' if status >= 400 else 'EXPECTED_STATUS' if status == expected_status else 'UNEXPECTED_STATUS'
    if http_state != 'EXPECTED_STATUS':
        issues.append('http_' + http_state.lower())
    profile = command.get('instrument') == 'curl-writeout-v1' and capture.get('time_unit') == 'seconds'
    times = {key: seconds(metrics.get(key)) if profile else None for key in TIME_KEYS}
    if not profile:
        issues.append('unknown_timing_profile_or_unit')
    if any(value is None for value in times.values()):
        issues.append('timing_fields_missing_or_invalid')
    redirects = integer(metrics.get('num_redirects'))
    connections = integer(metrics.get('num_connects'))
    protocol = metrics.get('http_version') if isinstance(metrics.get('http_version'), str) else None
    scheme = effective_url.split(':', 1)[0] if effective_url else None
    tls_state = 'UNKNOWN'
    if scheme == 'http':
        tls_state = 'NOT_APPLICABLE'
    elif scheme == 'https':
        if command.get('tls_verify_enabled') is False:
            tls_state = 'VERIFICATION_DISABLED'
        elif exit_code in (35, 60) or (integer(metrics.get('ssl_verify_result')) or 0) > 0:
            tls_state = 'FAILED'
        elif command.get('tls_verify_enabled') is True and metrics.get('ssl_verify_result') == 0 and type(metrics.get('ssl_verify_result')) is int and exit_code == 0 and connections == 1 and (times['time_appconnect'] or 0) > 0:
            tls_state = 'VERIFIED_FINAL_CONNECTION'
    if scheme == 'https' and tls_state != 'VERIFIED_FINAL_CONNECTION':
        issues.append('tls_' + tls_state.lower())
    phases = None
    if not profile or any(value is None for value in times.values()):
        phase_state = 'UNKNOWN_TIMINGS'
    elif exit_code != 0:
        phase_state = 'INCOMPLETE_TRANSFER'
    elif redirects is None or connections is None:
        phase_state = 'UNKNOWN_REDIRECT_OR_CONNECTION_CONTEXT'
    elif redirects > 0 or times['time_redirect'] > 0:
        phase_state = 'MULTI_HOP'
    elif connections == 0:
        phase_state = 'REUSED_CONNECTION'
    elif connections != 1:
        phase_state = 'MULTIPLE_CONNECTIONS'
    elif protocol not in ('1.0', '1.1', '2'):
        phase_state = 'UNSUPPORTED_OR_UNKNOWN_PROTOCOL'
    else:
        keys = ['time_namelookup', 'time_connect']
        if scheme == 'https':
            keys.append('time_appconnect')
        keys += ['time_pretransfer', 'time_starttransfer', 'time_total']
        ordered = [times[key] for key in keys]
        if scheme not in ('http', 'https') or ordered != sorted(ordered) or (scheme == 'https' and times['time_appconnect'] <= 0) or (scheme == 'http' and times['time_appconnect'] != 0):
            phase_state = 'INCONSISTENT_CUMULATIVE_TIMINGS'
        else:
            phase_state = 'SINGLE_CONNECTION_DECOMPOSITION'
            ready = times['time_appconnect'] if scheme == 'https' else times['time_connect']
            phases = {'dns_s': times['time_namelookup'],
                'connection_s': times['time_connect'] - times['time_namelookup'],
                'secure_setup_s': times['time_appconnect'] - times['time_connect'] if scheme == 'https' else None,
                'wait_after_connection_ready_s': times['time_starttransfer'] - ready,
                'body_transfer_s': times['time_total'] - times['time_starttransfer']}
    if phase_state != 'SINGLE_CONNECTION_DECOMPOSITION':
        issues.append('phase_' + phase_state.lower())
    cache = cache_header(capture.get('response_headers'))
    if cache is None:
        issues.append('cache_status_unknown')
    elif cache not in CACHE_STATUSES:
        issues.append('cache_status_unknown_value')
    context = {**{key: scope.get(key) for key in SCOPE_FIELDS},
        **{key: client.get(key) for key in CLIENT_FIELDS},
        'url': effective_url, 'method': request.get('method'), 'request_profile': request.get('profile'),
        'http_version': protocol, 'cache_status': cache, 'instrument': command.get('instrument'),
        'tool_version': command.get('version'), 'http_status': status,
        'tls_state': tls_state}
    string_keys = [key for key in context if key != 'http_status']
    if any(not known(context[key]) for key in string_keys):
        issues.append('comparison_context_unknown')
    if request.get('method') != 'GET':
        issues.append('non_get_capture_requires_separate_profile')
    return {'capture_id': capture['capture_id'], 'observed_at': utc(measured_at) if measured_at else None,
        'deployment_identity': identity, 'transport_state': transport, 'exit_code': exit_code,
        'http_state': http_state, 'http_status': status, 'tls_state': tls_state,
        'cache_status': {'value': cache, 'state': 'KNOWN' if cache in CACHE_STATUSES else 'MISSING' if cache is None else 'UNKNOWN_VALUE'},
        'cumulative_s': {key: text_number(value) for key, value in times.items()},
        'phase_state': phase_state, 'phase_s': {key: text_number(value) for key, value in phases.items()} if phases else None,
        'context': context, 'comparison_ready': not issues,
        'origin_cpu_s': None, 'cold_start': 'NOT_ESTABLISHED', 'issues': sorted(set(issues))}


def compare(before, after):
    reasons = []
    if not before['comparison_ready'] or not after['comparison_ready']:
        reasons.append('capture_not_qualified_for_comparison')
    if before['capture_id'] == after['capture_id']:
        reasons.append('same_capture')
    changed = [key for key in before['context'] if before['context'][key] != after['context'][key]]
    if changed:
        reasons.append('comparison_context_changed')
    try:
        if timestamp(after['observed_at']) <= timestamp(before['observed_at']):
            reasons.append('later_observation_not_confirmed')
    except ValueError:
        reasons.append('observation_time_unknown')
    if reasons:
        return {'state': 'NOT_COMPARABLE', 'reasons': reasons, 'changed_context': changed, 'total_delta_s': None, 'total_change_percent': None}
    old, new = Decimal(before['cumulative_s']['time_total']), Decimal(after['cumulative_s']['time_total'])
    return {'state': 'OBSERVATION_DELTA', 'reasons': [], 'changed_context': [],
        'total_delta_s': text_number(new - old), 'total_change_percent': text_number((new - old) / old * 100) if old > 0 else None,
        'interpretation': 'difference_between_two_observations_not_origin_cpu_or_performance_SLA'}


def analyze(bundle):
    captures, repeats = unique_captures(bundle)
    views = [capture_view(capture) for capture in captures]
    by_id = {capture['capture_id']: capture for capture in views}
    comparisons = []
    pairs = bundle.get('compare', [])
    if not isinstance(pairs, list) or len(pairs) > 256:
        raise ValueError('invalid comparison list')
    for pair in pairs:
        if not isinstance(pair, list) or len(pair) != 2 or any(not isinstance(key, str) or key not in by_id for key in pair):
            raise ValueError('comparison references unknown capture')
        comparisons.append({'before': pair[0], 'after': pair[1], **compare(by_id[pair[0]], by_id[pair[1]])})
    return {'schema_version': 1, 'kind': 'local-latency-evidence', 'captures': views,
        'duplicate_captures_ignored': repeats, 'comparisons': comparisons,
        'live_qualification': 'NOT_RUN'}
