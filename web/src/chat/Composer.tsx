import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from 'react'
import type { DocumentResponse } from '../api/types'
import { ScopePicker } from './ScopePicker'

interface Props {
  disabled: boolean
  busy: boolean
  notice: string | null
  blockedReason: string | null
  documents: DocumentResponse[]
  scope: string[] | null
  onScopeChange: (scope: string[] | null) => void
  onAsk: (question: string) => void
}

export function Composer({
  disabled,
  busy,
  notice,
  blockedReason,
  documents,
  scope,
  onScopeChange,
  onAsk,
}: Props) {
  const [value, setValue] = useState('')
  const field = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    const node = field.current
    if (!node) return
    node.style.height = 'auto'
    node.style.height = `${Math.min(node.scrollHeight, 200)}px`
  }, [])

  function submit(event?: FormEvent) {
    event?.preventDefault()
    const question = value.trim()
    if (!question || disabled || busy) return
    onAsk(question)
    setValue('')
    if (field.current) field.current.style.height = 'auto'
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      submit()
    }
  }

  return (
    <form
      onSubmit={submit}
      className="border-rule bg-paper/90 border-t px-8 py-5 backdrop-blur"
    >
      <div className="mx-auto w-full max-w-[72ch]">
        {blockedReason ? (
          <p className="label-xs text-ink-3 mb-3">{blockedReason}</p>
        ) : notice ? (
          <p className="label-xs text-warn mb-3">{notice}</p>
        ) : null}

        <div className="focus-within:border-accent border-rule flex items-end gap-4 border-b transition-colors duration-150">
          <textarea
            ref={field}
            rows={1}
            value={value}
            disabled={disabled}
            aria-label="Ask about your documents"
            onChange={(event) => {
              setValue(event.target.value)
              const node = event.target
              node.style.height = 'auto'
              node.style.height = `${Math.min(node.scrollHeight, 200)}px`
            }}
            onKeyDown={onKeyDown}
            className="font-read max-h-[200px] flex-1 resize-none bg-transparent py-3 text-[1.0625rem] leading-relaxed outline-none disabled:cursor-not-allowed"
          />
          <button
            type="submit"
            disabled={disabled || busy || value.trim() === ''}
            className="label-xs text-accent mb-3 shrink-0 disabled:opacity-35"
          >
            {busy ? 'Asking…' : 'Ask'}
          </button>
        </div>

        <div className="mt-2 flex items-center justify-between gap-4">
          <p className="text-ink-3/80 font-mono text-[0.6875rem]">
            Enter to send · Shift + Enter for a new line
          </p>
          <ScopePicker documents={documents} scope={scope} onChange={onScopeChange} />
        </div>
      </div>
    </form>
  )
}
