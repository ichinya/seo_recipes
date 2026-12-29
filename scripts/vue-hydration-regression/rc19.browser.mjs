// Copy beside the pinned package.json in a disposable npm project.
import { chromium } from 'playwright-core'
import { createRequire } from 'node:module'
import { readFileSync } from 'node:fs'
import { h } from 'vue'
import { renderToString } from '@vue/server-renderer'
import { compileScript, parse } from '@vue/compiler-sfc'
import assert from 'node:assert/strict'
const require = createRequire(import.meta.url)
const version = require('vue/package.json').version
for (const name of ['@vue/compiler-sfc','@vue/server-renderer'])
  assert.equal(require(name + '/package.json').version, version)
const browser = await chromium.launch({executablePath:process.env.CHROMIUM})
const rows = []
const html = await renderToString(h('main', [
  h('input', {id:'field',value:'initial'}),
  h('section', {innerHTML:'<b>item</b>'}),
  h('output','initial')
]))
const head = '<title>Fixture</title><link rel="canonical" href="https://fixture.test/">'
const origin = 'https://fixture.test/'
const serverPage = '<!doctype html><head>'+head+'</head><body><div id="app">'+html+'</div>'
async function visit(files, js=true) {
  const page = await browser.newPage({javaScriptEnabled: js})
  await page.route('**/*', route => {
    const url = new URL(route.request().url())
    const body = files[url.pathname]
    if (url.origin !== 'https://fixture.test' || body === undefined) return route.abort()
    return route.fulfill({body,contentType:url.pathname==='/'?'text/html':'text/javascript'})
  })
  return page
}
try {
  const plain = await visit({'/':serverPage},false)
  await plain.goto(origin)
  assert.equal(await plain.locator('section b').textContent(),'item')
  await plain.close()
  for (const prod of [false,true]) {
    const vapor = version.includes('rc.')
    const suffix = (prod?'.prod':'') + '.js'
    const runtime = readFileSync(require.resolve('vue/dist/vue.runtime' +
      (vapor?'-with-vapor':'')+'.esm-browser'+suffix))
    const sfc = '<script setup'+(vapor?' vapor':'')+'>import { ref } from "vue";' +
      'const value=ref("initial"); const markup=ref("<b>item</b>")</script>'+
      '<template><main><input id="field" v-model="value"><section v-html="markup"></section>'+
      '<output>{{value}}</output></main></template>'
    const code = compileScript(parse(sfc).descriptor,{id:'rc19',inlineTemplate:true,isProd:prod}).content
    if(vapor) assert.match(code,/__vapor/)
    const page = await visit({
      '/':serverPage+'<script type="importmap">{"imports":{"vue":"/vue.js"}}</script>',
      '/vue.js':runtime,'/fixture.js':code
    })
    const errors = []
    page.on('console', m=> {if(['error','warning'].includes(m.type())) errors.push(m.text())})
    page.on('pageerror', e=>errors.push(e.message))
    await page.goto(origin)
    await page.locator('#field').fill('typed')
    const result = await page.evaluate(async vapor=>{
      const original=document.querySelector('section b'), field=document.querySelector('#field')
      const v=await import('/vue.js')
      const component=(await import('/fixture.js')).default
      const app=(vapor?v.createVaporSSRApp:v.createSSRApp)(component)
      app.mount('#app')
      await v.nextTick()
      const hydration={value:document.querySelector('#field').value,
        model:document.querySelector('output').textContent,focus:document.activeElement===field,
        same:original===document.querySelector('section b'),
        canonical:document.querySelector('link[rel=canonical]').href,unique:document.querySelectorAll('#field').length}
      const {h,ref,KeepAlive,onMounted,onUnmounted,nextTick,onActivated,onDeactivated}=v
      const log=[], key=ref('A')
      const item={setup(){
        const name=key.value
        const seen=node=>log.push([name,node?'ref':'clear',node?.isConnected??null])
        for (const [hook,tag] of [[onMounted,'mount'],[onUnmounted,'unmount'],[onActivated,'active'],[onDeactivated,'inactive']])
          hook(()=>log.push([name,tag]))
        return ()=>h('p',{ref:seen},name)
      }}
      const root=document.body.appendChild(document.createElement('div'))
      const cache=v.createApp({render:()=>h(KeepAlive,{max:2},{default:()=>h(item,{key:key.value})})})
      cache.mount(root)
      const first=root.firstChild
      for(const name of ['B','A']) {key.value=name;await nextTick()}
      const restored=first===root.firstChild
      for(const name of ['C','B','A']) {key.value=name;await nextTick()}
      const pruned=first!==root.firstChild && root.textContent==='A'
      cache.unmount()
      // Resolve an async branch only after the parent has discarded it.
      let finish,disposed=false,late=false
      const child={async setup(){
        v.onScopeDispose(()=>{disposed=true})
        v.onMounted(()=>{late=true})
        await new Promise(resolve=>{finish=resolve})
        return ()=>h('b','late')
      }}
      const show=ref(true)
      const suspense=v.createApp({render:()=>show.value?h(v.Suspense,{timeout:0},
        {default:()=>h(child),fallback:()=>h('i','waiting')}):h('b','done')})
      suspense.mount(root)
      const waiting=root.textContent==='waiting'
      show.value=false
      await nextTick()
      finish()
      await new Promise(resolve=>setTimeout(resolve,10))
      const cleanup=waiting && disposed && !late && root.textContent==='done'
      suspense.unmount()
      return {hydration,restored,pruned,log,cleanup}
    },vapor)
    const f=result.hydration
    const order=result.log.filter(x=>x[1]==='mount').map(x=>x[0]).join('')
    rows.push({version,prod,vapor,chromium:browser.version(),...result,errors,
      input:f.value==='typed' && f.model==='typed' && f.focus,
      identity:f.same, seo:f.unique===1 && f.canonical===origin,
      lifecycle:result.restored && result.pruned && order==='ABCBA' &&
        result.log.filter(x=>x[1]==='unmount').length===5 &&
        result.log.filter(x=>x[1]==='ref').every(x=>x[2])})
    await page.close()
  }
  console.log(JSON.stringify(rows,null,2))
} finally { await browser.close() }
