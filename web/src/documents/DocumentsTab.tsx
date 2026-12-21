import { useState } from 'react'
import { ApiError } from '../api/client'
import type { DocumentResponse, DocumentStatus } from '../api/types'
import { Button } from '../ui/Button'
import { useUi } from '../workspace/store'
import { useDeleteDocument, useDocuments, useReingestDocument } from './queries'
import { StatusBadge } from './StatusBadge'
import { UploadDialog } from './UploadDialog'

interface Props {
  onScopeChange: (scope: string[] | null) => void
}

export function DocumentsTab({ onScopeChange }: Props) {
  const { data, isLoading } = useDocuments()
  const remove = useDeleteDocument()
  const rebuild = useReingestDocument()
  const scope = useUi((state) => state.scope)
  const toggleInScope = useUi((state) => state.toggleInScope)
  const [adding, setAdding] = useState(false)

  const documents = data ?? []
  const ids = documents.map((document) => document.id)
  const inScope = (id: string) => scope === null || scope.includes(id)
  const starting = rebuild.isPending ? rebuild.variables : null

  const faultOn = (id: string) => {
    if (!rebuild.isError || rebuild.variables !== id) return null
    return rebuild.error instanceof ApiError
      ? rebuild.error.message
      : 'could not start a rebuild'
  }

  return (
    <div className="flex h-full flex-col">
      <div className="border-rule flex items-center justify-between gap-2 border-b px-4 py-3">
        <p className="label-xs text-ink-3">
          {scope === null ? 'Searching everything' : `Searching ${scope.length}`}
        </p>
        <Button variant="quiet" onClick={() => setAdding(true)}>
          Add
        </Button>
      </div>

      {isLoading ? (
        <p className="text-ink-3 px-4 py-6 text-sm">Loading…</p>
      ) : documents.length === 0 ? (
        <div className="px-4 py-8">
          <p className="font-read text-ink-2 text-lg leading-snug">Nothing indexed yet.</p>
          <p className="text-ink-3 mt-2 text-sm">
            Add a PDF and Quire will parse it, chunk it and index it. You can keep working while
            it runs.
          </p>
        </div>
      ) : (
        <ul className="flex-1 overflow-y-auto">
          {documents.map((document) => (
            <li
              key={document.id}
              className="border-rule hover:bg-raise/50 group border-b px-4 py-3 transition-colors duration-150"
            >
              <label className="flex cursor-pointer items-start gap-3">
                <input
                  type="checkbox"
                  checked={inScope(document.id)}
                  onChange={() => onScopeChange(toggleInScope(document.id, ids))}
                  className="accent-accent mt-1 h-3.5 w-3.5 shrink-0"
                  aria-label={`Search ${document.filename}`}
                />

                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[0.8125rem]" title={document.filename}>
                    {document.filename}
                  </span>

                  <span className="mt-1.5 flex items-center gap-2">
                    <StatusBadge
                      status={document.status as DocumentStatus}
                      title={document.error_message}
                    />
                    <span className="font-mono text-ink-3 text-[0.625rem]">
                      {chunkLabel(document)}
                    </span>
                  </span>
                </span>
              </label>

              <div className="mt-2 ml-6.5 flex items-center gap-4 opacity-0 transition-opacity duration-150 group-hover:opacity-100 focus-within:opacity-100">
                <button
                  type="button"
                  onClick={() => rebuild.mutate(document.id)}
                  disabled={starting === document.id}
                  className="label-xs text-ink-3 hover:text-accent disabled:cursor-default disabled:hover:text-ink-3"
                >
                  {starting === document.id ? 'Starting…' : 'Rebuild'}
                </button>
                <button
                  type="button"
                  onClick={() => remove.mutate(document.id)}
                  className="label-xs text-ink-3 hover:text-bad"
                >
                  Remove
                </button>
              </div>

              {faultOn(document.id) ? (
                <p className="text-bad font-ui mt-1.5 ml-6.5 text-xs">{faultOn(document.id)}</p>
              ) : null}
            </li>
          ))}
        </ul>
      )}

      <UploadDialog
        open={adding}
        onOpenChange={setAdding}
        onUploaded={(id) => {
          if (scope !== null && !scope.includes(id)) onScopeChange([...scope, id])
        }}
      />
    </div>
  )
}

function chunkLabel(document: DocumentResponse): string {
  if (document.status === 'Failed') return 'not searchable'
  if (document.chunk_count > 0) return `${document.chunk_count} chunks`
  return `${Math.max(1, Math.round(document.file_size / 1024))} KB`
}
