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
    let sent: unknown
    server.use(
      http.post(`${API}/auth/register`, async ({ request }) => {
        sent = await request.json()
        return HttpResponse.json({
          access_token: 'fresh',
          token_type: 'bearer',
          expires_in: 60,
        })
      }),
    )

    const { user } = renderApp({ path: '/register', token: null })

    await user.type(screen.getByLabelText('First name'), 'Ada')
    await user.type(screen.getByLabelText('Last name'), 'Lovelace')
    await user.type(screen.getByLabelText('Username'), 'ada')
    await user.type(screen.getByLabelText('Email'), 'new@example.com')
    await user.type(screen.getByLabelText('Password'), 'a-good-password')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    expect(await screen.findByRole('button', { name: 'Sign out' })).toBeInTheDocument()
    expect(sent).toEqual({
      email: 'new@example.com',
      username: 'ada',
      first_name: 'Ada',
      last_name: 'Lovelace',
      password: 'a-good-password',
    })
  })

  it('leaves the last name out when it is blank', async () => {
    let sent: Record<string, unknown> = {}
    server.use(
      http.post(`${API}/auth/register`, async ({ request }) => {
        sent = (await request.json()) as Record<string, unknown>
        return HttpResponse.json({
          access_token: 'fresh',
          token_type: 'bearer',
          expires_in: 60,
        })
      }),
    )

    const { user } = renderApp({ path: '/register', token: null })

    await user.type(screen.getByLabelText('First name'), 'Prince')
    await user.type(screen.getByLabelText('Username'), 'prince')
    await user.type(screen.getByLabelText('Email'), 'prince@example.com')
    await user.type(screen.getByLabelText('Password'), 'a-good-password')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    await waitFor(() => expect(readToken()).toBe('fresh'))
    expect('last_name' in sent).toBe(false)
  })

  it('puts a username complaint under the username field', async () => {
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

    const { user } = renderApp({ path: '/register', token: null })

    await user.type(screen.getByLabelText('First name'), 'Asem')
    await user.type(screen.getByLabelText('Username'), 'asem.saber.ai@gmail.com')
    await user.type(screen.getByLabelText('Email'), 'asem.saber.ai@gmail.com')
    await user.type(screen.getByLabelText('Password'), 'a-good-password')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    const complaint = 'Username can use letters, numbers and . _ - only'
    await waitFor(() =>
      expect(screen.getByLabelText('Username')).toHaveAccessibleDescription(complaint),
    )
    expect(screen.getByLabelText('Password')).not.toHaveAccessibleDescription()
    expect(screen.getByLabelText('Password')).not.toHaveAttribute('aria-invalid')
  })

  it('shows an error that belongs to no field on its own', async () => {
    server.use(
      http.post(`${API}/auth/login`, () =>
        HttpResponse.json({ detail: 'invalid email or password' }, { status: 401 }),
      ),
    )

    const { user } = renderApp({ path: '/login', token: null })

    await user.type(screen.getByLabelText('Email'), 'reader@example.com')
    await user.type(screen.getByLabelText('Password'), 'wrong-password')
    await user.click(screen.getByRole('button', { name: 'Sign in' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('invalid email or password')
    expect(screen.getByLabelText('Password')).not.toHaveAttribute('aria-invalid')
  })

  it('asks only for email and password when signing in', async () => {
    renderApp({ path: '/login', token: null })

    expect(await screen.findByLabelText('Email')).toBeInTheDocument()
    expect(screen.queryByLabelText('Username')).not.toBeInTheDocument()
    expect(screen.queryByLabelText('First name')).not.toBeInTheDocument()
  })
})

describe('the route guard', () => {
  it('sends an anonymous visitor to the login page', async () => {
    renderApp({ path: '/app', token: null })

    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
  })
})
