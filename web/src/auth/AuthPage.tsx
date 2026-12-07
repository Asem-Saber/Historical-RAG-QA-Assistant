import { type FormEvent, useState } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { ApiError } from '../api/client'
import { Button } from '../ui/Button'
import { Input } from '../ui/Input'
import { useAuth } from './AuthProvider'

const COPY = {
  login: {
    heading: 'Open the reading room',
    action: 'Sign in',
    swapText: 'No account yet?',
    swapLabel: 'Register',
    swapTo: '/register',
  },
  register: {
    heading: 'Start a reading room',
    action: 'Create account',
    swapText: 'Already have one?',
    swapLabel: 'Sign in',
    swapTo: '/login',
  },
} as const

export function AuthPage({ mode }: { mode: 'login' | 'register' }) {
  const { status, signIn, signUp } = useAuth()
  const location = useLocation()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (status === 'authenticated') return <Navigate to="/app" replace state={location.state} />

  const copy = COPY[mode]

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setBusy(true)
    try {
      await (mode === 'login' ? signIn(email, password) : signUp(email, password))
    } catch (caught) {
      setError(
        caught instanceof ApiError ? caught.message : 'something went wrong, please try again',
      )
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="grid min-h-screen lg:grid-cols-[1.1fr_1fr]">
      <section className="border-rule relative hidden flex-col justify-between overflow-hidden border-r px-14 py-12 lg:flex">
        <p className="label-xs text-ink-3">Quire — document research</p>

        <div className="rise max-w-xl">
          <h1 className="font-read text-[clamp(2.75rem,5vw,4.5rem)] leading-[0.95] font-light tracking-[-0.02em]">
            Ask your
            <br />
            <em className="text-accent not-italic">documents</em>
            <br />a question.
          </h1>
          <p className="font-read text-ink-2 mt-8 max-w-md text-lg leading-relaxed">
            Upload what you have to read. Quire parses it, indexes it, and answers from it —
            every claim carrying the page it came from.
          </p>
        </div>

        <ol className="text-ink-3 font-mono grid max-w-md gap-2 text-xs">
          {['upload', 'parse', 'index', 'ask', 'cite'].map((step, index) => (
            <li key={step} className="border-rule flex items-baseline gap-3 border-t pt-2">
              <span className="text-accent">{String(index + 1).padStart(2, '0')}</span>
              <span className="tracking-[0.18em] uppercase">{step}</span>
            </li>
          ))}
        </ol>
      </section>

      <section className="flex items-center justify-center px-6 py-16">
        <form onSubmit={submit} className="w-full max-w-sm" noValidate>
          <h2 className="font-read mb-1 text-3xl font-light">{copy.heading}</h2>
          <p className="text-ink-3 mb-10 text-sm">
            {copy.swapText}{' '}
            <Link to={copy.swapTo} className="text-accent underline underline-offset-4">
              {copy.swapLabel}
            </Link>
          </p>

          <div className="flex flex-col gap-6">
            <Input
              label="Email"
              type="email"
              name="email"
              autoComplete="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
            <Input
              label="Password"
              type="password"
              name="password"
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
              required
              minLength={8}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              hint={error}
            />
          </div>

          <Button type="submit" disabled={busy} className="mt-10 w-full py-3">
            {busy ? 'Working…' : copy.action}
          </Button>
        </form>
      </section>
    </main>
  )
}
