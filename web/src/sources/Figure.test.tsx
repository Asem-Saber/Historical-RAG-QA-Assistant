import { QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import { HttpResponse, http } from 'msw'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { writeToken } from '../api/token'
import { API, server } from '../test/server'
import { quietClient } from '../test/utils'
import { Figure } from './Figure'

const PNG = Uint8Array.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])

function renderFigure(imagePath = 'images/picture-3.png') {
  const client = quietClient()
  return render(
    <QueryClientProvider client={client}>
      <Figure documentId="d1" imagePath={imagePath} alt="Figure from annual-report.pdf" />
    </QueryClientProvider>,
  )
}

describe('Figure', () => {
  // jsdom implements neither, and spreading URL into a stub would cost us the
  // constructor that fetch and msw need.
  beforeEach(() => {
    writeToken('a-test-token')
    URL.createObjectURL = vi.fn(() => 'blob:figure')
    URL.revokeObjectURL = vi.fn()
  })

  afterEach(() => {
    Reflect.deleteProperty(URL, 'createObjectURL')
    Reflect.deleteProperty(URL, 'revokeObjectURL')
  })

  it('sends the bearer token, which an img src cannot do', async () => {
    let sent: string | null = null
    server.use(
      http.get(`${API}/documents/d1/assets/*`, ({ request }) => {
        sent = request.headers.get('Authorization')
        return HttpResponse.arrayBuffer(PNG.buffer as ArrayBuffer, {
          headers: { 'Content-Type': 'image/png' },
        })
      }),
    )

    renderFigure()

    const image = await screen.findByAltText('Figure from annual-report.pdf')
    expect(image).toHaveAttribute('src', 'blob:figure')
    expect(sent).toBe('Bearer a-test-token')
  })

  it('escapes each key segment without escaping the separators', async () => {
    let path: string | null = null
    server.use(
      http.get(`${API}/documents/d1/assets/*`, ({ request }) => {
        path = new URL(request.url).pathname
        return HttpResponse.arrayBuffer(PNG.buffer as ArrayBuffer)
      }),
    )

    renderFigure('images/picture 3.png')

    await waitFor(() => {
      expect(path).toBe(`${API}/documents/d1/assets/images/picture%203.png`)
    })
  })

  it('renders nothing when the asset cannot be fetched', async () => {
    server.use(
      http.get(`${API}/documents/d1/assets/*`, () =>
        HttpResponse.json({ detail: 'document not found' }, { status: 404 }),
      ),
    )

    renderFigure()

    await waitFor(() => {
      expect(screen.queryByAltText('Figure from annual-report.pdf')).not.toBeInTheDocument()
    })
  })
})
