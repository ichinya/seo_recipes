import test from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { isDeepStrictEqual as equal } from 'node:util'

const digest = body => 'sha256-' + createHash('sha256').update(body).digest('base64')
const seo = { status:200, canonical:'/guide', title:'Guide', robots:'index', links:['/a'] }
const fixture = {
  ssr:[{nonce:'first', tag:'first'}, {nonce:'second', tag:'second'}],
  cached:{body:'/* demo */', hash:digest('/* demo */')},
  views:[['accepted','/guide'],['accepted','/a']],
  islands:{get:200, post:405, ssrText:'Guide', hydratedText:'Guide', boundaries:true},
  builds:[{nitro:2, seo},{nitro:3, seo}]
}
function qualify(x) {
  return x.ssr.length === 2 && x.ssr.every(r => typeof r.nonce === 'string' && r.nonce && r.nonce === r.tag)
    && x.ssr[0].nonce !== x.ssr[1].nonce && x.cached.hash === digest(x.cached.body)
    && equal(x.views, [['accepted','/guide'],['accepted','/a']])
    && x.islands.get === 200 && x.islands.post === 405 && x.islands.boundaries === true
    && x.islands.ssrText === 'Guide' && x.islands.hydratedText === 'Guide'
    && equal(x.builds.map(b=>b.nitro),[2,3]) && x.builds.every(b=>equal(b.seo,seo))
}
test('complete paired observations',()=>assert.equal(qualify(fixture),true))
for (const [name,mutate] of Object.entries({
  reuse:x=>{x.ssr[1]=x.ssr[0]}, mismatch:x=>{x.ssr[0].tag='other'},
  minified:x=>{x.cached.body+=' '}, duplicate:x=>x.views.push(x.views[0]),
  denied:x=>{x.views[0][0]='denied'}, missing:x=>x.views.pop(),
  post:x=>{x.islands.post=200}, stripped:x=>{x.islands.boundaries=false},
  empty:x=>{x.islands.ssrText=''}, noNitro3:x=>x.builds.pop(),
  canonical:x=>{x.builds[1].seo={...seo,canonical:'/wrong'}}
})) test(name,()=>{const x=structuredClone(fixture); mutate(x); assert.equal(qualify(x),false)})
