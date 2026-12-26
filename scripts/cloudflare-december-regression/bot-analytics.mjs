// Read-only analysis of a locally normalized snapshot, NOT a Cloudflare API schema.
export const PRECURSOR_OUTCOMES = Object.freeze(['Passed', 'Failed', 'Bypassed', 'Suppressed']);
const DAY = 86_400_000;
const finiteCount = value => Number.isSafeInteger(value) && value >= 0;
const knownString = value => typeof value === 'string' && value.trim().length > 0;
const date = value => typeof value === 'string' && /(?:Z|[+-]\d\d:\d\d)$/.test(value) ? Date.parse(value) : NaN;
const safeSum = values => values.every(finiteCount) && Number.isSafeInteger(values.reduce((a, b) => a + b, 0))
  ? values.reduce((a, b) => a + b, 0) : null;
const rate = (numerator, denominator, eligible) => ({
  numerator: finiteCount(numerator) ? numerator : null,
  denominator: finiteCount(denominator) ? denominator : null,
  value: eligible && finiteCount(numerator) && finiteCount(denominator) && denominator > 0 ? numerator / denominator : null,
  reason: !eligible ? 'incomplete_evidence' : denominator === 0 ? 'zero_denominator' : denominator === null ? 'unknown_denominator' : 'known'
});

export function analyzePrecursor(snapshot = {}) {
  snapshot = snapshot && typeof snapshot === 'object' ? snapshot : {};
  const issues = [];
  const counts = Object.fromEntries(PRECURSOR_OUTCOMES.map(outcome => {
    const value = snapshot.counts?.[outcome];
    if (!finiteCount(value)) issues.push(`count_${outcome}_unknown`);
    return [outcome, finiteCount(value) ? value : null];
  }));
  const start = date(snapshot.window?.start);
  const end = date(snapshot.window?.end);
  const captured = date(snapshot.capturedAt);
  const validWindow = Number.isFinite(start) && Number.isFinite(end) && Number.isFinite(captured)
    && end > start && end <= captured && start >= captured - 7 * DAY;
  if (!validWindow) issues.push('window_outside_known_seven_day_retention');
  if (snapshot.population !== 'requests') issues.push('request_population_not_established');
  if (snapshot.completePopulation !== true) issues.push('population_incomplete');
  if (!['zone', 'filtered_paths'].includes(snapshot.view)) issues.push('view_unknown');
  if (snapshot.view === 'filtered_paths') issues.push('filtered_paths_not_zone_total');
  if (!knownString(snapshot.zoneRef) || !knownString(snapshot.filterRevision)) issues.push('scope_unknown');
  if (!knownString(snapshot.policy?.revision) || !['Monitor', 'Armed'].includes(snapshot.policy?.mode)
    || typeof snapshot.policy?.showInterstitial !== 'boolean') issues.push('policy_unknown');
  if (snapshot.timezone !== 'UTC') issues.push('normalize_window_to_utc');
  const shown = safeSum([counts.Passed, counts.Failed]);
  const notShown = safeSum([counts.Bypassed, counts.Suppressed]);
  const total = safeSum(PRECURSOR_OUTCOMES.map(outcome => counts[outcome]));
  if (PRECURSOR_OUTCOMES.every(outcome => counts[outcome] !== null) && total === null) issues.push('count_sum_overflow');
  const eligible = issues.length === 0;
  return {
    state: eligible ? 'COMPLETE_REQUEST_SNAPSHOT' : 'UNKNOWN', counts,
    denominators: { shown, notShown, allFourOutcomes: total },
    rates: {
      passedAmongShown: rate(counts.Passed, shown, eligible),
      shownAmongFourOutcomes: rate(shown, total, eligible),
      failedAmongShown: rate(counts.Failed, shown, eligible)
    },
    issues,
    interpretation: 'Request outcomes only; no unique visitor, identity, conversion or causal conclusion.',
    action: 'REPORT_ONLY'
  };
}

const SOURCES = new Set(['Machine Learning', 'Heuristics', 'Behavioral Analysis', 'Not Computed']);
export function describeBotObservation(record = {}) {
  record = record && typeof record === 'object' ? record : {};
  const validScore = Number.isInteger(record.score) && record.score >= 0 && record.score <= 99;
  const score = validScore ? record.score : null;
  return {
    score, scoreState: score === null ? 'UNKNOWN' : score === 0 ? 'NOT_COMPUTED' : 'SCORED',
    source: SOURCES.has(record.scoreSource) ? record.scoreSource : 'UNKNOWN',
    verifiedBot: typeof record.verifiedBot === 'boolean' ? record.verifiedBot : null,
    // Behavioral Analysis remains active: its name cannot identify the retired engine.
    legacyAnomalyDetection: 'NOT_INFERRED',
    identityFromScore: 'NOT_INFERRED'
  };
}

function normalizedRows(snapshot, issues, side) {
  if (!Array.isArray(snapshot?.records) || snapshot.records.length > 10_000) {
    issues.push(`${side}_records_invalid`); return new Map();
  }
  const map = new Map();
  for (const row of snapshot.records) {
    if (!row || typeof row.requestKey !== 'string' || !/^[a-zA-Z0-9_-]{1,96}$/.test(row.requestKey)) {
      issues.push(`${side}_invalid_request_key`); continue;
    }
    if (map.has(row.requestKey)) { issues.push(`${side}_duplicate_request_key`); continue; }
    map.set(row.requestKey, row);
  }
  return map;
}

function decision(score, threshold) { return score !== null && score > 0 ? score < threshold : null; }
function confusion(rows, threshold) {
  const result = { labelledScored: 0, truePositive: 0, falsePositive: 0, trueNegative: 0, falseNegative: 0, excluded: 0 };
  for (const row of rows) {
    const match = decision(describeBotObservation(row).score, threshold);
    if (match === null || !['legitimate', 'abusive'].includes(row.label)) { result.excluded++; continue; }
    result.labelledScored++;
    if (row.label === 'abusive') result[match ? 'truePositive' : 'falseNegative']++;
    else result[match ? 'falsePositive' : 'trueNegative']++;
  }
  return result;
}

export function compareBotSnapshots(before = {}, after = {}, threshold = 30) {
  before = before && typeof before === 'object' ? before : {};
  after = after && typeof after === 'object' ? after : {};
  if (!Number.isInteger(threshold) || threshold < 1 || threshold > 100) throw new Error('Invalid local analysis threshold');
  const issues = [];
  for (const field of ['zoneRef', 'corpusRevision', 'filterRevision', 'wafPolicyRevision']) {
    if (!knownString(before[field]) || before[field] !== after[field]) issues.push(`${field}_mismatch_or_unknown`);
  }
  for (const [side, snapshot] of [['before', before], ['after', after]]) {
    if (snapshot.completePopulation !== true || snapshot.population !== 'requests') issues.push(`${side}_population_unknown`);
    if (!knownString(snapshot.modelRevision)) issues.push(`${side}_model_revision_unknown`);
    if (typeof snapshot.autoUpdate !== 'boolean' || !knownString(snapshot.observationRevision)) issues.push(`${side}_configuration_unknown`);
    if (!Number.isFinite(date(snapshot.observedAt))) issues.push(`${side}_time_unknown`);
  }
  if (!(date(after.observedAt) > date(before.observedAt))) issues.push('comparison_time_order_unknown_or_invalid');
  const left = normalizedRows(before, issues, 'before');
  const right = normalizedRows(after, issues, 'after');
  const keys = new Set([...left.keys(), ...right.keys()]);
  if (keys.size === 0) issues.push('empty_corpus');
  const pairs = [];
  for (const key of keys) {
    const a = left.get(key), b = right.get(key);
    if (!a || !b) { issues.push('unpaired_corpus'); continue; }
    if (a.label !== b.label) issues.push('ground_truth_changed');
    const x = describeBotObservation(a), y = describeBotObservation(b);
    const prior = decision(x.score, threshold), next = decision(y.score, threshold);
    const label = a.label === b.label && ['legitimate', 'abusive'].includes(a.label) ? a.label : 'unknown';
    if (label === 'unknown') issues.push('ground_truth_unknown');
    pairs.push({
      requestKey: key, label,
      before: x, after: y,
      scoreDelta: x.scoreState === 'SCORED' && y.scoreState === 'SCORED' ? y.score - x.score : null,
      localThresholdCrossing: prior === null || next === null ? 'UNKNOWN' : prior === next ? 'NONE' : next ? 'ENTER_MATCH' : 'LEAVE_MATCH',
      // Only a collector's observed action is evidence; the threshold does not imply Block.
      observedActionChanged: knownString(a.observedAction) && knownString(b.observedAction) ? a.observedAction !== b.observedAction : null
    });
  }
  const uniqueIssues = [...new Set(issues)];
  const cross = pairs.reduce((acc, pair) => { acc[pair.localThresholdCrossing]++; return acc; }, { ENTER_MATCH: 0, LEAVE_MATCH: 0, NONE: 0, UNKNOWN: 0 });
  return {
    state: uniqueIssues.length === 0 ? 'COMPARABLE_LABELED_CORPUS' : 'INCOMPLETE_COMPARISON',
    threshold: { operator: '<', value: threshold, source: 'local_analysis_choice', productionRecommendation: false },
    comparedPairs: pairs.length, distinctCorpusKeys: keys.size, crossings: cross,
    modelContext: {
      before: { revision: knownString(before.modelRevision) ? before.modelRevision : null, autoUpdate: typeof before.autoUpdate === 'boolean' ? before.autoUpdate : null },
      after: { revision: knownString(after.modelRevision) ? after.modelRevision : null, autoUpdate: typeof after.autoUpdate === 'boolean' ? after.autoUpdate : null }
    },
    confusion: {
      before: confusion(pairs.map(pair => ({ ...pair.before, label: pair.label })), threshold),
      after: confusion(pairs.map(pair => ({ ...pair.after, label: pair.label })), threshold)
    },
    pairs, issues: uniqueIssues,
    action: 'REPORT_ONLY', causalAttribution: 'NOT_ESTABLISHED', liveQualification: 'NOTRUN'
  };
}
