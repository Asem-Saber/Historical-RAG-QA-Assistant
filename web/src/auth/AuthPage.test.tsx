import { screen, waitFor } from '@testing-library/react'
import { HttpResponse, http } from 'msw'
import { describe, expect, it } from 'vitest'
import { readToken } from '../api/token'
import { API, aUser, server } from '../test/server'
import { renderApp } from '../test/utils'

describe('signing in', () => {
  it('stores the token and opens the workspace', async () => {
    server.use(
      http.post(`${API}/auth/login`, () =>
        HttpResponse.json({ access_token: 'granted', token_type: 'bearer', expires_in: 60 }),
      ),
      http.get(`${API}/auth/me`, () => HttpResponse.json(aUser)),
    )

    const { user } = renderApp({ path: '/login', token: null })

    await user.type(screen.getByLabelText('Email'), 'reader@example.com')
    await user.type(screen.getByLabelText('Password'), 'a-good-password')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    await waitFor(() => expect(readToken()).toBe('granted'))
    expect(await screen.findByRole('button', { name: 'Sign out' })).toBeInTheDocument()
  })

  it('shows the server wording when the credentials are wrong', async () => {
    server.use(
      http.post(`${API}/auth/login`, () =>
        HttpResponse.json({ detail: 'invalid email or password' }, { status: 401 }),
      ),
    )

    const { user } = renderApp({ path: '/login', token: null })

    await user.type(screen.getByLabelText('Email'), 'reader@example.com')
    await user.type(screen.getByLabelText('Password'), 'wrong-password')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByText('invalid email or password')).toBeInTheDocument()
    expect(readToken()).toBeNull()
  })

  it('registers and lands in the workspace', async () => {
    server.use(
      http.post(`${API}/auth/register`, () =>
        HttpResponse.json({ access_token: 'fresh', token_type: 'bearer', expires_in: 60 }),
      ),
    )

    const { user } = renderApp({ path: '/register', token: null })

    await user.type(screen.getByLabelText('Email'), 'new@example.com')
    await user.type(screen.getByLabelText('Password'), 'a-good-password')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    expect(await screen.findByRole('button', { name: 'Sign out' })).toBeInTheDocument()
  })
})

describe('the route guard', () => {
  it('sends an anonymous visitor to the login page', async () => {
    renderApp({ path: '/app', token: null })

    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
  })
})
