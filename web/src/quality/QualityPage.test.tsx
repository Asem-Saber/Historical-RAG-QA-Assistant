import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { renderApp } from '../test/utils'

describe('the quality panel', () => {
  it('is a placeholder until evaluation exists', async () => {
    renderApp({ path: '/app/quality' })

    expect(await screen.findByRole('heading', { name: 'Quality' })).toBeInTheDocument()
    expect(screen.getByText(/Nothing is evaluated yet/)).toBeInTheDocument()
  })
})
