import { clearToken, readToken, writeToken } from './token'

export const BASE = '/api/v1'

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, detail: string) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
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

function detailOf(body: unknown): string | null {
  if (typeof body !== 'object' || body === null) return null
  const detail = (body as { detail?: unknown }).detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    const first = detail[0] as { msg?: unknown } | undefined
    if (first && typeof first.msg === 'string') return first.msg
  }
  return null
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

export async function toApiError(response: Response): Promise<ApiError> {
  let served: string | null = null
  try {
    served = detailOf(await response.json())
  } catch {
    served = null
  }

  const wording = WORDING[response.status]
  return new ApiError(
    response.status,
    wording ?? served ?? response.statusText ?? 'request failed',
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
