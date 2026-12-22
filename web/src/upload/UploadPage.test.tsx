import { screen, waitFor, within } from '@testing-library/react'
import { HttpResponse, http } from 'msw'
import { describe, expect, it } from 'vitest'
import { API, aDocument, server, sseResponse } from '../test/server'
import { renderApp } from '../test/utils'

function frame(event: string, payload: unknown): string {
  return `event: ${event}\ndata: ${JSON.stringify(payload)}\n\n`
}

function openUpload() {
  return renderApp({ path: '/app/upload' })
}

describe('the upload table', () => {
  it('lists documents with their collapsed status', async () => {
    server.use(
      http.get(`${API}/documents`, () =>
        HttpResponse.json([
          aDocument({ id: 'd1', filename: 'ready.pdf', status: 'Ready' }),
          aDocument({ id: 'd2', filename: 'slow.pdf', status: 'Pending', chunk_count: 0 }),
          aDocument({
            id: 'd3',
            filename: 'broken.pdf',
            status: 'Failed',
            error_message: 'the parse ran out of memory',
          }),
        ]),
      ),
    )

    openUpload()

    expect(await screen.findByText('ready.pdf')).toBeInTheDocument()
    expect(screen.getByText('Ready')).toBeInTheDocument()
    expect(screen.getByText('Pending')).toBeInTheDocument()
    expect(screen.getByText('Failed')).toHaveAttribute('title', 'the parse ran out of memory')
  })

  it('shows when a document was last indexed', async () => {
    server.use(
      http.get(`${API}/documents`, () =>
        HttpResponse.json([
          aDocument({ id: 'd1', filename: 'dated.pdf', indexed_at: '2026-11-19T08:00:00Z' }),
        ]),
      ),
    )

    openUpload()

    expect(await screen.findByText('2026-11-19')).toBeInTheDocument()
  })

  it('says how long ago a recent index ran', async () => {
    const recent = new Date(Date.now() - 25 * 60_000).toISOString()
    server.use(
      http.get(`${API}/documents`, () =>
        HttpResponse.json([aDocument({ id: 'd1', filename: 'fresh.pdf', indexed_at: recent })]),
      ),
    )

    openUpload()

    expect(await screen.findByText('25 min ago')).toBeInTheDocument()
  })

  it('leaves the indexed column blank when nothing has been indexed', async () => {
    server.use(
      http.get(`${API}/documents`, () =>
        HttpResponse.json([
          aDocument({ id: 'd1', filename: 'fresh.pdf', status: 'Pending', indexed_at: null }),
        ]),
      ),
    )

    openUpload()

    expect(await screen.findByText('fresh.pdf')).toBeInTheDocument()
    expect(screen.getByText('—')).toBeInTheDocument()
  })

  it('flips a badge when the status stream says so', async () => {
    server.use(
      http.get(`${API}/documents`, () =>
        HttpResponse.json([aDocument({ id: 'd1', status: 'Pending', chunk_count: 0 })]),
      ),
      http.get(`${API}/documents/events`, () =>
        sseResponse([
          frame('status', {
            document_id: 'd1',
            status: 'Pending',
            chunk_count: 0,
            error_message: null,
          }),
          ': keepalive\n\n',
          frame('status', {
            document_id: 'd1',
            status: 'Ready',
            chunk_count: 31,
            error_message: null,
          }),
        ]),
      ),
    )

    openUpload()

    expect(await screen.findByText('Ready')).toBeInTheDocument()
  })

  it('drops a document the stream says has gone', async () => {
    server.use(
      http.get(`${API}/documents`, () =>
        HttpResponse.json([
          aDocument({ id: 'd1', filename: 'kept.pdf' }),
          aDocument({ id: 'd2', filename: 'removed.pdf' }),
        ]),
      ),
      http.get(`${API}/documents/events`, () =>
        sseResponse([frame('deleted', { document_id: 'd2' })]),
      ),
    )

    openUpload()

    expect(await screen.findByText('kept.pdf')).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByText('removed.pdf')).not.toBeInTheDocument())
  })

  it('filters by name', async () => {
    server.use(
      http.get(`${API}/documents`, () =>
        HttpResponse.json([
          aDocument({ id: 'd1', filename: 'contracts.pdf' }),
          aDocument({ id: 'd2', filename: 'invoices.pdf' }),
        ]),
      ),
    )

    const { user } = openUpload()
    expect(await screen.findByText('contracts.pdf')).toBeInTheDocument()

    await user.type(screen.getByLabelText('Filter by name'), 'invo')

    expect(screen.getByText('invoices.pdf')).toBeInTheDocument()
    expect(screen.queryByText('contracts.pdf')).not.toBeInTheDocument()
  })

  it('pages the list and says where you are', async () => {
    server.use(
      http.get(`${API}/documents`, () =>
        HttpResponse.json(
          Array.from({ length: 12 }, (_, index) =>
            aDocument({ id: `d${index}`, filename: `file-${index}.pdf` }),
          ),
        ),
      ),
    )

    const { user } = openUpload()
    expect(await screen.findByText('Page 1 of 2')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Next' }))

    expect(await screen.findByText('Page 2 of 2')).toBeInTheDocument()
  })

  it('re-runs ingestion from the row', async () => {
    let asked: string | null = null
    server.use(
      http.get(`${API}/documents`, () =>
        HttpResponse.json([aDocument({ id: 'd1', filename: 'stale.pdf', status: 'Ready' })]),
      ),
      http.post(`${API}/documents/:id/reingest`, ({ params }) => {
        asked = String(params.id)
        return HttpResponse.json(
          { document: aDocument({ id: 'd1', status: 'Pending' }), ingesting: true },
          { status: 202 },
        )
      }),
    )

    const { user } = openUpload()
    await user.click(
      await screen.findByRole('button', { name: 'Re-run ingestion for stale.pdf' }),
    )

    await waitFor(() => expect(asked).toBe('d1'))
  })

  it('says why a re-run was refused', async () => {
    server.use(
      http.get(`${API}/documents`, () =>
        HttpResponse.json([aDocument({ id: 'd1', filename: 'gone.pdf', status: 'Failed' })]),
      ),
      http.post(`${API}/documents/:id/reingest`, () =>
        HttpResponse.json(
          { detail: 'the original file is no longer stored, upload it again' },
          { status: 409 },
        ),
      ),
    )

    const { user } = openUpload()
    await user.click(
      await screen.findByRole('button', { name: 'Re-run ingestion for gone.pdf' }),
    )

    expect(
      await screen.findByText('the original file is no longer stored, upload it again'),
    ).toBeInTheDocument()
  })

  it('lists the indexed chunks of a document', async () => {
    server.use(
      http.get(`${API}/documents`, () =>
        HttpResponse.json([aDocument({ id: 'd1', filename: 'paper.pdf' })]),
      ),
      http.get(`${API}/documents/:id/chunks`, () =>
        HttpResponse.json({
          total: 2,
          chunks: [
            {
              index: 0,
              kind: 'text',
              text: 'Attention is all you need.',
              heading_path: ['Abstract'],
              pages: [1],
              n_tokens: 42,
            },
            {
              index: 1,
              kind: 'table',
              text: 'BLEU scores',
              heading_path: [],
              pages: [8],
              n_tokens: 17,
            },
          ],
        }),
      ),
    )

    const { user } = openUpload()
    await user.click(
      await screen.findByRole('button', { name: 'View indexed chunks of paper.pdf' }),
    )

    const dialog = within(await screen.findByRole('dialog'))
    expect(await dialog.findByText('Attention is all you need.')).toBeInTheDocument()
    expect(dialog.getByText('Abstract')).toBeInTheDocument()
    expect(dialog.getByText('BLEU scores')).toBeInTheDocument()
  })

  it('says so when a document has no chunks stored', async () => {
    server.use(
      http.get(`${API}/documents`, () =>
        HttpResponse.json([aDocument({ id: 'd1', filename: 'empty.pdf' })]),
      ),
      http.get(`${API}/documents/:id/chunks`, () =>
        HttpResponse.json({ total: 0, chunks: [] }),
      ),
    )

    const { user } = openUpload()
    await user.click(
      await screen.findByRole('button', { name: 'View indexed chunks of empty.pdf' }),
    )

    expect(
      await screen.findByText(/Nothing is indexed for this document yet/),
    ).toBeInTheDocument()
  })

  it('says a duplicate upload added nothing', async () => {
    server.use(
      http.post(`${API}/documents`, () =>
        HttpResponse.json({ document: aDocument(), ingesting: false }),
      ),
    )

    const { user } = openUpload()
    await user.click(await screen.findByRole('button', { name: '+ Add document' }))

    const dialog = within(await screen.findByRole('dialog'))
    const file = new File(['%PDF-1.7'], 'annual-report.pdf', { type: 'application/pdf' })
    await user.upload(dialog.getByLabelText<HTMLInputElement>('Choose a PDF'), file)

    expect(await screen.findByTestId('upload-outcome')).toHaveTextContent(
      'annual-report.pdf — already uploaded, so nothing was added',
    )
  })

  it('names the file when the server rejects it', async () => {
    server.use(
      http.post(`${API}/documents`, () =>
        HttpResponse.json({ detail: 'not a readable PDF' }, { status: 415 }),
      ),
    )

    const { user } = openUpload()
    await user.click(await screen.findByRole('button', { name: '+ Add document' }))

    const dialog = within(await screen.findByRole('dialog'))
    const file = new File(['%PDF-1.7'], 'scanned.pdf', { type: 'application/pdf' })
    await user.upload(dialog.getByLabelText<HTMLInputElement>('Choose a PDF'), file)

    const message = await screen.findByTestId('upload-outcome')
    expect(message).toHaveTextContent('scanned.pdf — not a readable PDF')
    expect(message).toHaveAttribute('data-tone', 'bad')
  })
})
