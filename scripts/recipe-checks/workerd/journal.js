import { DurableObject } from 'cloudflare:workers'

export class Journal extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env)
    this.sql = ctx.storage.sql
    this.sql.exec('CREATE TABLE IF NOT EXISTS receipts(seq INTEGER PRIMARY KEY, event TEXT UNIQUE)')
  }
  record(key) {
    this.sql.exec('INSERT OR IGNORE INTO receipts(event) VALUES (?)', key)
    return this.sql.exec('SELECT seq FROM receipts WHERE event=?', key).one().seq
  }
  list() {
    return this.sql.exec('SELECT * FROM receipts ORDER BY seq').toArray()
  }
  executor() {
    return this.env.LAB_NODE ?? null
  }
}

export default {
  async fetch(request, env) {
    const path = new URL(request.url).pathname
    const db = env.JOURNAL.getByName('fixture')
    if (request.method === 'GET' && path === '/executor') return Response.json(await db.executor())
    if (request.method === 'GET' && path === '/receipts') return Response.json(await db.list())
    if (request.method === 'POST' && /^\/event\/[a-z0-9-]{1,32}$/.test(path)) {
      return Response.json(await db.record(path.slice(7)))
    }
    return new Response(null, {status:404})
  },
  async test(controller, env) {
    const db = env.JOURNAL.getByName('self-check')
    const first = await db.record('first')
    const again = await db.record('first')
    const second = await db.record('second')
    const items = await db.list()
    if (first !== 1 || again !== first || second !== 2 || items.length !== 2) {
      throw new Error('receipt mismatch')
    }
  }
}
