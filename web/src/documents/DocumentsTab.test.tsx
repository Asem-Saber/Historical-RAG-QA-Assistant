import { screen, waitFor, within } from '@testing-library/react'
import { HttpResponse, http } from 'msw'
import { describe, expect, it } from 'vitest'
import { API, aDocument, server, sseResponse } from '../test/server'
import { renderApp } from '../test/utils'

function frame(event: string, payload: unknown): string {
  return `event: ${event}\ndata: ${JSON.stringify(payload)}\n\n`
}

async function openDocsTab() {
  const view = renderApp()
  await view.user.click(await screen.findByRole('button', { name: 'Docs' }))
  return view
}

describe('the documents pane', () => {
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

    await openDocsTab()

    expect(await screen.findByText('ready.pdf')).toBeInTheDocument()
    expect(screen.getByText('Ready')).toBeInTheDocument()
    expect(screen.getByText('Pending')).toBeInTheDocument()
    expect(screen.getByText('Failed')).toHaveAttribute('title', 'the parse ran out of memory')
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

    await openDocsTab()

    expect(await screen.findByText('Ready')).toBeInTheDocument()
    expect(screen.getByText('31 chunks')).toBeInTheDocument()
  })

  it('fetches the list when the stream names a document it has never seen', async () => {
    let reads = 0
    server.use(
      http.get(`${API}/documents`, () => {
        reads += 1
        return HttpResponse.json(
          reads === 1 ? [] : [aDocument({ id: 'new', filename: 'late.pdf' })],
        )
      }),
      http.get(`${API}/documents/events`, () =>
        sseResponse([
          frame('status', {
            document_id: 'new',
            status: 'Ready',
            chunk_count: 4,
            error_message: null,
          }),
        ]),
      ),
    )

    await openDocsTab()

    expect(await screen.findByText('late.pdf')).toBeInTheDocument()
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

    await openDocsTab()

    expect(await screen.findByText('kept.pdf')).toBeInTheDocument()
    await waitFor(() => expect(screen.queryByText('removed.pdf')).not.toBeInTheDocument())
  })

  it('rebuilds a document without re-uploading it', async () => {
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

    const { user } = await openDocsTab()
    await user.click(await screen.findByRole('button', { name: 'Rebuild' }))

    await waitFor(() => expect(asked).toBe('d1'))
  })

  it('still offers a rebuild on a row stuck mid-ingest, and reports the refusal', async () => {
    server.use(
      http.get(`${API}/documents`, () =>
        HttpResponse.json([
          aDocument({ id: 'd1', filename: 'busy.pdf', status: 'Pending', chunk_count: 0 }),
        ]),
      ),
      http.post(`${API}/documents/:id/reingest`, () =>
        HttpResponse.json(
          { detail: 'this document is already being ingested' },
          { status: 409 },
        ),
      ),
    )

    const { user } = await openDocsTab()
    await user.click(await screen.findByRole('button', { name: 'Rebuild' }))

    expect(
      await screen.findByText('this document is already being ingested'),
    ).toBeInTheDocument()
  })

  it('a failed document can be rebuilt', async () => {
    server.use(
      http.get(`${API}/documents`, () =>
        HttpResponse.json([aDocument({ id: 'd1', filename: 'broken.pdf', status: 'Failed' })]),
      ),
    )

    await openDocsTab()

    expect(await screen.findByRole('button', { name: 'Rebuild' })).toBeEnabled()
  })

  it('says why a rebuild was refused', async () => {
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

    const { user } = await openDocsTab()
    await user.click(await screen.findByRole('button', { name: 'Rebuild' }))

    expect(
      await screen.findByText('the original file is no longer stored, upload it again'),
    ).toBeInTheDocument()
  })

  it('says a duplicate upload added nothing', async () => {
    server.use(
      http.post(`${API}/documents`, () =>
        HttpResponse.json({ document: aDocument(), ingesting: false }),
      ),
    )

    const { user } = await openDocsTab()
    await user.click(await screen.findByRole('button', { name: 'Add' }))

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

    const { user } = await openDocsTab()
    await user.click(await screen.findByRole('button', { name: 'Add' }))

    const dialog = within(await screen.findByRole('dialog'))
    const file = new File(['%PDF-1.7'], 'scanned.pdf', { type: 'application/pdf' })
    await user.upload(dialog.getByLabelText<HTMLInputElement>('Choose a PDF'), file)

    const message = await screen.findByTestId('upload-outcome')
    expect(message).toHaveTextContent('scanned.pdf — not a readable PDF')
    expect(message).toHaveAttribute('data-tone', 'bad')
  })
})
