import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { expect } from 'vitest'
import { Routing } from '../App'
import { writeToken } from '../api/token'
import { AuthProvider } from '../auth/AuthProvider'
import { useUi } from '../workspace/store'

export function quietClient(): QueryClient {
  return new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } },
  })
}

interface Options {
  path?: string
  token?: string | null
}

export function renderApp({ path = '/app', token = 'a-test-token' }: Options = {}) {
  if (token) writeToken(token)
  useUi.setState({ scope: null, activeCitation: null, leftOpen: false, sourcesOpen: false })

  const client = quietClient()
  const view = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider>
          <Routing />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  )

  return { ...view, client, user: userEvent.setup() }
}

// The composer starts disabled and only opens once the document list lands.
export async function openComposer(): Promise<HTMLElement> {
  const field = await screen.findByLabelText('Ask about your documents')
  await waitFor(() => {
    expect(field).toBeEnabled()
  })
  return field
}
