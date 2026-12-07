import * as Menu from '@radix-ui/react-dropdown-menu'
import { useState } from 'react'
import { NavLink } from 'react-router-dom'
import type { DocumentResponse } from '../api/types'
import { useDeleteSession, useRenameSession, useSessions } from './queries'

function scopeLabel(documentIds: string[] | null | undefined): string {
  if (!documentIds) return 'all documents'
  return `${documentIds.length} document${documentIds.length === 1 ? '' : 's'}`
}

interface Props {
  activeId: string | undefined
  documents: DocumentResponse[]
  onNewChat: () => void
}

export function ChatsTab({ activeId, documents, onNewChat }: Props) {
  const { data, isLoading } = useSessions()
  const rename = useRenameSession()
  const remove = useDeleteSession()
  const [renaming, setRenaming] = useState<string | null>(null)

  const pending = documents.filter((document) => document.status === 'Pending').length
  const failed = documents.filter((document) => document.status === 'Failed').length
  const sessions = data ?? []

  return (
    <div className="flex h-full flex-col">
      <div className="border-rule flex items-center justify-between gap-2 border-b px-4 py-3">
        <p className="label-xs text-ink-3">
          {sessions.length} thread{sessions.length === 1 ? '' : 's'}
        </p>
        <button type="button" onClick={onNewChat} className="label-xs text-accent">
          + New chat
        </button>
      </div>

      {pending > 0 || failed > 0 ? (
        <p className="border-rule font-mono text-ink-3 border-b px-4 py-2 text-[0.6875rem]">
          {pending > 0 ? (
            <span className="text-warn">
              <span className="bg-warn/70 mr-1.5 inline-block h-1 w-1 animate-pulse rounded-full align-middle" />
              {pending} indexing
            </span>
          ) : null}
          {pending > 0 && failed > 0 ? ' · ' : null}
          {failed > 0 ? <span className="text-bad">{failed} failed</span> : null}
        </p>
      ) : null}

      {isLoading ? (
        <p className="text-ink-3 px-4 py-6 text-sm">Loading…</p>
      ) : sessions.length === 0 ? (
        <div className="px-4 py-8">
          <p className="font-read text-ink-2 text-lg leading-snug">No threads yet.</p>
          <p className="text-ink-3 mt-2 text-sm">Ask a question and one starts itself.</p>
        </div>
      ) : (
        <ul className="flex-1 overflow-y-auto">
          {sessions.map((session) => (
            <li key={session.id} className="border-rule group relative border-b">
              {renaming === session.id ? (
                <form
                  onSubmit={(event) => {
                    event.preventDefault()
                    const field = new FormData(event.currentTarget).get('title')
                    const title = typeof field === 'string' ? field.trim() : ''
                    if (title) rename.mutate({ id: session.id, title })
                    setRenaming(null)
                  }}
                  className="px-4 py-3"
                >
                  <input
                    name="title"
                    defaultValue={session.title}
                    aria-label="Thread title"
                    // biome-ignore lint/a11y/noAutofocus: the rename menu item opens this field
                    autoFocus
                    onBlur={() => setRenaming(null)}
                    className="border-accent w-full border-b bg-transparent text-[0.8125rem] outline-none"
                  />
                </form>
              ) : (
                <NavLink
                  to={`/app/c/${session.id}`}
                  className={({ isActive }) =>
                    `hover:bg-raise/50 block px-4 py-3 pr-9 transition-colors duration-150 ${
                      isActive || session.id === activeId
                        ? 'bg-raise border-accent border-l-2 pl-[0.875rem]'
                        : ''
                    }`
                  }
                >
                  <span className="block truncate text-[0.8125rem]">{session.title}</span>
                  <span className="font-mono text-ink-3 mt-1 block text-[0.625rem]">
                    {scopeLabel(session.document_ids)}
                  </span>
                </NavLink>
              )}

              <Menu.Root>
                <Menu.Trigger
                  aria-label={`Actions for ${session.title}`}
                  className="label-xs text-ink-3 hover:text-ink absolute top-3 right-2 px-1 opacity-0 transition-opacity duration-150 group-hover:opacity-100 focus-visible:opacity-100 data-[state=open]:opacity-100"
                >
                  •••
                </Menu.Trigger>
                <Menu.Portal>
                  <Menu.Content
                    align="end"
                    sideOffset={4}
                    className="bg-paper border-ink/15 z-40 min-w-36 border py-1 shadow-[0_16px_36px_-20px_rgba(26,23,20,0.5)]"
                  >
                    <Menu.Item
                      onSelect={() => setRenaming(session.id)}
                      className="label-xs hover:bg-raise cursor-pointer px-3 py-2 outline-none"
                    >
                      Rename
                    </Menu.Item>
                    <Menu.Item
                      onSelect={() => remove.mutate(session.id)}
                      className="label-xs text-bad hover:bg-bad-soft cursor-pointer px-3 py-2 outline-none"
                    >
                      Delete
                    </Menu.Item>
                  </Menu.Content>
                </Menu.Portal>
              </Menu.Root>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
