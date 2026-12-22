import { useEffect, useMemo } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { ChatsTab } from '../chat/ChatsTab'
import { Composer } from '../chat/Composer'
import { Conversation } from '../chat/Conversation'
import { useScopeSession, useSession } from '../chat/queries'
import { useStreamingAnswer } from '../chat/useStreamingAnswer'
import { useDocuments } from '../documents/queries'
import { SourcesPanel } from '../sources/SourcesPanel'
import { useUi } from './store'

export function Workspace() {
  const { sessionId } = useParams()
  const navigate = useNavigate()

  const leftOpen = useUi((state) => state.leftOpen)
  const setLeftOpen = useUi((state) => state.setLeftOpen)
  const sourcesOpen = useUi((state) => state.sourcesOpen)
  const setSourcesOpen = useUi((state) => state.setSourcesOpen)
  const scope = useUi((state) => state.scope)
  const setScope = useUi((state) => state.setScope)

  const documents = useDocuments().data ?? []
  const session = useSession(sessionId)
  const scopeSession = useScopeSession()

  useEffect(() => {
    setScope(session.data?.document_ids ?? null)
  }, [session.data?.document_ids, setScope])

  const { live, ask, dismiss } = useStreamingAnswer({
    sessionId,
    scope,
    onSessionStarted: (id) => navigate(`/app/c/${id}`, { replace: sessionId === undefined }),
  })

  const messages = session.data?.messages ?? []

  const shown = useMemo(() => {
    if (live && live.sources.length > 0) return { sources: live.sources, cited: live.cited }
    for (let index = messages.length - 1; index >= 0; index -= 1) {
      const message = messages[index]
      if (message?.role === 'assistant' && message.sources && message.sources.length > 0) {
        return { sources: message.sources, cited: citedIn(message.content) }
      }
    }
    return { sources: [], cited: [] }
  }, [live, messages])

  const ready = documents.filter((document) => document.status === 'Ready')
  const pending = documents.filter((document) => document.status === 'Pending')

  return (
    <div className="relative grid h-full min-h-0 grid-cols-1 lg:grid-cols-[1fr_20rem] xl:grid-cols-[17rem_1fr_22rem]">
      <div className="border-rule flex items-center justify-between border-b px-4 py-2 xl:hidden">
        <button
          type="button"
          onClick={() => setLeftOpen(!leftOpen)}
          aria-label="Toggle panel"
          className="label-xs text-ink-3 hover:text-ink"
        >
          ☰ Threads
        </button>
        <button
          type="button"
          onClick={() => setSourcesOpen(!sourcesOpen)}
          aria-pressed={sourcesOpen}
          className="label-xs text-ink-3 hover:text-ink lg:hidden"
        >
          Sources
        </button>
      </div>

      <nav
        data-open={leftOpen}
        className="border-rule bg-panel absolute inset-y-0 left-0 z-30 hidden min-h-0 w-[17rem] flex-col border-r shadow-xl data-[open=true]:flex xl:static xl:z-auto xl:flex xl:shadow-none"
      >
        <ChatsTab
          activeId={sessionId}
          documents={documents}
          onNewChat={() => {
            dismiss()
            setScope(null)
            navigate('/app')
          }}
        />
      </nav>

      <main className="flex min-h-0 flex-col">
        <Conversation
          title={session.data?.title ?? null}
          messages={messages}
          live={live}
          loading={session.isLoading}
          onRetry={(question) => void ask(question)}
        />
        <Composer
          disabled={documents.length === 0}
          busy={Boolean(live?.streaming)}
          documents={documents}
          scope={scope}
          onScopeChange={(next) => {
            setScope(next)
            if (sessionId) scopeSession.mutate({ id: sessionId, documentIds: next })
          }}
          blockedReason={
            documents.length === 0 ? 'Upload a document to start asking questions.' : null
          }
          notice={
            ready.length === 0 && pending.length > 0
              ? 'Nothing is searchable yet — your documents are still indexing.'
              : pending.length > 0
                ? `${pending.length} document${pending.length === 1 ? ' is' : 's are'} still indexing; only Ready documents are searched.`
                : null
          }
          onAsk={(question) => void ask(question)}
        />
      </main>

      <div
        data-open={sourcesOpen}
        className="bg-paper absolute inset-y-0 right-0 z-30 hidden min-h-0 w-[20rem] shadow-xl data-[open=true]:block lg:static lg:z-auto lg:block lg:w-auto lg:shadow-none"
      >
        <SourcesPanel sources={shown.sources} cited={shown.cited} />
      </div>
    </div>
  )
}

function citedIn(text: string): number[] {
  return [...new Set([...text.matchAll(/\[(\d+)\]/g)].map((match) => Number(match[1])))].sort(
    (a, b) => a - b,
  )
}
