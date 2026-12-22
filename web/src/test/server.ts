import { HttpResponse, http } from 'msw'
import { setupServer } from 'msw/node'
import type {
  ChatSessionDetail,
  ChatSessionResponse,
  DocumentResponse,
  UserResponse,
} from '../api/types'

export const API = '/api/v1'

export const aUser: UserResponse = {
  id: 'u1',
  email: 'reader@example.com',
  username: 'reader',
  first_name: 'Ada',
  last_name: 'Lovelace',
  created_at: '2026-12-01T09:00:00Z',
}

export function aToken(access_token = 'granted-token') {
  return { access_token, token_type: 'bearer', expires_in: 1800 }
}

export function aDocument(overrides: Partial<DocumentResponse> = {}): DocumentResponse {
  return {
    id: 'd1',
    filename: 'annual-report.pdf',
    status: 'Ready',
    chunk_count: 12,
    file_size: 204800,
    mime_type: 'application/pdf',
    content_hash: 'a'.repeat(64),
    error_message: null,
    created_at: '2026-12-01T09:00:00Z',
    updated_at: '2026-12-01T09:05:00Z',
    indexed_at: '2026-12-01T09:05:00Z',
    ...overrides,
  }
}

export function aSession(overrides: Partial<ChatSessionResponse> = {}): ChatSessionResponse {
  return {
    id: 's1',
    title: 'Q3 revenue',
    document_ids: null,
    created_at: '2026-12-01T09:00:00Z',
    updated_at: '2026-12-01T09:00:00Z',
    ...overrides,
  }
}

export function aSessionDetail(overrides: Partial<ChatSessionDetail> = {}): ChatSessionDetail {
  return { ...aSession(), messages: [], ...overrides }
}

export function sseStream(frames: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder()
  return new ReadableStream({
    start(controller) {
      for (const frame of frames) controller.enqueue(encoder.encode(frame))
      controller.close()
    },
  })
}

export function sseResponse(frames: string[]) {
  return new HttpResponse(sseStream(frames), {
    headers: { 'Content-Type': 'text/event-stream' },
  })
}

export const defaultHandlers = [
  // No cookie in jsdom, so the default is a signed-out boot. A test that wants
  // a restored session overrides this with aToken().
  http.post(`${API}/auth/refresh`, () => new HttpResponse(null, { status: 401 })),
  http.post(`${API}/auth/logout`, () => new HttpResponse(null, { status: 204 })),
  http.get(`${API}/auth/me`, () => HttpResponse.json(aUser)),
  http.get(`${API}/documents`, () => HttpResponse.json([])),
  http.get(`${API}/documents/events`, () => sseResponse([])),
  http.get(`${API}/chat/sessions`, () => HttpResponse.json([])),
]

export const server = setupServer(...defaultHandlers)
