// Copy next to playwright-core. Pass the VuePress output directory as argv[2].
import { chromium } from 'playwright-core'
import { readFile } from 'node:fs/promises'
import path from 'node:path'
import assert from 'node:assert/strict'

const root = path.resolve(process.argv[2])
const origin = 'https://local.test'
const browser = await chromium.launch({executablePath:process.env.CHROMIUM})
const errors = []
const scenarios = []
try {
  const page = await browser.newPage({serviceWorkers:'block'})
  page.on('pageerror', e => errors.push(e.message))
  await page.route('**/*', async route => {
    const url = new URL(route.request().url())
    const file = path.resolve(root, '.' + decodeURIComponent(url.pathname))
    if (url.origin !== origin || !file.startsWith(root + path.sep)) return route.abort()
    try {
      await route.fulfill({ path: file })
    } catch {
      await route.abort()
    }
  })
  const relative = '/hosting/providers/compare.html'
  const html = await readFile(root + relative, 'utf8')
  assert.match(html, /history-compare/)
  await page.goto(origin + relative, {waitUntil:'networkidle'})
  const table = page.locator('.history-compare')
  const rows = table.locator('tbody tr')
  const selects = table.locator('select')
  const numbers = table.locator('input[type=number]')
  const reset = () => table.getByRole('button',{name:'Сбросить'}).click()
  async function check(name, wanted) {
    await page.waitForFunction(count =>
      document.querySelectorAll('.history-compare tbody tr').length === count,
      wanted.length, {timeout:4000})
    const actual = await rows.locator('th a').allTextContents()
    assert.deepEqual(actual, wanted)
    scenarios.push({name, actual})
  }
  const all = ['Selectel','Beget','FirstVDS','Fornex','HSVDS']
  await check('initial',all)
  const locations = selects.nth(1)
  assert.deepEqual(await locations.locator('option').allTextContents(), ['Все','Москва','Швеция'])
  await locations.selectOption({label:'Швеция'})
  await check('sweden',['Fornex'])
  assert.equal(await rows.locator('td').first().textContent(), 'VPS · Швеция')
  await locations.selectOption({label:'Москва'})
  await check('location',['Selectel','HSVDS'])
  await numbers.nth(0).fill('2')
  await check('cpu+location',['HSVDS'])
  await reset()
  await numbers.nth(1).fill('4')
  await check('ram',['FirstVDS','HSVDS'])
  await numbers.nth(2).fill('60')
  await check('disk',['FirstVDS'])
  await numbers.nth(3).fill('500')
  await check('empty',[])
  await reset()
  await numbers.nth(3).fill('429')
  await check('budget',['Selectel','Fornex'])
  await reset()
  await table.getByRole('checkbox').uncheck()
  await check('complete',['Selectel','Fornex'])
  await reset()
  await selects.first().selectOption({label:'VPS'})
  await check('type',['Beget','Fornex'])
  await selects.nth(2).selectOption({label:'1 Гбит/с'})
  await check('channel',['Beget'])
  await reset()
  await check('reset',all)
  for (const href of await rows.locator('th a').evaluateAll(nodes=>nodes.map(a=>a.href))) {
    assert.equal(new URL(href).origin,origin)
    await readFile(root+new URL(href).pathname)
  }
  assert.deepEqual(errors,[])
  console.log(JSON.stringify({version:browser.version(), scenarios,errors}))
} finally {
  await browser.close()
}
