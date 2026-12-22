import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { renderApp } from '../test/utils'

describe('the section rail', () => {
  it('offers exactly chat, upload and quality', async () => {
    renderApp()

    const rail = within(await screen.findByRole('navigation', { name: 'Sections' }))
    expect(rail.getByRole('link', { name: 'Chat' })).toBeInTheDocument()
    expect(rail.getByRole('link', { name: 'Upload' })).toBeInTheDocument()
    expect(rail.getByRole('link', { name: 'Quality' })).toBeInTheDocument()
  })

  it('moves between sections without losing the shell', async () => {
    const { user } = renderApp()

    await user.click(await screen.findByRole('link', { name: 'Upload' }))
    expect(await screen.findByLabelText('Filter by name')).toBeInTheDocument()

    await user.click(screen.getByRole('link', { name: 'Quality' }))
    expect(await screen.findByRole('heading', { name: 'Quality' })).toBeInTheDocument()

    await user.click(screen.getByRole('link', { name: 'Chat' }))
    expect(await screen.findByLabelText('Ask about your documents')).toBeInTheDocument()

    expect(screen.getByRole('button', { name: 'Sign out' })).toBeInTheDocument()
  })

  it('marks the section you are in and no other', async () => {
    renderApp({ path: '/app/upload' })

    expect(await screen.findByRole('link', { name: 'Upload' })).toHaveAttribute(
      'aria-current',
      'page',
    )
    expect(screen.getByRole('link', { name: 'Chat' })).not.toHaveAttribute('aria-current')
    expect(screen.getByRole('link', { name: 'Quality' })).not.toHaveAttribute('aria-current')
  })

  it('keeps chat marked inside a thread', async () => {
    renderApp({ path: '/app/c/s1' })

    expect(await screen.findByRole('link', { name: 'Chat' })).toHaveAttribute(
      'aria-current',
      'page',
    )
    expect(screen.getByRole('link', { name: 'Upload' })).not.toHaveAttribute('aria-current')
  })
})
