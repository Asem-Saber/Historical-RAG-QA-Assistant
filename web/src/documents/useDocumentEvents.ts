import { useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { subscribe } from '../api/sse'
import type { DeletedEvent, DocumentResponse, StatusEvent } from '../api/types'
import { applyDeleted, applyStatus, documentsKey, documentsQuery } from './queries'

export function useDocumentEvents(enabled: boolean): void {
  const queryClient = useQueryClient()

  useEffect(() => {
    if (!enabled) return
    const controller = new AbortController()

    // The stream sends the full state on connect, which can land before the
    // list query does. Serialise the events behind it so none is dropped.
    let queue: Promise<unknown> = Promise.resolve()
    const patch = (update: (current: DocumentResponse[]) => DocumentResponse[] | undefined) => {
      queue = queue
        .then(() => queryClient.ensureQueryData(documentsQuery))
        .then((current) => queryClient.setQueryData(documentsKey, update(current)))
        .catch(() => undefined)
    }

    void subscribe(
      { path: '/documents/events', signal: controller.signal },
      {
        onEvent: ({ event, data }) => {
          if (event === 'status') {
            const payload = JSON.parse(data) as StatusEvent
            patch((current) => {
              // A status event carries no filename or size, so a document the
              // list has never seen has to be fetched rather than patched in.
              if (!current.some((document) => document.id === payload.document_id)) {
                void queryClient.invalidateQueries({ queryKey: documentsKey })
                return current
              }
              return applyStatus(current, payload)
            })
          } else if (event === 'deleted') {
            const payload = JSON.parse(data) as DeletedEvent
            patch((current) => applyDeleted(current, payload))
          }
        },
        // The gap between drops is invisible to the stream, so resync once.
        onReopen: () => {
          void queryClient.invalidateQueries({ queryKey: documentsKey })
        },
      },
    )

    return () => controller.abort()
  }, [enabled, queryClient])
}
