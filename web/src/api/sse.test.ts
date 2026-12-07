import { describe, expect, it } from 'vitest'
import { parseFrame, readEvents, splitFrames } from './sse'

function stream(chunks: string[]): Response {
  const encoder = new TextEncoder()
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
      controller.close()
    },
  })
  return new Response(body)
}

async function collect(chunks: string[]) {
  const seen: Array<{ event: string; data: string }> = []
  for await (const frame of readEvents(stream(chunks))) seen.push(frame)
  return seen
}

describe('splitFrames', () => {
  it('keeps the unterminated tail back', () => {
    expect(splitFrames('a\n\nb\n\nhalf')).toEqual({ frames: ['a', 'b'], rest: 'half' })
  })

  it('returns nothing from a buffer with no terminator', () => {
    expect(splitFrames('event: start')).toEqual({ frames: [], rest: 'event: start' })
  })
})

describe('parseFrame', () => {
  it('reads the event name and data', () => {
    expect(parseFrame('event: token\ndata: {"text":"hi"}')).toEqual({
      event: 'token',
      data: '{"text":"hi"}',
    })
  })

  it('defaults an unnamed frame to message', () => {
    expect(parseFrame('data: plain')?.event).toBe('message')
  })

  it('joins multi-line data with newlines', () => {
    expect(parseFrame('event: e\ndata: one\ndata: two')?.data).toBe('one\ntwo')
  })

  it('strips exactly one leading space', () => {
    expect(parseFrame('data:  two spaces')?.data).toBe(' two spaces')
  })

  it('ignores a comment-only frame, which is what a heartbeat is', () => {
    expect(parseFrame(': keepalive')).toBeNull()
  })

  it('treats a bare field name as an empty value, per the spec', () => {
    expect(parseFrame('data')).toEqual({ event: 'message', data: '' })
  })

  it('ignores an unknown field', () => {
    expect(parseFrame('retry: 2000')).toBeNull()
  })
})

describe('readEvents', () => {
  it('yields frames split across chunk boundaries', async () => {
    const seen = await collect(['event: to', 'ken\ndata: {"text":"a', '"}\n\n'])

    expect(seen).toEqual([{ event: 'token', data: '{"text":"a"}' }])
  })

  it('yields several frames arriving in one chunk', async () => {
    const seen = await collect([
      'event: start\ndata: {"session_id":"s1"}\n\nevent: sources\ndata: {"sources":[]}\n\n',
    ])

    expect(seen.map((frame) => frame.event)).toEqual(['start', 'sources'])
  })

  it('drops heartbeats without breaking the frames around them', async () => {
    const seen = await collect([': keepalive\n\n', 'event: status\ndata: {"id":1}\n\n'])

    expect(seen).toEqual([{ event: 'status', data: '{"id":1}' }])
  })

  it('emits a final frame that never got its blank line', async () => {
    const seen = await collect(['event: done\ndata: {}'])

    expect(seen).toEqual([{ event: 'done', data: '{}' }])
  })

  it('normalises CRLF line endings', async () => {
    const seen = await collect(['event: token\r\ndata: hi\r\n\r\n'])

    expect(seen).toEqual([{ event: 'token', data: 'hi' }])
  })

  it('stops reading when the consumer breaks out mid-stream', async () => {
    let cancelled = false
    const encoder = new TextEncoder()
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode('event: token\ndata: one\n\n'))
        controller.enqueue(encoder.encode('event: token\ndata: two\n\n'))
      },
      cancel() {
        cancelled = true
      },
    })

    const seen: string[] = []
    for await (const frame of readEvents(new Response(body))) {
      seen.push(frame.data)
      break
    }

    expect(seen).toEqual(['one'])
    expect(cancelled).toBe(true)
  })
})
