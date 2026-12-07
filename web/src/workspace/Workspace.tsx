import { useEffect, useMemo } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useAuth } from '../auth/AuthProvider'
import { ChatsTab } from '../chat/ChatsTab'
import { Composer } from '../chat/Composer'
import { Conversation } from '../chat/Conversation'
import { MemoryToggle } from '../chat/MemoryToggle'
import { useRememberSession, useScopeSession, useSession } from '../chat/queries'
import { useStreamingAnswer } from '../chat/useStreamingAnswer'
import { DocumentsTab } from '../documents/DocumentsTab'
import { useDocuments } from '../documents/queries'
import { useDocumentEvents } from '../documents/useDocumentEvents'
import { SourcesPanel } from '../sources/SourcesPanel'
import { useUi } from './store'

export function Workspace() {
  const { sessionId } = useParams()
  const navigate = useNavigate()
  const { user, signOut } = useAuth()

  const tab = useUi((state) => state.tab)
  const setTab = useUi((state) => state.setTab)
  const leftOpen = useUi((state) => state.leftOpen)
  const setLeftOpen = useUi((state) => state.setLeftOpen)
  const sourcesOpen = useUi((state) => state.sourcesOpen)
  const setSourcesOpen = useUi((state) => state.setSourcesOpen)
  const scope = useUi((state) => state.scope)
  const setScope = useUi((state) => state.setScope)

  useDocumentEvents(true)
  const documents = useDocuments().data ?? []
  const session = useSession(sessionId)
  const scopeSession = useScopeSession()
  const remember = useRememberSession()

  // The session is the authority on its own scope; adopt it when the thread changes.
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
    <div className="bg-paper grid h-screen grid-rows-[auto_1fr] overflow-hidden">
      <header className="border-rule flex items-center justify-between gap-4 border-b px-4 py-2.5">
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={() => setLeftOpen(!leftOpen)}
            aria-label="Toggle panel"
            className="label-xs text-ink-3 hover:text-ink xl:hidden"
          >
            ☰
          </button>
          <span className="font-read text-lg tracking-tight">
            Quire<span className="text-accent">.</span>
          </span>
        </div>

        <div className="flex items-center gap-4">
          <button
            type="button"
            onClick={() => setSourcesOpen(!sourcesOpen)}
            aria-pressed={sourcesOpen}
            className="label-xs text-ink-3 hover:text-ink lg:hidden"
          >
            Sources
          </button>
          <span className="font-mono text-ink-3 hidden text-[0.6875rem] sm:inline">
            {user?.email}
          </span>
          <button
            type="button"
            onClick={signOut}
            className="label-xs text-ink-3 hover:text-ink"
          >
            Sign out
          </button>
        </div>
      </header>

      {/* Relative so an overlay panel spans this row and leaves the header reachable. */}
      <div className="relative grid min-h-0 grid-cols-1 lg:grid-cols-[1fr_20rem] xl:grid-cols-[19rem_1fr_22rem]">
        <nav
          data-open={leftOpen}
          className="border-rule bg-panel absolute inset-y-0 left-0 z-30 hidden min-h-0 w-[19rem] flex-col border-r shadow-xl data-[open=true]:flex xl:static xl:z-auto xl:flex xl:shadow-none"
        >
          <div className="border-rule flex border-b">
            {(['chats', 'docs'] as const).map((name) => (
              <button
                key={name}
                type="button"
                onClick={() => setTab(name)}
                aria-current={tab === name}
                className={`label-xs flex-1 border-b-2 px-4 py-3 transition-colors duration-150 ${
                  tab === name
                    ? 'border-accent text-ink'
                    : 'text-ink-3 hover:text-ink border-transparent'
                }`}
              >
                {name === 'chats' ? 'Chats' : 'Docs'}
              </button>
            ))}
          </div>

          <div className="min-h-0 flex-1">
            {tab === 'chats' ? (
              <ChatsTab
                activeId={sessionId}
                documents={documents}
                onNewChat={() => {
                  dismiss()
                  setScope(null)
                  navigate('/app')
                }}
              />
            ) : (
              <DocumentsTab
                onScopeChange={(next) => {
                  if (sessionId) scopeSession.mutate({ id: sessionId, documentIds: next })
                }}
              />
            )}
          </div>
        </nav>

        <main className="flex min-h-0 flex-col">
          <Conversation
            title={session.data?.title ?? null}
            messages={messages}
            live={live}
            loading={session.isLoading}
            onRetry={(question) => void ask(question)}
            memory={
              sessionId ? (
                <MemoryToggle
                  remember={session.data?.remember ?? false}
                  busy={remember.isPending}
                  onChange={(next) => remember.mutate({ id: sessionId, remember: next })}
                />
              ) : null
            }
          />
          <Composer
            disabled={documents.length === 0}
            busy={Boolean(live?.streaming)}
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
          // min-h-0 or a long list stretches the row past the viewport, which
          // the shell clips — taking the composer with it.
          className="bg-paper absolute inset-y-0 right-0 z-30 hidden min-h-0 w-[20rem] shadow-xl data-[open=true]:block lg:static lg:z-auto lg:block lg:w-auto lg:shadow-none"
        >
          <SourcesPanel sources={shown.sources} cited={shown.cited} />
        </div>
      </div>
    </div>
  )
}

function citedIn(text: string): number[] {
  return [...new Set([...text.matchAll(/\[(\d+)\]/g)].map((match) => Number(match[1])))].sort(
    (a, b) => a - b,
  )
}
