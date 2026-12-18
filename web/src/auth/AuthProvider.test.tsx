import { screen, waitFor } from '@testing-library/react'
import { HttpResponse, http } from 'msw'
import { describe, expect, it } from 'vitest'
import { readToken } from '../api/token'
import { API, aToken, server } from '../test/server'
import { renderApp } from '../test/utils'

describe('starting up', () => {
  it('restores a session from the refresh cookie', async () => {
    server.use(http.post(`${API}/auth/refresh`, () => HttpResponse.json(aToken('restored'))))

    renderApp({ token: null })

    expect(await screen.findByText('reader')).toBeInTheDocument()
    expect(readToken()).toBe('restored')
  })

  it('shows the login page when there is no cookie to restore', async () => {
    renderApp({ token: null })

    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
  })

  it('does not flash the login page while the cookie is being checked', async () => {
    server.use(
      http.post(`${API}/auth/refresh`, async () => {
        await new Promise((resolve) => setTimeout(resolve, 20))
        return HttpResponse.json(aToken('restored'))
      }),
    )

    renderApp({ token: null })

    expect(screen.queryByRole('button', { name: 'Sign in' })).not.toBeInTheDocument()
    expect(await screen.findByText('reader')).toBeInTheDocument()
  })
})

describe('signing out', () => {
  it('tells the server to revoke the session', async () => {
    let revoked = false
    server.use(
      http.post(`${API}/auth/logout`, () => {
        revoked = true
        return new HttpResponse(null, { status: 204 })
      }),
    )

    const { user } = renderApp()
    await user.click(await screen.findByRole('button', { name: 'Sign out' }))

    await waitFor(() => {
      expect(revoked).toBe(true)
    })
    expect(readToken()).toBeNull()
  })

  it('still signs out locally when the server call fails', async () => {
    server.use(http.post(`${API}/auth/logout`, () => HttpResponse.error()))

    const { user } = renderApp()
    await user.click(await screen.findByRole('button', { name: 'Sign out' }))

    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
    expect(readToken()).toBeNull()
  })
})
