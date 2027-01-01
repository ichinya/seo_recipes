// Loopback-only browser regression. Synthetic session and document, no Cloudflare credentials.
import { createHash, randomUUID } from 'node:crypto'
import { createServer } from 'node:http'
import { once } from 'node:events'
import assert from 'node:assert/strict'
import { chromium } from 'playwright-core'
import { createReader } from './artifact-reader.mjs'

const sessionId = randomUUID()
const file = Buffer.from('<b>demo</b>')
const origin = 'https://reader.example'
let reads = 0
const requests = []
const {resource, serve} = createReader({
  origin, namespace:'demo', repo:'sample', ref:'a'.repeat(40), path:'report.html',
  subject:'reader', sha256:createHash('sha256').update(file).digest('hex')
}, async () => {
  reads++
  return file
})
const grant = {subject:'reader', resource, expires:Date.now()+120000}
const viewer = createServer(async (req,res) => {
  res.setHeader('Cache-Control', 'no-store')
  if (req.headers.host !== new URL(local).host) return res.writeHead(403).end()
  if (req.url === '/') {
    res.setHeader('Set-Cookie', `demo=${sessionId}; Path=${resource}; HttpOnly; SameSite=Strict`)
    res.writeHead(200, {'Content-Type':'text/html; charset=utf-8'})
    return res.end(`<!doctype html><meta charset="utf-8"><title>Artifacts</title>
      <h1>Проверка чтения отчёта</h1><p id="result">Загрузка…</p><pre></pre>
      <script type="module">
        const response = await fetch('${resource}')
        document.querySelector('#result').textContent = 'Свой адрес — HTTP ' + response.status
        document.querySelector('pre').textContent = await response.text()
        const frame = document.createElement('iframe')
        frame.src = '${other}/'
        frame.title = 'Запрос с другого порта'
        frame.style = 'border:none;width:100%'
        document.body.append(frame)
      </script>`)
  }
  if (req.url !== resource) return res.writeHead(404).end()
  const session = req.headers.cookie?.split('; ').includes('demo='+sessionId) ? grant : null
  // Map the local listener to the fixed application URL without synthesizing browser headers.
  const headers = new Headers()
  for (const name of ['origin','sec-fetch-site']) {
    if (req.headers[name] !== undefined) headers.set(name,req.headers[name])
  }
  const request = new Request(origin+resource, {method:req.method, headers})
  const response = await serve(request,session,Date.now())
  requests.push({site:headers.get('sec-fetch-site'), hasOrigin:headers.has('origin'),
    session:!!session, status:response.status, reads})
  res.writeHead(response.status,Object.fromEntries(response.headers))
  res.end(Buffer.from(await response.arrayBuffer()))
})
const client = createServer((req,res) => {
  if (req.headers.host !== new URL(other).host || req.url !== '/') return res.writeHead(404).end()
  res.writeHead(200, {'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store'})
  res.end(`<!doctype html><meta charset="utf-8"><body><script type="module">
    try {
      const response = await fetch('${local}${resource}', {credentials:'include'})
      document.body.textContent = 'Другой порт получил HTTP ' + response.status
    } catch {
      document.body.textContent = 'Другой порт — браузер закрыл доступ к ответу'
    }
  </script>`)
})
async function listen(server) {
  server.listen(0,'127.0.0.1')
  await once(server,'listening')
  return 'http://127.0.0.1:'+server.address().port
}
let local, other, browser
try {
  local = await listen(viewer)
  other = await listen(client)
  browser = await chromium.launch()
  const page = await browser.newPage()
  page.setDefaultTimeout(10000)
  await page.goto(local)
  const frame = page.frameLocator('iframe')
  await frame.getByText('Другой порт — браузер закрыл доступ к ответу').waitFor()
  const text = await page.locator('pre').textContent()
  console.log(JSON.stringify({chromium:browser.version(),requests,reads,text}))
  assert.deepEqual(requests, [
    {site:'same-origin',hasOrigin:false,session:true,status:200,reads:1},
    {site:'same-site',hasOrigin:true,session:true,status:403,reads:1}
  ])
  assert.equal(text, file.toString())
  assert.equal(await page.locator('pre b').count(),0)
} finally {
  viewer.close()
  client.close()
  await browser?.close()
}
