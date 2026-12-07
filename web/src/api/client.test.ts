import { HttpResponse, http } from 'msw'
import { describe, expect, it, vi } from 'vitest'
import { API, server } from '../test/server'
import { ApiError, api, onUnauthorized } from './client'
import { readToken, writeToken } from './token'

describe('request', () => {
  it('sends the stored token as a bearer header', async () => {
    writeToken('a-token')
    let seen: string | null = null
    server.use(
      http.get(`${API}/auth/me`, ({ request }) => {
        seen = request.headers.get('Authorization')
        return HttpResponse.json({ id: 'u1' })
      }),
    )

    await api.get('/auth/me')

    expect(seen).toBe('Bearer a-token')
  })

  it('returns undefined for a 204', async () => {
    server.use(
      http.delete(`${API}/documents/d1`, () => new HttpResponse(null, { status: 204 })),
    )

    await expect(api.delete('/documents/d1')).resolves.toBeUndefined()
  })
})

describe('error normalisation', () => {
  it('clears the token and calls the handler on a 401', async () => {
    writeToken('stale')
    const handler = vi.fn()
    onUnauthorized(handler)
    server.use(http.get(`${API}/auth/me`, () => new HttpResponse(null, { status: 401 })))

    await expect(api.get('/auth/me')).rejects.toBeInstanceOf(ApiError)

    expect(readToken()).toBeNull()
    expect(handler).toHaveBeenCalledOnce()
    onUnauthorized(() => {})
  })

  it.each([
    [404, 'not found'],
    [429, 'the model is rate limited'],
    [502, 'the model could not be reached'],
    [503, 'the model could not be reached'],
  ])('rewords a %i', async (status, message) => {
    server.use(
      http.post(`${API}/chat`, () =>
        HttpResponse.json({ detail: 'raw upstream text' }, { status }),
      ),
    )

    await expect(api.post('/chat', { question: 'q' })).rejects.toMatchObject({
      status,
      message,
    })
  })

  it('keeps the server wording for an upload rejection', async () => {
    server.use(
      http.post(`${API}/documents`, () =>
        HttpResponse.json({ detail: 'file is over the 100 MB limit' }, { status: 413 }),
      ),
    )

    await expect(api.upload('/documents', new File([''], 'big.pdf'))).rejects.toMatchObject({
      status: 413,
      message: 'file is over the 100 MB limit',
    })
  })

  it('reads the first message out of a validation error', async () => {
    server.use(
      http.post(`${API}/chat`, () =>
        HttpResponse.json({ detail: [{ msg: 'question is required' }] }, { status: 422 }),
      ),
    )

    await expect(api.post('/chat', {})).rejects.toMatchObject({
      status: 422,
      message: 'question is required',
    })
  })
})
