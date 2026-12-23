import test from 'node:test';
import assert from 'node:assert/strict';
import {qualifyRecommendation,recommendationDigest,replayDigest,tlsObservation,freshness} from './december23.mjs';
const rule={account:'a',zone:'z',rulesetRevision:'v1',expression:'synthetic predicate',action:'block'};
const replay={digest:recommendationDigest(rule),windowDays:7,complete:true,attackMatches:12,attackTotal:20,benignTotal:100,benignMatches:0,seo:Object.fromEntries(['html','robots','sitemap','canonical','redirect','verifiedBot','assets','checkout'].map(k=>[k,true]))};
const approval={digest:recommendationDigest(rule),replayDigest:replayDigest(replay),approved:true,reviewer:'test',expiresAt:200};
test('explicit approval limited to staging',()=>assert.equal(qualifyRecommendation(rule,replay,approval,100),'APPROVED_FOR_STAGING_ONLY'));
for(const [name,r,p,a,expected] of [
 ['no approval',rule,replay,null,'REVIEW_REQUIRED'],['expired',rule,replay,{...approval,expiresAt:100},'REVIEW_REQUIRED'],
 ['different target',{...rule,zone:'other'},replay,approval,'HOLD'],['changed expression',{...rule,expression:'changed'},replay,approval,'HOLD'],
 ['partial replay',rule,{...replay,complete:false},approval,'HOLD'],['benign hit',rule,{...replay,benignMatches:1},approval,'HOLD'],
 ['SEO fail',rule,{...replay,seo:{...replay.seo,robots:false}},approval,'HOLD'],['replay changed',rule,{...replay,attackMatches:13},approval,'REVIEW_REQUIRED']])
 test(name,()=>assert.equal(qualifyRecommendation(r,p,a,100),expected));
for(const [name,ob,expected] of [
 ['HIT',{edge:'X25519MLKEM768',origin:'',cache:'HIT'},'NO_TLS_FOR_REQUEST'],
 ['origin UNK',{edge:'X25519',origin:'UNK'},'UNKNOWN'],
 ['missing field',{edge:'X25519'},'MISSING'],['unknown enum',{origin:'FUTURE'},'UNRECOGNIZED'],
 ['classical origin',{origin:'P-256'},'CLASSICAL']])
 test(name,()=>assert.equal(tlsObservation(ob).origin,expected));
test('both legs not certificate evidence',()=>assert.deepEqual(tlsObservation({edge:'X25519MLKEM768',origin:'X25519MLKEM768'}),{edge:'HYBRID',origin:'HYBRID',bothHybrid:true,conflict:false,chainVerified:false}));
test('non-tier HIT conflicting origin group',()=>assert.equal(tlsObservation({origin:'X25519',cache:'HIT'}).conflict,true));
const q={start:0,end:100,queriedAt:150,watermark:100,priorWatermark:100,priorCaptureAt:110,scopeMatches:true,partial:false,sampled:false,cursorExhausted:true,expectedIds:['x'],rows:[{id:'x',eventAt:90,firstVisibleAt:120}]};
test('late arrival and lag not population proof',()=>assert.deepEqual(freshness(q),{state:'CONTROL_CORPUS_COMPLETE',missing:[],late:1,lags:[30],populationComplete:false}));
for(const [name,delta] of [['partial',{partial:true}],['missing',{rows:[]}],['old watermark',{watermark:90}],['missing watermark',{watermark:null}],['sampling',{sampled:true}],['cursor',{cursorExhausted:false}],['scope',{scopeMatches:false}]])
 test(name,()=>assert.equal(freshness({...q,...delta}).state,'NOT_ESTABLISHED'));
test('duplicate record invalid',()=>assert.equal(freshness({...q,rows:[...q.rows,...q.rows]}).state,'INVALID'));

test('no prior watermark observation means unknown lateness',()=>assert.equal(freshness({...q,priorWatermark:null}).late,null));
test('ordinary first visibility after window end is not a late revision if already visible at prior capture',()=>assert.equal(freshness({...q,priorCaptureAt:130}).late,0));
test('empty benign corpus cannot qualify rule',()=>assert.equal(qualifyRecommendation(rule,{...replay,benignTotal:0},approval,100),'HOLD'));
