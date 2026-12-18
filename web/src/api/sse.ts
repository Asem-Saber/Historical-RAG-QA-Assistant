import { ApiError, abandon, authHeaders, BASE, renew, toApiError } from './client'

export interface SseEvent {
  event: string
  data: string
}

export interface SseRequest {
  path: string
  method?: string
  body?: unknown
  signal?: AbortSignal
}

const FIRST_RETRY_MS = 1000
const MAX_RETRY_MS = 30000

export function splitFrames(buffer: string): { frames: string[]; rest: string } {
  const parts = buffer.split('\n\n')
  return { frames: parts.slice(0, -1), rest: parts.at(-1) ?? '' }
}

export function parseFrame(frame: string): SseEvent | null {
  let event = 'message'
  const data: string[] = []

  for (const line of frame.split('\n')) {
    if (line === '' || line.startsWith(':')) continue
    const colon = line.indexOf(':')
    const field = colon === -1 ? line : line.slice(0, colon)
    const raw = colon === -1 ? '' : line.slice(colon + 1)
    const value = raw.startsWith(' ') ? raw.slice(1) : raw
    if (field === 'event') event = value
    else if (field === 'data') data.push(value)
  }

  return data.length === 0 ? null : { event, data: data.join('\n') }
}

function dial(request: SseRequest): Promise<Response> {
  const headers = authHeaders({ Accept: 'text/event-stream' })
  if (request.body !== undefined) headers.set('Content-Type', 'application/json')

  return fetch(BASE + request.path, {
    method: request.method ?? (request.body === undefined ? 'GET' : 'POST'),
    headers,
    body: request.body === undefined ? undefined : JSON.stringify(request.body),
    signal: request.signal ?? null,
  })
}

export async function openStream(request: SseRequest): Promise<Response> {
  let response = await dial(request)
  if (response.status === 401) {
    if (await renew()) response = await dial(request)
    if (response.status === 401) abandon()
  }

  if (!response.ok) throw await toApiError(response)
  if (!response.body) throw new ApiError(502, 'the stream could not be read')
  return response
}

export async function* readEvents(response: Response): AsyncGenerator<SseEvent> {
  if (!response.body) throw new ApiError(502, 'the stream could not be read')

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n')
      const split = splitFrames(buffer)
      buffer = split.rest

      for (const frame of split.frames) {
        const parsed = parseFrame(frame)
        if (parsed) yield parsed
      }
    }

    const trailing = parseFrame(buffer)
    if (trailing) yield trailing
  } finally {
    // A consumer that breaks out mid-stream must not leave the socket open.
    void reader.cancel().catch(() => {})
  }
}

export async function* streamEvents(request: SseRequest): AsyncGenerator<SseEvent> {
  yield* readEvents(await openStream(request))
}

export interface Subscription {
  onEvent: (event: SseEvent) => void
  onReopen?: () => void
  onError?: (error: unknown) => void
}

const sleep = (ms: number) =>
  new Promise<void>((resolve) => {
    setTimeout(resolve, ms)
  })

export async function subscribe(request: SseRequest, handlers: Subscription): Promise<void> {
  let retry = FIRST_RETRY_MS
  let attempt = 0

  while (!request.signal?.aborted) {
    try {
      const response = await openStream(request)
      if (attempt > 0) handlers.onReopen?.()
      retry = FIRST_RETRY_MS
      for await (const event of readEvents(response)) handlers.onEvent(event)
    } catch (error) {
      if (request.signal?.aborted) return
      // Nothing to reconnect to once the credentials are gone.
      if (error instanceof ApiError && error.status === 401) return
      handlers.onError?.(error)
    }

    if (request.signal?.aborted) return
    attempt += 1
    await sleep(retry)
    retry = Math.min(retry * 2, MAX_RETRY_MS)
  }
}
