import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useRef, useState } from 'react'
import { ApiError, api } from '../api/client'
import { streamEvents } from '../api/sse'
import type {
  ChatSessionDetail,
  DoneEvent,
  ErrorEvent,
  SourceResponse,
  SourcesEvent,
  StartEvent,
  TokenEvent,
} from '../api/types'
import { sessionKey, sessionsKey } from './queries'

export interface LiveTurn {
  question: string
  text: string
  sources: SourceResponse[]
  cited: number[]
  grounded: boolean | null
  streaming: boolean
  error: string | null
}

const BLANK: Omit<LiveTurn, 'question'> = {
  text: '',
  sources: [],
  cited: [],
  grounded: null,
  streaming: true,
  error: null,
}

interface Options {
  sessionId: string | undefined
  scope: string[] | null
  onSessionStarted: (sessionId: string) => void
}

export function useStreamingAnswer({ sessionId, scope, onSessionStarted }: Options) {
  const queryClient = useQueryClient()
  const [live, setLive] = useState<LiveTurn | null>(null)
  const controller = useRef<AbortController | null>(null)

  const ask = useCallback(
    async (question: string) => {
      controller.current?.abort()
      const abort = new AbortController()
      controller.current = abort

      setLive({ question, ...BLANK })
      let landed = sessionId

      try {
        const stream = streamEvents({
          path: '/chat/stream',
          body: {
            question,
            document_ids: scope,
            ...(sessionId ? { session_id: sessionId } : {}),
          },
          signal: abort.signal,
        })

        for await (const frame of stream) {
          if (frame.event === 'start') {
            const payload = JSON.parse(frame.data) as StartEvent
            landed = payload.session_id
            void queryClient.invalidateQueries({ queryKey: sessionsKey })
            if (payload.session_id !== sessionId) onSessionStarted(payload.session_id)
          } else if (frame.event === 'sources') {
            const payload = JSON.parse(frame.data) as SourcesEvent
            setLive((current) => (current ? { ...current, sources: payload.sources } : current))
          } else if (frame.event === 'token') {
            const payload = JSON.parse(frame.data) as TokenEvent
            setLive((current) =>
              current ? { ...current, text: current.text + payload.text } : current,
            )
          } else if (frame.event === 'done') {
            const payload = JSON.parse(frame.data) as DoneEvent
            setLive((current) =>
              current
                ? {
                    ...current,
                    cited: payload.cited,
                    grounded: payload.grounded,
                    streaming: false,
                  }
                : current,
            )
          } else if (frame.event === 'error') {
            const payload = JSON.parse(frame.data) as ErrorEvent
            setLive((current) =>
              current ? { ...current, streaming: false, error: payload.detail } : current,
            )
            return
          }
        }
      } catch (caught) {
        if (abort.signal.aborted) return
        setLive((current) =>
          current
            ? {
                ...current,
                streaming: false,
                error:
                  caught instanceof ApiError
                    ? caught.message
                    : 'the answer could not be streamed',
              }
            : current,
        )
        return
      }

      // The server is authoritative: once it has stored the turn, drop the buffer.
      // Fetch first, then swap cache and buffer in one tick so the answer never
      // appears twice between renders.
      if (landed) {
        const fresh = await api.get<ChatSessionDetail>(`/chat/sessions/${landed}`)
        // Buffer first, then cache: the reverse order can paint the answer twice.
        setLive(null)
        queryClient.setQueryData(sessionKey(landed), fresh)
      } else {
        setLive(null)
      }
    },
    [sessionId, scope, queryClient, onSessionStarted],
  )

  const dismiss = useCallback(() => {
    controller.current?.abort()
    setLive(null)
  }, [])

  return { live, ask, dismiss }
}
