import test from 'node:test'
import assert from 'node:assert/strict'
import http2 from 'node:http2'
import { once } from 'node:events'
import { frame, decoder, regional522 } from './grpc.mjs'

// A protobuf field 1 (varint) with a single-byte value.
const msg = n => frame(Buffer.from([8,n]))
const trailer = s => frame(Buffer.from('grpc-status: ' + s + '\r\n'), 128)

test('binary gRPC-Web tolerates byte splits including the trailer', () => {
  const d = decoder(true)
  const data = Buffer.concat([msg(1), msg(2), trailer(0)])
  const rows = [...data].flatMap(b => d.push(Buffer.from([b])))
  assert.deepEqual(rows.map(x=>[...x]), [[8,1],[8,2]])
  assert.equal(d.finish(200),'OK')
})
for (const [name,bytes,expected] of [
  ['nonzero status with HTTP 200',trailer(14),'RPC_ERROR'],
  ['missing final status',msg(1),'UNKNOWN']
]) test(name,()=>{const d=decoder(true); d.push(bytes); assert.equal(d.finish(200),expected)})
for (const [name,data] of [
  ['truncated',msg(1).subarray(0,6)], ['after final',Buffer.concat([trailer(0),msg(1)])],
  ['unsupported compression',frame(Buffer.alloc(0),1)], ['bad status',trailer('x')],
  ['oversize',Buffer.from([0,0,1,0,1])],
  ['duplicate status',trailer('0\r\ngrpc-status: 0')]
]) test(name,()=>assert.throws(()=>{const d=decoder(true); d.push(data); d.finish(200)}))
test('native body cannot contain Web trailer',()=>assert.throws(()=>decoder().push(trailer(0))))
test('522 stays an HTTP error',()=>assert.equal(decoder().finish(522,'0'),'HTTP_ERROR'))

for (const mode of ['unary','server','client','bidi']) {
  test('loopback h2c ' + mode, {timeout:5000}, async t => {
    const server = http2.createServer()
    const sessions = new Set()
    server.on('session', s=>sessions.add(s))
    t.after(()=>{for (const s of sessions) s.destroy(); server.close()})
    server.on('stream', (stream,headers) => {
      assert.equal(headers[':method'],'POST')
      assert.equal(headers.te,'trailers')
      assert.equal(headers['content-type'],'application/grpc')
      const d = decoder()
      let sum = 0
      stream.respond({':status':200,'content-type':'application/grpc'}, {waitForTrailers:true})
      stream.on('wantTrailers',()=>stream.sendTrailers({'grpc-status':'0'}))
      stream.on('data', chunk => {
        for (const payload of d.push(chunk)) {
          sum += payload[1]
          if (mode !== 'client') stream.write(frame(payload))
          if (mode === 'server') stream.write(msg(2))
        }
      })
      stream.on('end',()=>{
        d.finish(200)
        if (mode === 'client') stream.write(msg(sum))
        stream.end()
      })
    })
    server.listen(0,'127.0.0.1')
    await once(server,'listening')
    const client = http2.connect('http://127.0.0.1:' + server.address().port)
    t.after(()=>client.destroy())
    const request = client.request({':method':'POST',':path':'/demo.Echo/'+mode,te:'trailers','content-type':'application/grpc'})
    const response = decoder()
    const received = []
    let status, code, signal
    const first = new Promise(resolve=>{signal=resolve})
    const done = once(request,'end')
    request.on('response',h=>{status=h[':status']; assert.equal(h['content-type'],'application/grpc')})
    request.on('trailers',h=>{code=h['grpc-status']})
    request.on('data',chunk=>{
      for (const bytes of response.push(chunk)) {
        assert.equal(bytes[0],8)
        received.push(bytes[1])
        signal()
      }
    })
    request.write(msg(1))
    if (mode === 'bidi') {
      await first
      assert.equal(request.writableEnded,false)
      assert.deepEqual(received,[1])
    }
    if (mode === 'bidi' || mode === 'client') request.write(msg(2))
    request.end()
    await done
    assert.deepEqual(received, {unary:[1],server:[1,2],client:[3],bidi:[1,2]}[mode])
    assert.equal(response.finish(status,code),'OK')
  })
}
const fra = {host:'example.test',path:'/demo',method:'GET',window:'w1',cache:'MISS',version:'a',colo:'FRA',ray:'r1',status:522}
const control = {...fra,colo:'AMS',ray:'r2',status:200}
test('regional correlation only',()=>assert.equal(regional522(fra,control),'REGIONAL_SIGNAL'))
test('multiple locations',()=>assert.equal(regional522(fra,{...control,status:522}),'MULTI_COLO_SIGNAL'))
for (const key of ['window','method','version','host','path','cache','ray','colo'])
  test('unusable control ' + key,()=>assert.equal(regional522(fra,{...control,[key]:''}),'INSUFFICIENT'))
