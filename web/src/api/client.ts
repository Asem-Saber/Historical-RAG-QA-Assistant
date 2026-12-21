import { clearToken, readToken, writeToken } from './token'

export const BASE = '/api/v1'

export class ApiError extends Error {
  readonly status: number
  readonly field: string | null

  constructor(status: number, detail: string, field: string | null = null) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
    this.field = field
  }
}

// 401 and 429 are deliberately absent: the server's own wording is the only
// useful thing to show. A 429 is now either our rate limiter or the model's,
// and only the server knows which.
const WORDING: Record<number, string> = {
  404: 'not found',
  502: 'the model could not be reached',
  503: 'the model could not be reached',
}

let unauthorized: () => void = () => {}

export function onUnauthorized(handler: () => void): void {
  unauthorized = handler
}

interface Fault {
  field: string | null
  message: string
}

interface Entry {
  loc?: unknown
  msg?: unknown
  type?: unknown
  ctx?: Record<string, unknown>
}

const LABEL: Record<string, string> = {
  email: 'Email',
  username: 'Username',
  password: 'Password',
  first_name: 'First name',
  last_name: 'Last name',
}

// Keyed on pydantic's error type rather than its prose, which carries raw
// regexes and byte counts no reader should have to decode.
const RULE: Record<string, (ctx: Record<string, unknown>) => string> = {
  missing: () => 'is required',
  string_too_short: (ctx) => `needs at least ${ctx.min_length} characters`,
  string_too_long: (ctx) => `can be at most ${ctx.max_length} characters`,
  string_pattern_mismatch: () => 'can use letters, numbers and . _ - only',
  value_error: () => 'is not valid',
}

function fieldOf(loc: unknown): string | null {
  if (!Array.isArray(loc)) return null
  const last = loc[loc.length - 1]
  return typeof last === 'string' && last !== 'body' ? last : null
}

function phrase(field: string | null, entry: Entry): string | null {
  const rule = typeof entry.type === 'string' ? RULE[entry.type] : undefined
  if (field && rule) return `${LABEL[field] ?? field} ${rule(entry.ctx ?? {})}`
  return typeof entry.msg === 'string' ? entry.msg : null
}

function faultOf(body: unknown): Fault | null {
  if (typeof body !== 'object' || body === null) return null
  const detail = (body as { detail?: unknown }).detail
  if (typeof detail === 'string') return { field: null, message: detail }
  if (!Array.isArray(detail)) return null

  const first = detail[0] as Entry | undefined
  if (!first) return null
  const field = fieldOf(first.loc)
  const message = phrase(field, first)
  return message ? { field, message } : null
}

// A 401 from these means bad credentials, not a stale token, so retrying is
// pointless and renewing from inside a renewal would recurse.
const OWN_CREDENTIALS = ['/auth/login', '/auth/register', '/auth/refresh']

let renewal: Promise<boolean> | null = null

async function exchange(): Promise<boolean> {
  const response = await fetch(`${BASE}/auth/refresh`, { method: 'POST' })
  if (!response.ok) return false
  const granted = (await response.json()) as { access_token?: unknown }
  if (typeof granted.access_token !== 'string') return false
  writeToken(granted.access_token)
  return true
}

// Ten requests failing at once must not fire ten refreshes: they share one.
export function renew(): Promise<boolean> {
  renewal ??= exchange()
    .catch(() => false)
    .finally(() => {
      renewal = null
    })
  return renewal
}

export function abandon(): void {
  clearToken()
  unauthorized()
}

export function retriable(path: string): boolean {
  return !OWN_CREDENTIALS.some((own) => path.startsWith(own))
}

function plural(count: number, unit: string): string {
  return `${count} ${unit}${count === 1 ? '' : 's'}`
}

// Only our own limiter sends Retry-After; a 429 relayed from the model has
// none, so its own wording stands.
export function waitFor(response: Response): string | null {
  const seconds = Number(response.headers.get('Retry-After'))
  if (!Number.isFinite(seconds) || seconds <= 0) return null
  return seconds < 60
    ? plural(Math.ceil(seconds), 'second')
    : plural(Math.ceil(seconds / 60), 'minute')
}

export async function toApiError(response: Response): Promise<ApiError> {
  let fault: Fault | null = null
  try {
    fault = faultOf(await response.json())
  } catch {
    fault = null
  }

  if (response.status === 429) {
    const wait = waitFor(response)
    if (wait) return new ApiError(429, `too many attempts, try again in ${wait}`)
  }

  const wording = WORDING[response.status]
  return new ApiError(
    response.status,
    wording ?? fault?.message ?? response.statusText ?? 'request failed',
    wording ? null : (fault?.field ?? null),
  )
}

export function authHeaders(extra?: HeadersInit): Headers {
  const headers = new Headers(extra)
  const token = readToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  return headers
}

function send(path: string, init: RequestInit): Promise<Response> {
  const headers = authHeaders(init.headers)
  if (init.body !== undefined && !(init.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }
  return fetch(BASE + path, { ...init, headers })
}

export async function attempt(path: string, init: RequestInit = {}): Promise<Response> {
  let response = await send(path, init)
  if (response.status !== 401 || !retriable(path)) return response

  if (await renew()) response = await send(path, init)
  if (response.status === 401) abandon()
  return response
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await attempt(path, init)
  if (!response.ok) throw await toApiError(response)
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export async function requestBlob(path: string, signal?: AbortSignal): Promise<Blob> {
  const response = await attempt(path, { signal: signal ?? null })
  if (!response.ok) throw await toApiError(response)
  return response.blob()
}

export const api = {
  get: <T>(path: string, signal?: AbortSignal) => request<T>(path, { signal: signal ?? null }),
  blob: (path: string, signal?: AbortSignal) => requestBlob(path, signal),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, {
      method: 'POST',
      body: body === undefined ? undefined : JSON.stringify(body),
    }),
  patch: <T>(path: string, body: unknown) =>
    request<T>(path, { method: 'PATCH', body: JSON.stringify(body) }),
  delete: (path: string) => request<void>(path, { method: 'DELETE' }),
  upload: <T>(path: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<T>(path, { method: 'POST', body: form })
  },
}
