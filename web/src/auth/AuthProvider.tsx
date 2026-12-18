import { useQuery, useQueryClient } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { createContext, use, useCallback, useEffect, useMemo, useState } from 'react'
import { api, onUnauthorized, renew } from '../api/client'
import { clearToken, readToken, writeToken } from '../api/token'
import type { TokenResponse, UserResponse } from '../api/types'

type Status = 'loading' | 'authenticated' | 'anonymous'

interface AuthValue {
  user: UserResponse | null
  status: Status
  signIn: (email: string, password: string) => Promise<void>
  signUp: (details: SignUpDetails) => Promise<void>
  signOut: () => void
}

export interface SignUpDetails {
  email: string
  username: string
  first_name: string
  last_name?: string
  password: string
}

const AuthContext = createContext<AuthValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [token, setToken] = useState<string | null>(() => readToken())
  const [booting, setBooting] = useState(true)

  const signOut = useCallback(() => {
    // Fire and forget: the session is over here either way, and a failed
    // logout call must not strand the user on a page they cannot leave.
    void api.post('/auth/logout').catch(() => {})
    clearToken()
    setToken(null)
    queryClient.clear()
  }, [queryClient])

  useEffect(() => {
    onUnauthorized(() => {
      setToken(null)
      queryClient.clear()
    })
  }, [queryClient])

  // The token lives in memory, so a reload starts with nothing. The refresh
  // cookie is what says whether this is a returning session.
  useEffect(() => {
    let live = true
    void renew().then((restored) => {
      if (!live) return
      if (restored) setToken(readToken())
      setBooting(false)
    })
    return () => {
      live = false
    }
  }, [])

  const me = useQuery({
    queryKey: ['me', token],
    queryFn: () => api.get<UserResponse>('/auth/me'),
    enabled: token !== null,
    retry: false,
    staleTime: Number.POSITIVE_INFINITY,
  })

  const accept = useCallback((granted: TokenResponse) => {
    writeToken(granted.access_token)
    setToken(granted.access_token)
  }, [])

  const value = useMemo<AuthValue>(() => {
    const status: Status = booting
      ? 'loading'
      : token === null || me.isError
        ? 'anonymous'
        : me.data
          ? 'authenticated'
          : 'loading'

    return {
      user: me.data ?? null,
      status,
      signIn: async (email, password) => {
        accept(await api.post<TokenResponse>('/auth/login', { email, password }))
      },
      signUp: async (details) => {
        accept(await api.post<TokenResponse>('/auth/register', details))
      },
      signOut,
    }
  }, [booting, token, me.data, me.isError, accept, signOut])

  return <AuthContext value={value}>{children}</AuthContext>
}

export function useAuth(): AuthValue {
  const value = use(AuthContext)
  if (value === null) throw new Error('useAuth must be used inside an AuthProvider')
  return value
}
