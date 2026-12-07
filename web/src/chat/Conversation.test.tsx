import { screen, waitFor, within } from '@testing-library/react'
import { HttpResponse, http } from 'msw'
import { describe, expect, it } from 'vitest'
import { API, aDocument, aSession, aSessionDetail, server, sseResponse } from '../test/server'
import { openComposer, renderApp } from '../test/utils'
import { splitInline } from './Answer'

function frame(event: string, payload: unknown): string {
  return `event: ${event}\ndata: ${JSON.stringify(payload)}\n\n`
}

const aSource = {
  number: 1,
  chunk_id: 'c1',
  document_id: 'd1',
  filename: 'annual-report.pdf',
  content_type: 'text',
  pages: [14],
  heading_path: ['Results', 'Margin'],
  score: 0.81,
  image_path: null,
  content: 'Gross margin rose 180 basis points on mix.',
}

function withDocuments() {
  server.use(http.get(`${API}/documents`, () => HttpResponse.json([aDocument()])))
}

describe('splitInline', () => {
  it('separates markers from the prose around them', () => {
    expect(splitInline('Margin rose [1], offset by freight [3].')).toEqual([
      'Margin rose ',
      { kind: 'cite', number: 1 },
      ', offset by freight ',
      { kind: 'cite', number: 3 },
      '.',
    ])
  })

  it('leaves text without markers alone', () => {
    expect(splitInline('nothing to cite')).toEqual(['nothing to cite'])
  })

  it('tells a figure marker apart from a citation', () => {
    expect(splitInline('As shown [figure:2], margin rose [2].')).toEqual([
      'As shown ',
      { kind: 'figure', number: 2 },
      ', margin rose ',
      { kind: 'cite', number: 2 },
      '.',
    ])
  })
})

describe('asking a question', () => {
  it('streams tokens, then shows the stored answer', async () => {
    withDocuments()
    let asked: Record<string, unknown> = {}
    let reads = 0

    server.use(
      http.post(`${API}/chat/stream`, async ({ request }) => {
        asked = (await request.json()) as Record<string, unknown>
        return sseResponse([
          frame('start', { session_id: 's1', title: 'What drove the shift?' }),
          frame('sources', { sources: [aSource] }),
          frame('token', { text: 'Gross margin rose ' }),
          frame('token', { text: '180bps on mix [1].' }),
          frame('done', { grounded: true, model: 'm', usage: {}, cited: [1] }),
        ])
      }),
      // The backend has only the question until the stream finishes.
      http.get(`${API}/chat/sessions/s1`, () => {
        reads += 1
        const asked = {
          id: 'm1',
          role: 'user',
          content: 'What drove the shift?',
          sources: null,
          created_at: '2026-12-01T09:00:00Z',
        }
        const answered = {
          id: 'm2',
          role: 'assistant',
          content: 'Gross margin rose 180bps on mix [1].',
          sources: [aSource],
          created_at: '2026-12-01T09:00:01Z',
        }
        return HttpResponse.json(
          aSessionDetail({ messages: reads === 1 ? [asked] : [asked, answered] }),
        )
      }),
    )

    const { user } = renderApp()
    await user.type(await openComposer(), 'What drove the shift?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))

    expect(await screen.findByTestId('answer')).toHaveTextContent(
      'Gross margin rose 180bps on mix',
    )
    expect(asked).toMatchObject({ question: 'What drove the shift?', document_ids: null })
    expect(asked).not.toHaveProperty('session_id')

    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Source 1' })).toBeInTheDocument(),
    )
  })

  it('highlights the matching source when a citation is hovered', async () => {
    withDocuments()
    server.use(
      http.post(`${API}/chat/stream`, () =>
        sseResponse([
          frame('start', { session_id: 's1', title: 'q' }),
          frame('sources', { sources: [aSource, { ...aSource, number: 2, chunk_id: 'c2' }] }),
          frame('token', { text: 'Answer [1].' }),
          frame('done', { grounded: true, model: 'm', usage: {}, cited: [1] }),
        ]),
      ),
      http.get(`${API}/chat/sessions/s1`, () =>
        HttpResponse.json(
          aSessionDetail({
            messages: [
              {
                id: 'm1',
                role: 'assistant',
                content: 'Answer [1].',
                sources: [aSource, { ...aSource, number: 2, chunk_id: 'c2' }],
                created_at: '2026-12-01T09:00:01Z',
              },
            ],
          }),
        ),
      ),
    )

    const { user } = renderApp()
    await user.type(await openComposer(), 'q')
    await user.click(screen.getByRole('button', { name: 'Ask' }))

    const marker = await screen.findByRole('button', { name: 'Source 1' })
    const panel = within(screen.getByRole('complementary', { name: 'Sources' }))
    const first = panel.getByText('1').closest('li')
    expect(first).toHaveAttribute('data-cited', 'true')

    await user.hover(marker)
    await waitFor(() => expect(first).toHaveClass('bg-accent-soft'))
  })

  it('offers a retry and keeps the question when the stream fails', async () => {
    withDocuments()
    server.use(
      http.post(`${API}/chat/stream`, () =>
        sseResponse([
          frame('start', { session_id: 's1', title: 'q' }),
          frame('sources', { sources: [aSource] }),
          frame('token', { text: 'half an ' }),
          frame('error', { detail: 'the model could not be reached' }),
        ]),
      ),
    )

    const { user } = renderApp()
    await user.type(await openComposer(), 'why?')
    await user.click(screen.getByRole('button', { name: 'Ask' }))

    expect(await screen.findByText('the model could not be reached')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Ask again' })).toBeInTheDocument()
    expect(screen.getByText('why?')).toBeInTheDocument()
  })

  it('renders an ungrounded answer differently and suggests widening the scope', async () => {
    withDocuments()
    server.use(
      http.post(`${API}/chat/stream`, () =>
        sseResponse([
          frame('start', { session_id: 's1', title: 'q' }),
          frame('sources', { sources: [] }),
          frame('token', { text: 'I could not find that in the documents.' }),
          frame('done', { grounded: false, model: '', usage: {}, cited: [] }),
        ]),
      ),
      http.get(`${API}/chat/sessions/s1`, () =>
        HttpResponse.json(
          aSessionDetail({
            messages: [
              {
                id: 'm1',
                role: 'assistant',
                content: 'I could not find that in the documents.',
                sources: [],
                created_at: '2026-12-01T09:00:01Z',
              },
            ],
          }),
        ),
      ),
    )

    const { user } = renderApp()
    await user.type(await openComposer(), 'q')
    await user.click(screen.getByRole('button', { name: 'Ask' }))

    const answer = await screen.findByTestId('answer')
    expect(answer).toHaveClass('italic')
    expect(screen.getByText(/widening the document selection/)).toBeInTheDocument()
  })
})

describe('the composer', () => {
  it('is disabled with nothing indexed', async () => {
    renderApp()

    expect(await screen.findByLabelText('Ask about your documents')).toBeDisabled()
    expect(screen.getByText('Upload a document to start asking questions.')).toBeInTheDocument()
  })

  it('warns while documents are still indexing', async () => {
    server.use(
      http.get(`${API}/documents`, () =>
        HttpResponse.json([
          aDocument({ id: 'd1', status: 'Ready' }),
          aDocument({ id: 'd2', status: 'Pending', chunk_count: 0 }),
        ]),
      ),
    )

    renderApp()

    await openComposer()
    expect(screen.getByText(/1 document is still indexing/)).toBeInTheDocument()
  })
})

describe('the chats tab', () => {
  it('shows an indexing badge so a slow document is never invisible', async () => {
    server.use(
      http.get(`${API}/documents`, () =>
        HttpResponse.json([aDocument({ id: 'd2', status: 'Pending', chunk_count: 0 })]),
      ),
      http.get(`${API}/chat/sessions`, () => HttpResponse.json([aSession()])),
    )

    renderApp()

    expect(await screen.findByText('1 indexing')).toBeInTheDocument()
    expect(screen.getByText('Q3 revenue')).toBeInTheDocument()
  })
})
