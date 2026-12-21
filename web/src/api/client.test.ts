import { HttpResponse, http } from 'msw'
import { describe, expect, it, vi } from 'vitest'
import { API, aToken, server } from '../test/server'
import { ApiError, api, onUnauthorized, renew } from './client'
import { readToken, writeToken } from './token'

function expiring(path: string, accepted: string) {
  let calls = 0
  server.use(
    http.get(`${API}${path}`, ({ request }) => {
      calls += 1
      return request.headers.get('Authorization') === `Bearer ${accepted}`
        ? HttpResponse.json({ ok: true })
        : new HttpResponse(null, { status: 401 })
    }),
  )
  return () => calls
}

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

describe('renewal', () => {
  it('refreshes once and replays the request', async () => {
    writeToken('stale')
    const calls = expiring('/documents', 'fresh')
    server.use(http.post(`${API}/auth/refresh`, () => HttpResponse.json(aToken('fresh'))))

    await expect(api.get('/documents')).resolves.toEqual({ ok: true })

    expect(readToken()).toBe('fresh')
    expect(calls()).toBe(2)
  })

  it('refreshes only once for requests that fail together', async () => {
    writeToken('stale')
    expiring('/documents', 'fresh')
    let refreshes = 0
    server.use(
      http.post(`${API}/auth/refresh`, () => {
        refreshes += 1
        return HttpResponse.json(aToken('fresh'))
      }),
    )

    await Promise.all([api.get('/documents'), api.get('/documents'), api.get('/documents')])

    expect(refreshes).toBe(1)
  })

  it('signs the user out when the refresh is refused', async () => {
    writeToken('stale')
    const handler = vi.fn()
    onUnauthorized(handler)
    server.use(http.get(`${API}/documents`, () => new HttpResponse(null, { status: 401 })))

    await expect(api.get('/documents')).rejects.toBeInstanceOf(ApiError)

    expect(readToken()).toBeNull()
    expect(handler).toHaveBeenCalledOnce()
    onUnauthorized(() => {})
  })

  it('does not retry a rejected login', async () => {
    let refreshes = 0
    server.use(
      http.post(`${API}/auth/refresh`, () => {
        refreshes += 1
        return HttpResponse.json(aToken('fresh'))
      }),
      http.post(`${API}/auth/login`, () =>
        HttpResponse.json({ detail: 'invalid email or password' }, { status: 401 }),
      ),
    )

    await expect(api.post('/auth/login', {})).rejects.toMatchObject({
      status: 401,
      message: 'invalid email or password',
    })
    expect(refreshes).toBe(0)
  })

  it('reports a refresh that returns nothing usable as a failure', async () => {
    server.use(http.post(`${API}/auth/refresh`, () => HttpResponse.json({})))

    await expect(renew()).resolves.toBe(false)
  })
})

describe('error normalisation', () => {
  it.each([
    [404, 'not found'],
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

  it.each([['too many requests, try again shortly'], ['the model is rate limited']])(
    'keeps the server wording for a 429 without a Retry-After saying %s',
    async (detail) => {
      server.use(http.post(`${API}/chat`, () => HttpResponse.json({ detail }, { status: 429 })))

      await expect(api.post('/chat', { question: 'q' })).rejects.toMatchObject({
        status: 429,
        message: detail,
      })
    },
  )

  it.each([
    ['45', 'too many attempts, try again in 45 seconds'],
    ['1', 'too many attempts, try again in 1 second'],
    ['60', 'too many attempts, try again in 1 minute'],
    ['3480', 'too many attempts, try again in 58 minutes'],
  ])('turns Retry-After %s into a readable wait', async (after, message) => {
    server.use(
      http.post(`${API}/auth/register`, () =>
        HttpResponse.json(
          { detail: 'too many requests, try again shortly' },
          { status: 429, headers: { 'Retry-After': after } },
        ),
      ),
    )

    await expect(api.post('/auth/register', {})).rejects.toMatchObject({
      status: 429,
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
      field: null,
    })
  })

  it('names the field a validation error came from', async () => {
    server.use(
      http.post(`${API}/auth/register`, () =>
        HttpResponse.json(
          {
            detail: [
              {
                loc: ['body', 'username'],
                msg: "String should match pattern '^[A-Za-z0-9][A-Za-z0-9._-]*$'",
                type: 'string_pattern_mismatch',
              },
            ],
          },
          { status: 422 },
        ),
      ),
    )

    await expect(api.post('/auth/register', {})).rejects.toMatchObject({
      status: 422,
      field: 'username',
      message: 'Username can use letters, numbers and . _ - only',
    })
  })

  it('spells out a length rule instead of quoting it', async () => {
    server.use(
      http.post(`${API}/auth/register`, () =>
        HttpResponse.json(
          {
            detail: [
              {
                loc: ['body', 'password'],
                msg: 'String should have at least 8 characters',
                type: 'string_too_short',
                ctx: { min_length: 8 },
              },
            ],
          },
          { status: 422 },
        ),
      ),
    )

    await expect(api.post('/auth/register', {})).rejects.toMatchObject({
      field: 'password',
      message: 'Password needs at least 8 characters',
    })
  })

  it('falls back to the server wording for an unrecognised rule', async () => {
    server.use(
      http.post(`${API}/auth/register`, () =>
        HttpResponse.json(
          { detail: [{ loc: ['body', 'email'], msg: 'that domain is blocked', type: 'odd' }] },
          { status: 422 },
        ),
      ),
    )

    await expect(api.post('/auth/register', {})).rejects.toMatchObject({
      field: 'email',
      message: 'that domain is blocked',
    })
  })
})
