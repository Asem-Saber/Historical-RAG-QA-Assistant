import { screen, waitFor } from '@testing-library/react'
import { HttpResponse, http } from 'msw'
import { describe, expect, it } from 'vitest'
import { API, aDocument, aSession, aSessionDetail, server } from '../test/server'
import { renderApp } from '../test/utils'

function withThread(remember: boolean) {
  const detail = aSessionDetail({
    remember,
    messages: [
      {
        id: 'm1',
        role: 'user',
        content: 'what drove the shift?',
        sources: null,
        created_at: '2026-12-01T09:00:00Z',
      },
    ],
  })

  server.use(
    http.get(`${API}/documents`, () => HttpResponse.json([aDocument()])),
    http.get(`${API}/chat/sessions`, () => HttpResponse.json([aSession({ remember })])),
    http.get(`${API}/chat/sessions/s1`, () => HttpResponse.json(detail)),
  )
  return detail
}

describe('memory toggle', () => {
  it('reads off on a session that does not remember', async () => {
    withThread(false)

    renderApp({ path: '/app/c/s1' })

    const toggle = await screen.findByRole('button', { name: /memory off/i })
    expect(toggle).toHaveAttribute('aria-pressed', 'false')
  })

  it('turns memory on through a patch', async () => {
    const detail = withThread(false)
    let sent: unknown = null

    server.use(
      http.patch(`${API}/chat/sessions/s1`, async ({ request }) => {
        sent = await request.json()
        detail.remember = true
        return HttpResponse.json(aSession({ remember: true }))
      }),
    )

    const { user } = renderApp({ path: '/app/c/s1' })

    await user.click(await screen.findByRole('button', { name: /memory off/i }))

    await waitFor(() => {
      expect(sent).toEqual({ remember: true })
    })
    expect(await screen.findByRole('button', { name: /memory on/i })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
  })

  it('turns memory back off', async () => {
    const detail = withThread(true)
    let sent: unknown = null

    server.use(
      http.patch(`${API}/chat/sessions/s1`, async ({ request }) => {
        sent = await request.json()
        detail.remember = false
        return HttpResponse.json(aSession({ remember: false }))
      }),
    )

    const { user } = renderApp({ path: '/app/c/s1' })

    await user.click(await screen.findByRole('button', { name: /memory on/i }))

    await waitFor(() => {
      expect(sent).toEqual({ remember: false })
    })
  })
})
