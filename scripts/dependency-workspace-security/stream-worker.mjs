// Contract fixture only. No tar dependency, archive input or production files.
import { createWriteStream } from 'node:fs'
import { mkdtemp, readdir, rm } from 'node:fs/promises'
import { join } from 'node:path'
import { Readable, Transform } from 'node:stream'
import { pipeline } from 'node:stream/promises'
import { parentPort, workerData } from 'node:worker_threads'

async function transfer(mode) {
  const temp = await mkdtemp(join(workerData.root, 'job-'))
  const source = Readable.from((async function* () {
    yield 'part-one'
    if (mode === 'read') throw new Error('fixture read failure')
    yield 'part-two'
  })())
  const decoder = new Transform({
    transform(chunk, encoding, done) {
      if (mode === 'decode' && chunk.toString() === 'part-two') return done(new Error('fixture decode failure'))
      done(null, chunk)
    },
  })
  const output = createWriteStream(join(temp, 'staged.txt'), { flags: 'wx' })
  let outcome
  try {
    await pipeline(source, decoder, output)
    outcome = 'COMPLETE'
  } catch (error) {
    if (!['fixture read failure', 'fixture decode failure'].includes(error.message)) throw error
    outcome = 'REJECTED'
  } finally {
    await rm(temp, { recursive: true })
  }
  return {
    outcome,
    closed: source.destroyed && decoder.destroyed && output.closed,
    remaining: (await readdir(workerData.root)).length,
  }
}

if (parentPort) {
  for (const mode of ['read', 'decode', 'ok']) parentPort.postMessage(await transfer(mode))
}
