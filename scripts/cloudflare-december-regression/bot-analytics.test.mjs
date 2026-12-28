import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { PRECURSOR_OUTCOMES, analyzePrecursor, describeBotObservation, compareBotSnapshots } from './bot-analytics.mjs';

const fixture = JSON.parse(readFileSync(new URL('./bot-analytics-2026-12-20.json', import.meta.url), 'utf8'));
globalThis.fetch = () => { throw new Error('Network forbidden in local analytics'); };
const precursor = change => { const input = structuredClone(fixture.precursor); change?.(input); return analyzePrecursor(input); };
const drift = change => { const input = structuredClone(fixture); change?.(input); return compareBotSnapshots(input.before, input.after, input.threshold); };

test('all four outcomes have separate request denominators', () => {
  const report = precursor();
  assert.deepEqual(PRECURSOR_OUTCOMES, ['Passed', 'Failed', 'Bypassed', 'Suppressed']);
  assert.deepEqual(report.denominators, { shown: 15, notShown: 25, allFourOutcomes: 40 });
  assert.equal(report.rates.passedAmongShown.value, 0.8);
  assert.equal(report.rates.shownAmongFourOutcomes.value, 0.375);
  assert.equal(report.action, 'REPORT_ONLY');
});
test('Bypassed and Suppressed do not enter pass-rate denominator', () => {
  const report = precursor(input => { input.counts.Bypassed = 0; input.counts.Suppressed = 100; });
  assert.equal(report.rates.passedAmongShown.value, 0.8);
  assert.equal(report.denominators.allFourOutcomes, 115);
  assert.equal(Object.hasOwn(report, 'verifiedHumans'), false);
});
test('known zero counts keep a zero denominator and undefined rate', () => {
  const report = precursor(input => { input.counts = Object.fromEntries(PRECURSOR_OUTCOMES.map(key => [key, 0])); });
  assert.equal(report.state, 'COMPLETE_REQUEST_SNAPSHOT');
  assert.equal(report.rates.passedAmongShown.denominator, 0);
  assert.equal(report.rates.passedAmongShown.value, null);
  assert.equal(report.rates.passedAmongShown.reason, 'zero_denominator');
});
for (const outcome of PRECURSOR_OUTCOMES) test(`missing ${outcome} is unknown, never zero`, () => {
  const report = precursor(input => { delete input.counts[outcome]; });
  assert.equal(report.counts[outcome], null);
  assert.equal(report.denominators.allFourOutcomes, null);
  assert.equal(report.rates.passedAmongShown.value, null);
  assert.equal(report.state, 'UNKNOWN');
});
for (const [label, value] of [['string', '12'], ['negative', -1], ['fraction', 1.5], ['boolean', true], ['null', null]]) test(`count rejects ${label} without coercion`, () => {
  const report = precursor(input => { input.counts.Passed = value; });
  assert.equal(report.counts.Passed, null);
});
test('overflow is unknown instead of an imprecise denominator', () => {
  const report = precursor(input => { input.counts.Passed = Number.MAX_SAFE_INTEGER; });
  assert.equal(report.denominators.allFourOutcomes, null);
  assert.ok(report.issues.includes('count_sum_overflow'));
});
test('top-path rows cannot stand in for all-zone rates', () => {
  const report = precursor(input => { input.view = 'filtered_paths'; });
  assert.equal(report.rates.shownAmongFourOutcomes.value, null);
  assert.ok(report.issues.includes('filtered_paths_not_zone_total'));
});
test('other dashboard charts are not summed again', () => {
  assert.deepEqual(precursor(input => { input.topPaths = [{ Passed: 12, Failed: 3 }]; }), precursor());
});
for (const [name, change] of [
  ['expired history', input => { input.window.start = '2026-12-12T00:00:00Z'; }],
  ['future end', input => { input.window.end = '2026-12-21T00:00:00Z'; }],
  ['zero duration', input => { input.window.start = input.window.end; }],
  ['no timezone offset', input => { input.window.start = '2026-12-19T00:00:00'; }],
]) test(`seven-day evidence window rejects ${name}`, () => {
  const report = precursor(change);
  assert.ok(report.issues.includes('window_outside_known_seven_day_retention'));
  assert.equal(report.rates.passedAmongShown.value, null);
});
test('seven-day boundary itself is valid', () => {
  assert.equal(precursor(input => { input.window.start = '2026-12-13T00:00:00Z'; }).state, 'COMPLETE_REQUEST_SNAPSHOT');
});
for (const [name, change] of [
  ['unique sessions', input => { input.population = 'sessions'; }],
  ['incomplete export', input => { input.completePopulation = false; }],
  ['unknown policy revision', input => { delete input.policy.revision; }],
  ['unknown interstitial setting', input => { delete input.policy.showInterstitial; }],
  ['unknown filter', input => { delete input.filterRevision; }],
]) test(`unknown request basis: ${name}`, () => assert.equal(precursor(change).state, 'UNKNOWN'));

test('score zero, absent score and valid score are distinct', () => {
  assert.equal(describeBotObservation({ score: 0 }).scoreState, 'NOT_COMPUTED');
  assert.equal(describeBotObservation({}).scoreState, 'UNKNOWN');
  assert.equal(describeBotObservation({ score: 1 }).scoreState, 'SCORED');
  assert.equal(describeBotObservation({ score: 99 }).scoreState, 'SCORED');
});
for (const score of [null, '1', -1, 100, 1.5]) test(`invalid score ${JSON.stringify(score)} stays unknown`, () => {
  assert.equal(describeBotObservation({ score }).score, null);
});
test('active Behavioral Analysis cannot identify retired legacy AD', () => {
  const report = describeBotObservation({ score: 1, scoreSource: 'Behavioral Analysis' });
  assert.equal(report.source, 'Behavioral Analysis');
  assert.equal(report.legacyAnomalyDetection, 'NOT_INFERRED');
});
test('Heuristics can remain score one after retirement', () => {
  const report = describeBotObservation({ score: 1, scoreSource: 'Heuristics' });
  assert.equal(report.scoreState, 'SCORED');
  assert.equal(report.source, 'Heuristics');
});
test('verified identity is independent from score and User-Agent', () => {
  assert.equal(describeBotObservation({ score: 99, userAgent: 'Googlebot' }).verifiedBot, null);
  assert.equal(describeBotObservation({ score: 1, verifiedBot: true }).verifiedBot, true);
  assert.equal(describeBotObservation({ score: 99, verifiedBot: false }).verifiedBot, false);
  assert.equal(describeBotObservation({ score: 99 }).identityFromScore, 'NOT_INFERRED');
});
test('unrecognized source is retained as unknown, not mapped to ML', () => {
  assert.equal(describeBotObservation({ score: 50, scoreSource: 'future-source' }).source, 'UNKNOWN');
});
test('fixed corpus produces paired shifts and excludes unscored from confusion', () => {
  const report = drift();
  assert.equal(report.state, 'COMPARABLE_LABELED_CORPUS');
  assert.deepEqual(report.crossings, { ENTER_MATCH: 0, LEAVE_MATCH: 2, NONE: 3, UNKNOWN: 1 });
  assert.deepEqual(report.confusion.before, { labelledScored: 5, truePositive: 3, falsePositive: 2, trueNegative: 0, falseNegative: 0, excluded: 1 });
  assert.deepEqual(report.confusion.after, { labelledScored: 5, truePositive: 2, falsePositive: 1, trueNegative: 1, falseNegative: 1, excluded: 1 });
  assert.equal(report.pairs[0].scoreDelta, 64);
  assert.equal(report.action, 'REPORT_ONLY');
  assert.equal(report.causalAttribution, 'NOT_ESTABLISHED');
  assert.equal(report.liveQualification, 'NOTRUN');
});
test('local threshold is strict less-than and is not an observed block', () => {
  const report = drift(input => { input.after.records[0].score = 30; delete input.after.records[0].observedAction; });
  assert.equal(report.pairs[0].localThresholdCrossing, 'LEAVE_MATCH');
  assert.equal(report.pairs[0].observedActionChanged, null);
  assert.equal(report.threshold.productionRecommendation, false);
});
for (const value of [0, 101, 2.5, '30']) test(`invalid analysis threshold ${value}`, () => {
  assert.throws(() => compareBotSnapshots(fixture.before, fixture.after, value));
});
test('missing model version is unknown, not a fictional provider field', () => {
  const report = drift(input => { delete input.after.modelRevision; });
  assert.equal(report.state, 'INCOMPLETE_COMPARISON');
  assert.equal(report.modelContext.after.revision, null);
  assert.ok(report.issues.includes('after_model_revision_unknown'));
});
for (const name of ['zoneRef', 'corpusRevision', 'filterRevision', 'wafPolicyRevision']) test(`changed ${name} blocks comparable-corpus claim`, () => {
  assert.equal(drift(input => { input.after[name] = 'different'; }).state, 'INCOMPLETE_COMPARISON');
});
for (const timestamp of ['2026-12-16T10:00:00Z', '2026-12-17T10:00:00Z']) test(`reversed or simultaneous comparison ${timestamp}`, () => {
  const report = drift(input => { input.after.observedAt = timestamp; });
  assert.equal(report.state, 'INCOMPLETE_COMPARISON');
  assert.ok(report.issues.includes('comparison_time_order_unknown_or_invalid'));
});
test('all unknown labels cannot produce comparable labelled corpus', () => {
  const report = drift(input => {
    for (const side of ['before', 'after']) for (const record of input[side].records) delete record.label;
  });
  assert.equal(report.state, 'INCOMPLETE_COMPARISON');
  assert.equal(report.confusion.before.labelledScored, 0);
  assert.ok(report.issues.includes('ground_truth_unknown'));
});
test('changed ground truth excluded from both confusion matrices', () => {
  const report = drift(input => { input.after.records[0].label = 'abusive'; });
  assert.ok(report.issues.includes('ground_truth_changed'));
  assert.equal(report.confusion.before.excluded, 2);
  assert.equal(report.confusion.after.excluded, 2);
});
test('duplicates cannot inflate population or paired count', () => {
  const report = drift(input => { input.after.records.push(input.after.records[0]); });
  assert.ok(report.issues.includes('after_duplicate_request_key'));
  assert.equal(report.comparedPairs, 6);
});
test('missing pair preserves incompleteness and counts only paired evidence', () => {
  const report = drift(input => { input.after.records.pop(); });
  assert.ok(report.issues.includes('unpaired_corpus'));
  assert.equal(report.comparedPairs, 5);
  assert.equal(report.distinctCorpusKeys, 6);
});
test('empty corpus cannot pass comparison', () => {
  const report = drift(input => { input.before.records = []; input.after.records = []; });
  assert.equal(report.state, 'INCOMPLETE_COMPARISON');
  assert.ok(report.issues.includes('empty_corpus'));
});
test('invalid request identifiers are omitted without leaking raw values', () => {
  const report = drift(input => { input.after.records[0].requestKey = 'https://private.example/?key=DO_NOT_COPY'; });
  assert.ok(report.issues.includes('after_invalid_request_key'));
  assert.ok(!JSON.stringify(report).includes('DO_NOT_COPY'));
});
test('snapshot readers never mutate inputs or call the network', () => {
  const original = JSON.stringify(fixture);
  analyzePrecursor(fixture.precursor);
  compareBotSnapshots(fixture.before, fixture.after, fixture.threshold);
  assert.equal(JSON.stringify(fixture), original);
});
test('missing snapshot produces unknown evidence instead of a pass', () => {
  assert.equal(analyzePrecursor(null).state, 'UNKNOWN');
  assert.equal(describeBotObservation(null).scoreState, 'UNKNOWN');
  assert.equal(compareBotSnapshots(null, null).state, 'INCOMPLETE_COMPARISON');
});
