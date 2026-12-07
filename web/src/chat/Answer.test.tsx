import { QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import { HttpResponse, http } from 'msw'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { SourceResponse } from '../api/types'
import { API, server } from '../test/server'
import { quietClient } from '../test/utils'
import { Answer } from './Answer'

const PNG = Uint8Array.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])

function aSource(overrides: Partial<SourceResponse> = {}): SourceResponse {
  return {
    number: 1,
    chunk_id: 'c1',
    document_id: 'd1',
    filename: 'attention.pdf',
    content_type: 'picture',
    pages: [3],
    heading_path: ['3 Model Architecture'],
    score: 0.8,
    image_path: 'images/picture-1.png',
    content: 'Figure 1: the Transformer.',
    ...overrides,
  }
}

function paint(text: string, sources: SourceResponse[] = []) {
  return render(
    <QueryClientProvider client={quietClient()}>
      <Answer text={text} sources={sources} />
    </QueryClientProvider>,
  )
}

describe('Answer maths', () => {
  it('renders a display formula as katex, not as raw latex', () => {
    const { container } = paint('The equation is:\n\n$$\nE = mc^2\n$$')

    expect(container.querySelector('.katex')).toBeInTheDocument()
    expect(screen.getByTestId('answer').textContent).not.toContain('$$')
  })

  it('renders the real multi-head equation docling produces', () => {
    const { container } = paint(
      '$$\nM u l t i H e a d ( Q , K , V ) = \\text {Concat} ( h e a d _ { 1 } ) W ^ { O }\n$$',
    )

    const katex = container.querySelector('.katex')
    expect(katex).toBeInTheDocument()
    expect(katex?.textContent).toContain('Concat')
  })

  it('keeps citations clickable beside a formula', () => {
    const { container } = paint('As shown [2]:\n\n$$\nx_1 = 1\n$$')

    expect(screen.getByRole('button', { name: 'Source 2' })).toBeInTheDocument()
    expect(container.querySelector('.katex')).toBeInTheDocument()
  })

  it('does not wrap a block formula in a paragraph', () => {
    const { container } = paint('$$\nE = mc^2\n$$')

    expect(container.querySelector('p .katex-display')).toBeNull()
  })

  it('shows a half-streamed formula as plain text', () => {
    paint('The equation is:\n\n$$\nMultiHead(Q,K')

    expect(screen.getByTestId('answer').textContent).toContain('$$')
  })

  it('leaves a currency figure as prose', () => {
    paint('Freight fell by $12 million to $90 million.')

    expect(screen.getByTestId('answer').textContent).toBe(
      'Freight fell by $12 million to $90 million.',
    )
  })
})

describe('Answer figures', () => {
  // jsdom implements neither, and spreading URL into a stub would cost us the
  // constructor that fetch and msw need.
  beforeEach(() => {
    localStorage.setItem('quire.token', 'a-test-token')
    URL.createObjectURL = vi.fn(() => 'blob:figure')
    URL.revokeObjectURL = vi.fn()
    server.use(
      http.get(`${API}/documents/d1/assets/*`, () =>
        HttpResponse.arrayBuffer(PNG.buffer as ArrayBuffer, {
          headers: { 'Content-Type': 'image/png' },
        }),
      ),
    )
  })

  afterEach(() => {
    Reflect.deleteProperty(URL, 'createObjectURL')
    Reflect.deleteProperty(URL, 'revokeObjectURL')
  })

  it('shows the image where the agent placed it', async () => {
    paint('The architecture is below.\n\n[figure:1]\n\nIt stacks six layers [1].', [aSource()])

    const image = await screen.findByAltText('Figure from attention.pdf')
    expect(image).toHaveAttribute('src', 'blob:figure')
    expect(screen.getByTestId('answer').textContent).not.toContain('[figure:1]')
  })

  it('drops a marker naming a source that carries no image', async () => {
    paint('See it [figure:2].', [aSource({ number: 2, image_path: null })])

    await waitFor(() => {
      expect(screen.getByTestId('answer').textContent).toBe('See it .')
    })
    expect(screen.queryByRole('img')).not.toBeInTheDocument()
  })

  it('drops a marker naming a source that was never retrieved', async () => {
    paint('See it [figure:9].', [aSource()])

    await waitFor(() => {
      expect(screen.queryByRole('img')).not.toBeInTheDocument()
    })
    expect(screen.getByTestId('answer').textContent).not.toContain('[figure:9]')
  })

  it('still renders a citation to the same source as a marker', async () => {
    paint('[figure:1] The diagram [1].', [aSource()])

    expect(await screen.findByAltText('Figure from attention.pdf')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Source 1' })).toBeInTheDocument()
  })
})
