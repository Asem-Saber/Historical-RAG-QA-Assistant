import { clearToken, readToken } from './token'

export const BASE = '/api/v1'

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, detail: string) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
  }
}

// A 401 is deliberately absent: on the login page the server's own wording
// ("invalid email or password") is the only useful thing to show.
const WORDING: Record<number, string> = {
  404: 'not found',
  429: 'the model is rate limited',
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

export async function toApiError(response: Response): Promise<ApiError> {
  if (response.status === 401) {
    clearToken()
    unauthorized()
  }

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

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = authHeaders(init.headers)
  if (init.body !== undefined && !(init.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(BASE + path, { ...init, headers })
  if (!response.ok) throw await toApiError(response)
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

export async function requestBlob(path: string, signal?: AbortSignal): Promise<Blob> {
  const response = await fetch(BASE + path, { headers: authHeaders(), signal: signal ?? null })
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
