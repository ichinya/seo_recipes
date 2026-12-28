import { isDeepStrictEqual } from 'node:util';

const profiles = Object.freeze({
  'stable-control': '3.5.47', 'stable-candidate': '3.5.48',
  rc18: '3.6.0-rc.18', rc19: '3.6.0-rc.19', rc20: '3.6.0-rc.20', rc21: '3.6.0-rc.21',
});

const scenarioFields = Object.freeze({
  'input-before-hydration': { typed_before: 'typed-before', dom_value: 'typed-before', model: 'typed-before', focused: true },
  'unchanged-html': { node_same: true, replacement_mutations: 0 },
  keepalive: { ref_connected: [true, true], refs_per_activation: [1, 1], state_retained: true, pruned_unmounted: true, duplicate_nodes: 0 },
  teleport: { target_count: 1, handler_calls: 1, text: 'teleported fixture' },
  suspense: { loader_resolved: true, mount_count: 1, pending_count: 0, discarded_cleanup_count: 1 },
  'v-show': { hidden_initial: true, display_after_toggle: 'inline-flex', hidden_after_toggle: true },
  'select-rollback': { dom_value: 'a', model: 'a' },
  'custom-element-slot': { slot_text: 'slotted fixture', fallback_text: 'fallback fixture', duplicate_nodes: 0 },
  'keyed-fragment': { order: ['b', 'a'], row_identity_preserved: true, static_identity_preserved: true },
});

export function qualify(evidence) {
  if (!evidence || typeof evidence !== 'object') return 'UNKNOWN';
  if (typeof evidence.profile !== 'string' || !Object.hasOwn(profiles, evidence.profile) ||
      typeof evidence.scenario !== 'string' || !Object.hasOwn(scenarioFields, evidence.scenario)) return 'UNKNOWN';
  const version = profiles[evidence.profile];
  if (['vapor', 'vapor-to-vdom', 'vdom-to-vapor'].includes(evidence.mode) && evidence.profile.startsWith('stable-')) return 'N/A';
  if (evidence.executed !== true) return 'NOTRUN';
  if (!['vdom', 'vapor', 'vapor-to-vdom', 'vdom-to-vapor'].includes(evidence.mode)) return 'UNKNOWN';
  if (!['development', 'production'].includes(evidence.build) || !evidence.browser || !evidence.lockfile_id) return 'UNKNOWN';
  if (typeof evidence.route !== 'string' || !/^https?:\/\//.test(evidence.route)) return 'UNKNOWN';
  if (!evidence.packages) return 'UNKNOWN';
  for (const name of ['vue', '@vue/compiler-sfc', '@vue/server-renderer']) {
    if (!evidence.packages[name]) return 'UNKNOWN';
    if (evidence.packages[name] !== version) return 'INVALID_PROFILE';
  }
  if (evidence.hydrated !== true || !Array.isArray(evidence.errors)) return 'UNKNOWN';
  if (evidence.errors.length) return 'FAIL';
  const requiredSeo = ['status', 'title', 'description', 'canonical', 'canonical_count', 'robots', 'h1', 'text', 'links', 'duplicate_ids'];
  if (!evidence.before || !evidence.after) return 'UNKNOWN';
  for (const key of requiredSeo) {
    if (!(key in evidence.before) || !(key in evidence.after)) return 'UNKNOWN';
    if (!isDeepStrictEqual(evidence.before[key], evidence.after[key])) return 'FAIL';
  }
  const before = evidence.before;
  if (before.status !== 200 || before.title !== 'SSR fixture' || before.description !== 'Fixture description' ||
      before.canonical !== evidence.route || before.canonical_count !== 1 || before.robots !== 'index,follow' ||
      !isDeepStrictEqual(before.h1, ['Fixture heading']) || before.text !== 'Searchable fixture' ||
      !Array.isArray(before.links) || !before.links.includes('/about') || !isDeepStrictEqual(before.duplicate_ids, [])) return 'FAIL';
  if (!evidence.observation) return 'UNKNOWN';
  for (const [key, expected] of Object.entries(scenarioFields[evidence.scenario])) {
    if (!(key in evidence.observation)) return 'UNKNOWN';
    if (!isDeepStrictEqual(evidence.observation[key], expected)) return 'FAIL';
  }
  return 'PASS';
}
