// Local conservative qualification contract; not Cloudflare API response schema.
import { createHash } from 'node:crypto';
const hash = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
export const recommendationDigest = r => hash([r.account,r.zone,r.rulesetRevision,r.expression,r.action]);
export function qualifyRecommendation(r, replay, approval, now) {
  if (![r.account,r.zone,r.rulesetRevision,r.expression,r.action].every(x=>typeof x==='string'&&x.trim())) return 'INVALID';
  if (!replay || replay.digest!==recommendationDigest(r) || replay.complete!==true || replay.windowDays!==7 ||
      !Number.isSafeInteger(replay.attackMatches) || replay.attackMatches<=0 ||
      !Number.isSafeInteger(replay.attackTotal) || replay.attackTotal<replay.attackMatches ||
      !Number.isSafeInteger(replay.benignTotal) || replay.benignTotal<=0 ||
      !Number.isSafeInteger(replay.benignMatches) || replay.benignMatches!==0 ||
      !['html','robots','sitemap','canonical','redirect','verifiedBot','assets','checkout'].every(k=>replay.seo?.[k]===true)) return 'HOLD';
  if (!approval || approval.digest!==recommendationDigest(r) || approval.replayDigest!==hash(replay) ||
      approval.approved!==true || typeof approval.reviewer!=='string' || !approval.reviewer.trim() ||
      !Number.isFinite(now) || !Number.isFinite(approval.expiresAt) || approval.expiresAt<=now) return 'REVIEW_REQUIRED';
  return 'APPROVED_FOR_STAGING_ONLY';
}
export const replayDigest = hash;
function group(value) {
  if (value === undefined || value===null) return 'MISSING';
  if (value==='') return 'NO_TLS_FOR_REQUEST';
  if (value==='UNK') return 'UNKNOWN';
  if (value==='X25519MLKEM768') return 'HYBRID';
  if (['X25519','P-256','P-384'].includes(value)) return 'CLASSICAL';
  return typeof value==='string'?'UNRECOGNIZED':'INVALID';
}
export function tlsObservation({edge,origin,cache,tiered=false}) {
  const edgeGroup=group(edge), originGroup=group(origin);
  const conflict=cache==='HIT' && !tiered && !['NO_TLS_FOR_REQUEST','MISSING'].includes(originGroup);
  return {edge:edgeGroup,origin:originGroup,bothHybrid:!conflict&&edgeGroup==='HYBRID'&&originGroup==='HYBRID',conflict,chainVerified:false};
}
// Epoch milliseconds; watermark is locally established coverage, never a provider percentile.
export function freshness(q) {
  const {start,end,queriedAt,watermark,scopeMatches,partial,sampled,cursorExhausted,expectedIds,rows,priorWatermark,priorCaptureAt}=q;
  if (![start,end,queriedAt].every(Number.isFinite)||start>=end||queriedAt<end||!Array.isArray(rows)||
     !Array.isArray(expectedIds)||new Set(expectedIds).size!==expectedIds.length||!expectedIds.every(x=>typeof x==='string')) return {state:'INVALID'};
  const previousKnown=Number.isFinite(priorWatermark)&&Number.isFinite(priorCaptureAt)&&priorWatermark<=priorCaptureAt&&priorCaptureAt<=queriedAt;
  const seen=new Set(), lags=[]; let late=previousKnown?0:null;
  for (const r of rows) {
    if(typeof r.id!=='string'||seen.has(r.id)||!Number.isFinite(r.eventAt)||!Number.isFinite(r.firstVisibleAt)||
      r.eventAt<start||r.eventAt>=end||r.firstVisibleAt<r.eventAt||r.firstVisibleAt>queriedAt) return {state:'INVALID'};
    seen.add(r.id);lags.push(r.firstVisibleAt-r.eventAt);
    if(previousKnown&&r.eventAt<priorWatermark&&r.firstVisibleAt>priorCaptureAt) late++;
  }
  const missing=expectedIds.filter(id=>!seen.has(id));
  const complete=scopeMatches===true&&partial===false&&sampled===false&&cursorExhausted===true&&
     Number.isFinite(watermark)&&watermark>=end&&watermark<=queriedAt&&missing.length===0&&seen.size===expectedIds.length;
  return {state:complete?'CONTROL_CORPUS_COMPLETE':'NOT_ESTABLISHED',missing,late,lags,populationComplete:false};
}
