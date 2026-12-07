import { useEffect, useRef } from 'react'
import type { ChatMessageResponse } from '../api/types'
import { Spinner } from '../ui/Spinner'
import { Answer } from './Answer'
import type { LiveTurn } from './useStreamingAnswer'

interface Props {
  title: string | null
  messages: ChatMessageResponse[]
  live: LiveTurn | null
  loading: boolean
  onRetry: (question: string) => void
}

export function Conversation({ title, messages, live, loading, onRetry }: Props) {
  const tail = useRef<HTMLDivElement>(null)

  useEffect(() => {
    tail.current?.scrollIntoView({ block: 'end' })
  }, [])

  // A thread that is still loading must never replace an answer already streaming.
  if (loading && live === null) {
    return (
      <div className="flex flex-1 items-center justify-center">
        <Spinner label="Loading the thread" />
      </div>
    )
  }

  if (messages.length === 0 && live === null) {
    return <Empty />
  }

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="mx-auto w-full max-w-[72ch] px-8 py-10">
        {title ? (
          <h1 className="font-read border-rule mb-10 border-b pb-4 text-2xl font-light">
            {title}
          </h1>
        ) : null}

        <div className="flex flex-col gap-10">
          {messages.map((message) => {
            if (message.role === 'user') {
              return <Question key={message.id} text={message.content} />
            }

            // An answer stored with no sources is the refusal, not a real answer.
            const ungrounded = Array.isArray(message.sources) && message.sources.length === 0
            const count = message.sources?.length ?? 0

            return (
              <section key={message.id} className="rise">
                <Answer
                  text={message.content}
                  sources={message.sources ?? []}
                  muted={ungrounded}
                />
                {ungrounded ? <NotGrounded /> : null}
                {count > 0 ? (
                  <p className="text-ink-3 font-mono mt-3 text-[0.6875rem]">
                    {count} source{count === 1 ? '' : 's'}
                  </p>
                ) : null}
              </section>
            )
          })}

          {live ? (
            <>
              {alreadyStored(messages, live.question) ? null : (
                <Question text={live.question} />
              )}
              <section className="rise">
                {live.error ? (
                  <div className="border-bad/35 bg-bad-soft/60 border p-4">
                    <p className="font-ui text-bad text-sm">{live.error}</p>
                    <button
                      type="button"
                      onClick={() => onRetry(live.question)}
                      className="label-xs text-bad mt-3 underline underline-offset-4"
                    >
                      Ask again
                    </button>
                  </div>
                ) : live.text === '' ? (
                  <Spinner label="Reading your documents" />
                ) : (
                  <>
                    <Answer
                      text={live.text}
                      sources={live.sources}
                      streaming={live.streaming}
                      muted={live.grounded === false}
                    />
                    {live.grounded === false ? <NotGrounded /> : null}
                  </>
                )}
              </section>
            </>
          ) : null}
        </div>

        <div ref={tail} className="h-px" />
      </div>
    </div>
  )
}

// The session refetch can land while the answer is still streaming, which would
// otherwise show the question once from the server and once from the buffer.
function alreadyStored(messages: ChatMessageResponse[], question: string): boolean {
  const last = messages.at(-1)
  return last?.role === 'user' && last.content === question
}

function Question({ text }: { text: string }) {
  return (
    <section>
      <p className="label-xs text-ink-3 mb-2">You asked</p>
      <p className="font-read border-accent/35 border-l-2 pl-4 text-[1.0625rem] leading-relaxed">
        {text}
      </p>
    </section>
  )
}

function NotGrounded() {
  return (
    <p className="border-rule text-ink-3 mt-4 border-l-2 pl-4 text-sm">
      Nothing in the selected documents answered this. Try widening the document selection in
      the Docs tab, or ask it another way.
    </p>
  )
}

function Empty() {
  return (
    <div className="flex flex-1 items-center justify-center px-8">
      <div className="rise max-w-[46ch] text-center">
        <p className="label-xs text-ink-3">A new thread</p>
        <h2 className="font-read mt-4 text-3xl leading-tight font-light">
          What do you want to know?
        </h2>
        <p className="font-read text-ink-2 mt-4 text-lg leading-relaxed">
          Questions are answered from your indexed documents alone. Every claim comes back with
          the page it was taken from.
        </p>
      </div>
    </div>
  )
}
