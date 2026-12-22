import { useEffect, useRef, useState } from 'react'
import type { DocumentResponse } from '../api/types'

interface Props {
  documents: DocumentResponse[]
  scope: string[] | null
  onChange: (scope: string[] | null) => void
}

export function ScopePicker({ documents, scope, onChange }: Props) {
  const [open, setOpen] = useState(false)
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    function away(event: MouseEvent) {
      if (!box.current?.contains(event.target as Node)) setOpen(false)
    }
    function dismiss(event: KeyboardEvent) {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', away)
    document.addEventListener('keydown', dismiss)
    return () => {
      document.removeEventListener('mousedown', away)
      document.removeEventListener('keydown', dismiss)
    }
  }, [open])

  const ids = documents.map((document) => document.id)
  const chosen = scope ?? ids
  const inScope = (id: string) => chosen.includes(id)

  function toggle(id: string) {
    const next = inScope(id) ? chosen.filter((other) => other !== id) : [...chosen, id]
    // Everything selected is the same as no scope at all, and the API wants null.
    onChange(next.length === 0 || next.length === ids.length ? null : next)
  }

  return (
    <div ref={box} className="relative">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        disabled={documents.length === 0}
        className="label-xs text-ink-3 hover:text-ink border-rule hover:border-ink-3 border px-2.5 py-1 transition-colors duration-150 disabled:opacity-40"
      >
        {scope === null ? 'All documents' : `${scope.length} of ${documents.length}`}
      </button>

      {open ? (
        <div className="border-rule bg-panel absolute bottom-full left-0 z-40 mb-2 max-h-72 w-72 overflow-y-auto border shadow-xl">
          <div className="border-rule flex items-center justify-between border-b px-3 py-2">
            <span className="label-xs text-ink-3">Search in</span>
            <button
              type="button"
              onClick={() => onChange(null)}
              className="label-xs text-accent disabled:opacity-35"
              disabled={scope === null}
            >
              All
            </button>
          </div>

          <ul>
            {documents.map((document) => (
              <li key={document.id}>
                <label className="hover:bg-raise/60 flex cursor-pointer items-start gap-2.5 px-3 py-2">
                  <input
                    type="checkbox"
                    checked={inScope(document.id)}
                    onChange={() => toggle(document.id)}
                    className="accent-accent mt-0.5 h-3.5 w-3.5 shrink-0"
                    aria-label={`Search ${document.filename}`}
                  />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[0.8125rem]" title={document.filename}>
                      {document.filename}
                    </span>
                    <span className="font-mono text-ink-3 text-[0.625rem]">
                      {document.status === 'Ready'
                        ? `${document.chunk_count} chunks`
                        : document.status.toLowerCase()}
                    </span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  )
}
