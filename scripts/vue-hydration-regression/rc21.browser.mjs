// Run in a disposable npm directory. All browser responses come from local files.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { chromium } from 'playwright-core'
import { compileScript, parse } from '@vue/compiler-sfc'
import { h } from 'vue'
import { renderToString } from '@vue/server-renderer'

const require = createRequire(import.meta.url)
for (const pkg of ['vue', '@vue/compiler-sfc', '@vue/server-renderer', '@vue/compiler-vapor']) {
  assert.equal(require(pkg + '/package.json').version, '3.6.0-rc.21')
}
const cases = [
  {
    name: 'select with v-bind uses the second value during hydration',
    setup: 'const attrs = {value:"b"}',
    template: '<select v-bind="attrs"><option value="a">A</option><option value="b">B</option></select>',
    ssr: h('select', {value:'b'}, [h('option',{value:'a'},'A'),h('option',{value:'b'},'B')]),
    async check(page) {
      assert.equal(await page.locator('select').inputValue(), 'b')
      assert.equal(await page.evaluate(() => window.original === document.querySelector('select')), true)
    }
  },
  {
    name: 'keyed v-for retains row identity and updates selector bindings',
    setup: `import { ref } from 'vue'
      const rows = ref(['a','b'])
      const active = ref('a')
      window.flip = () => { rows.value.reverse(); active.value = 'b' }`,
    template: '<ul><li v-for="row in rows" :key="row" :class="{active:row===active}" :data-key="row">{{ row }}</li></ul>',
    ssr: h('ul', [h(require('vue').Fragment, ['a','b'].map(row =>
      h('li', {class:row==='a'?'active':'','data-key':row}, row)))]),
    async check(page) {
      assert.deepEqual(await page.locator('li').allTextContents(), ['a','b'])
      assert.equal(await page.locator('li.active').textContent(), 'a')
      await page.evaluate(() => { window.first = document.querySelector('li'); window.flip() })
      assert.deepEqual(await page.locator('li').allTextContents(), ['b','a'])
      assert.equal(await page.locator('li.active').getAttribute('data-key'), 'b')
      assert.equal(await page.evaluate(() => window.first === document.querySelector('li:last-child')), true)
    }
  }
]
for (const build of ['development','production']) {
  for (const fixture of cases) test(build + ' ' + fixture.name, {timeout:20000}, async t => {
    const browser = await chromium.launch({executablePath:process.env.CHROMIUM || '/usr/bin/chromium'})
    t.after(() => browser.close())
    const page = await browser.newPage()
    const errors = []
    page.on('pageerror', e => errors.push(e.message))
    page.on('console', m => { if (['error','warning'].includes(m.type())) errors.push(m.text()) })
    const prod = build === 'production'
    const runtime = readFileSync(require.resolve('vue/dist/vue.runtime-with-vapor.esm-browser' +
      (prod ? '.prod' : '') + '.js'))
    const sfc = parse('<script setup vapor>' + fixture.setup + '</script><template>' +
      fixture.template + '</template>').descriptor
    const code = compileScript(sfc, {id:'rc21',inlineTemplate:true,isProd:prod}).content
    assert.match(code, /__vapor/)
    const html = await renderToString(fixture.ssr)
    const files = {
      '/': '<!doctype html><div id="app">' + html + '</div>' +
        '<script type="importmap">{"imports":{"vue":"/vue.js"}}</script>' +
        '<script type="module">import {createVaporSSRApp} from "vue"; import App from "/app.js";' +
        'window.original=document.querySelector("#app").firstChild;createVaporSSRApp(App).mount("#app");window.ready=true</script>',
      '/vue.js':runtime, '/app.js':code
    }
    await page.route('**/*', route => {
      const url = new URL(route.request().url())
      if (url.origin !== 'http://127.0.0.1' || !Object.hasOwn(files,url.pathname)) return route.abort()
      return route.fulfill({body:files[url.pathname],contentType:url.pathname==='/'?'text/html':'text/javascript'})
    })
    await page.goto('http://127.0.0.1/')
    assert.deepEqual(errors, [])
    assert.equal(await page.evaluate(() => window.ready), true)
    await fixture.check(page)
    assert.deepEqual(errors, [])
  })
}
