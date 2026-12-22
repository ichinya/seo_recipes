"""Analyze captured checkBotId results, never call BotID or change an access rule."""
from collections import Counter

from evidence import known, timestamp, utc, unique_captures, version, window

KNOWN_CATEGORIES = frozenset(('Passed', 'ChallengeFailed', 'AutomationDetected',
    'VerifiedBot', 'FirewallBypass', 'CheckUnavailable', 'Unclassified'))
SCOPE_FIELDS = ('team_id', 'project_id', 'environment', 'deployment_id')


def category(result):
    if 'classificationCategory' not in result:
        return {'state': 'MISSING', 'value': None}
    value = result['classificationCategory']
    if value is None:
        return {'state': 'NULL', 'value': None}
    if not isinstance(value, str):
        return {'state': 'INVALID', 'value': None}
    return {'state': 'KNOWN' if value in KNOWN_CATEGORIES else 'UNKNOWN_VALUE', 'value': value}


def check_view(capture):
    result = capture.get('sdk_result')
    if not isinstance(result, dict):
        raise ValueError('captured SDK result must be an object')
    issues = []
    scope = capture.get('scope') if isinstance(capture.get('scope'), dict) else {}
    scoped = all(known(scope.get(key)) for key in SCOPE_FIELDS) and known(capture.get('scope_evidence'))
    if not scoped:
        issues.append('scope_unknown')
    trusted = capture.get('result_origin') == 'server_checkBotId' and known(capture.get('result_evidence'))
    if not trusted:
        issues.append('sdk_result_origin_unconfirmed')
    sdk_version = version(capture.get('sdk_version'))
    if sdk_version is None:
        issues.append('sdk_version_unknown')
    execution = capture.get('execution')
    if execution not in ('deployed', 'development'):
        issues.append('execution_context_unknown')
    local = execution != 'deployed'
    returned_bot = result.get('isBot') if type(result.get('isBot')) is bool else None
    if returned_bot is None:
        issues.append('is_bot_unknown')
    branch = 'UNKNOWN'
    if trusted and not local and returned_bot is not None:
        branch = 'BOT_BRANCH' if returned_bot else 'NON_BOT_BRANCH'
    diagnostic = category(result)
    if diagnostic['state'] in ('NULL', 'INVALID'):
        issues.append('category_does_not_match_sdk_string_or_undefined')
    if sdk_version is not None and sdk_version < (1, 5, 17):
        issues.append('category_sdk_older_than_1_5_17')
    priority = capture.get('priority_project')
    eligibility = 'UNKNOWN'
    if type(priority) is bool and known(capture.get('priority_evidence')) and scoped:
        eligibility = 'ELIGIBLE' if priority else 'NOT_ELIGIBLE'
    if diagnostic['state'] in ('KNOWN', 'UNKNOWN_VALUE'):
        availability = 'OBSERVED'
        if eligibility == 'NOT_ELIGIBLE':
            issues.append('category_present_on_reported_non_priority_project')
    elif eligibility == 'NOT_ELIGIBLE':
        availability = 'UNAVAILABLE_FOR_PROJECT'
    else:
        availability = 'UNKNOWN'
    context = capture.get('request_context') if isinstance(capture.get('request_context'), dict) else {}
    interval, observed_at = None, None
    try:
        start, end = window(context.get('window'))
        observed_at = timestamp(context.get('observed_at'))
        if not start <= observed_at < end:
            raise ValueError('check outside window')
        interval = {'start': utc(start), 'end': utc(end)}
    except ValueError:
        issues.append('request_time_or_window_unknown')
    associated = known(context.get('request_id')) and known(context.get('association_evidence'))
    if not associated:
        issues.append('request_association_unknown')
    verified = result.get('isVerifiedBot') if type(result.get('isVerifiedBot')) is bool else None
    verified_name = result.get('verifiedBotName') if known(result.get('verifiedBotName')) else None
    verified_category = result.get('verifiedBotCategory') if known(result.get('verifiedBotCategory')) else None
    identity = 'UNKNOWN'
    if trusted and not local and verified is True:
        identity = 'PROVIDER_VERIFIED_BOT' if verified_name else 'PROVIDER_VERIFIED_BOT_NAME_UNKNOWN'
    return {'observation': {'capture_id': capture['capture_id'], 'ordinal': 0},
        'sdk_version': capture.get('sdk_version'), 'scope': {key: scope.get(key) for key in SCOPE_FIELDS},
        'result_confirmed': bool(trusted and not local),
        'execution': execution, 'returned_is_bot': returned_bot, 'application_branch': branch,
        'category': diagnostic, 'priority_eligibility': eligibility, 'category_availability': availability,
        'bypassed': result.get('bypassed') if type(result.get('bypassed')) is bool else None,
        'verified_identity': {'state': identity, 'is_verified_bot': verified, 'name': verified_name,
            'category': verified_category},
        'request_id': context.get('request_id') if associated else None,
        'window': interval, 'observed_at': utc(observed_at) if observed_at else None,
        'can_correlate': bool(scoped and trusted and not local and associated and interval),
        'issues': sorted(set(issues))}


def analyze(bundle, cdn_report=None):
    captures, repeats = unique_captures(bundle)
    checks = [check_view(row) for row in captures]
    cdn_groups = cdn_report['correlation']['request_groups'] if cdn_report else []
    for check in checks:
        candidates = []
        if check['can_correlate']:
            scope = [check['scope'][key] for key in SCOPE_FIELDS]
            for group in cdn_groups:
                if group['scope'] == scope and group['window'] == check['window'] and group['request_id'] == check['request_id']:
                    candidates.extend(group['requests'])
        check['cdn_correlation'] = {'relation': 'SHARED_REQUEST_ID_ONLY' if candidates else 'UNCONFIRMED',
            'observations': candidates, 'unique_http_operations': None}
    counts = Counter(check['category']['value'] for check in checks if check['category']['state'] in ('KNOWN', 'UNKNOWN_VALUE'))
    return {'schema_version': 1, 'kind': 'local-botid-evidence', 'observed_checks': len(checks),
        'returned_is_bot_true': sum(check['returned_is_bot'] is True for check in checks),
        'returned_is_bot_unknown': sum(check['returned_is_bot'] is None for check in checks),
        'unconfirmed_result_observations': sum(not check['result_confirmed'] for check in checks),
        'observed_category_counts': dict(counts), 'counting_unit': 'captured_result_observations_not_http_requests', 'checks': checks,
        'duplicate_captures_ignored': repeats,
        'cdn_capture_state': cdn_report['capture_state'] if cdn_report else 'NOT_SUPPLIED',
        'population_completeness': 'NOT_ESTABLISHED', 'unique_http_operations': None,
        'live_qualification': 'NOT_RUN'}
