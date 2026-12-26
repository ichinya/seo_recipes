// Bounded binary profile for local fixtures. Compression and text mode are out of scope.
export function frame(bytes, flag = 0) {
  const head = Buffer.alloc(5)
  head[0] = flag
  head.writeUInt32BE(bytes.length, 1)
  return Buffer.concat([head, bytes])
}

export function decoder(web = false) {
  let pending = Buffer.alloc(0)
  let status
  return {
    push(chunk) {
      if (chunk.length > 131072) throw Error('chunk limit')
      pending = Buffer.concat([pending, chunk])
      const messages = []
      while (pending.length >= 5) {
        const flag = pending[0]
        const length = pending.readUInt32BE(1)
        if (status !== undefined) throw Error('data after trailers')
        if (length > 65536) throw Error('message limit')
        if (flag !== 0 && !(web && flag === 128)) throw Error('unsupported flags')
        if (pending.length < length + 5) break
        const payload = pending.subarray(5, 5 + length)
        pending = pending.subarray(5 + length)
        if (flag === 0) messages.push(payload)
        else {
          const lines = payload.toString('latin1').split('\r\n')
          const values = lines.filter(s => s.startsWith('grpc-status:'))
          if (values.length !== 1 || !/^grpc-status: *(0|[1-9]|1[0-6])$/.test(values[0])) throw Error('invalid status')
          status = values[0].split(':')[1].trim()
        }
      }
      return messages
    },
    finish(http, nativeStatus) {
      if (pending.length) throw Error('truncated frame')
      if (http !== 200) return 'HTTP_ERROR'
      const code = web ? status : nativeStatus
      if (typeof code !== 'string' || !/^(0|[1-9]|1[0-6])$/.test(code)) return 'UNKNOWN'
      return code === '0' ? 'OK' : 'RPC_ERROR'
    }
  }
}

export function regional522(a, b) {
  const keys = ['host','path','version','method','window','cache']
  if (!keys.every(k => typeof a[k] === 'string' && a[k].trim() && a[k] === b[k]) ||
      ![a,b].every(x => /^[A-Z]{3}$/.test(x.colo) && typeof x.ray === 'string' && x.ray.trim()) ||
      a.colo === b.colo || a.ray === b.ray) return 'INSUFFICIENT'
  if (a.status === 522 && b.status === 522) return 'MULTI_COLO_SIGNAL'
  return a.status === 522 && b.status === 200 ? 'REGIONAL_SIGNAL' : 'INCONCLUSIVE'
}
