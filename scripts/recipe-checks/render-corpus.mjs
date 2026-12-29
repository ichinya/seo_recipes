// Render only the fixed synthetic corpus. The browser has no network access.
import { readFile, mkdir, writeFile } from 'node:fs/promises'
import path from 'node:path'
import { createHash } from 'node:crypto'
import assert from 'node:assert/strict'
import { chromium } from 'playwright-core'

const corpus = JSON.parse(await readFile(process.argv[2], 'utf8')).corpus
const dir = process.argv[3]
await mkdir(dir, {recursive:true})
const hash = data => createHash('sha256').update(data).digest('hex')
const browser = await chromium.launch({executablePath:process.env.CHROMIUM})
const manifest = []
try {
  const page = await browser.newPage({viewport:{width:1280, height:720}, serviceWorkers:'block'})
  await page.route('**/*', route => route.abort())
  for (const row of corpus) {
    assert.match(row.page, /^p\d+-\d+$/)
    await page.setContent('<!doctype html><meta charset="utf-8"><h1></h1><p></p><main></main>')
    const info = await page.evaluate(async r => {
      const title = 'Fixture ' + r.page
      document.querySelector('h1').textContent = title
      document.querySelector('p').textContent = r.dom
      const ld = document.createElement('script')
      ld.type = 'application/ld+json'
      ld.textContent = JSON.stringify({'@type':'Product', name:title, color:r.json_ld})
      document.head.append(ld)
      if (!r.image) return {state:'missing'}
      const canvas = document.createElement('canvas')
      canvas.width = canvas.height = 96
      const context = canvas.getContext('2d')
      context.fillStyle = ({blue:'blue',red:'red',default:'gray'})[r.image] || 'white'
      context.fillRect(0,0,96,96)
      const image = new Image()
      image.alt = r.alt
      const src = canvas.toDataURL()
      document.querySelector('main').append(image)
      if (r.image === 'lazy') {
        image.dataset.src = src
        return {state:'deferred'}
      }
      image.src = r.image === 'broken' ? 'data:image/png;base64,QQ==' : src
      try { await image.decode() } catch { return {state:'broken'} }
      return {state:'loaded', width:image.naturalWidth, alt:image.alt}
    }, row)
    const expected = ({broken:'broken', lazy:'deferred'})[row.image] || (row.image ? 'loaded':'missing')
    assert.equal(info.state, expected)
    const dom = await page.content()
    const png = await page.screenshot()
    await writeFile(path.join(dir,row.page+'.html'),dom)
    await writeFile(path.join(dir,row.page+'.png'),png)
    manifest.push({...row,info,snapshot:hash(dom),screenshot:hash(png)})
  }
  assert.equal(manifest.length,120)
  const control = new Set(manifest.filter(r=>r.split==='control').map(r=>r.screenshot))
  assert.ok(manifest.every(r=>r.split==='control' || !control.has(r.screenshot)))
  await writeFile(path.join(dir,'manifest.json'), JSON.stringify(manifest,null,2))
  console.log(JSON.stringify({version:browser.version(), cases:manifest.length,
    loaded:manifest.filter(r=>r.info.state==='loaded').length, crossSplitScreenshotDuplicates:0}))
} finally {
  await browser.close()
}
