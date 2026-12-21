import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import type { DeletedEvent, DocumentResponse, StatusEvent, UploadResponse } from '../api/types'

export const documentsKey = ['documents'] as const

export function applyStatus(
  documents: DocumentResponse[] | undefined,
  event: StatusEvent,
): DocumentResponse[] | undefined {
  if (!documents) return documents
  let touched = false

  const next = documents.map((document) => {
    if (document.id !== event.document_id) return document
    if (
      document.status === event.status &&
      document.chunk_count === event.chunk_count &&
      (document.error_message ?? null) === event.error_message
    ) {
      return document
    }
    touched = true
    return {
      ...document,
      status: event.status,
      chunk_count: event.chunk_count,
      error_message: event.error_message,
    }
  })

  return touched ? next : documents
}

export function applyDeleted(
  documents: DocumentResponse[] | undefined,
  event: DeletedEvent,
): DocumentResponse[] | undefined {
  if (!documents) return documents
  const next = documents.filter((document) => document.id !== event.document_id)
  return next.length === documents.length ? documents : next
}

export const documentsQuery = {
  queryKey: documentsKey,
  queryFn: () => api.get<DocumentResponse[]>('/documents?limit=100'),
  staleTime: 30_000,
}

export function useDocuments() {
  return useQuery(documentsQuery)
}

export function useUploadDocument() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (file: File) => api.upload<UploadResponse>('/documents', file),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: documentsKey }),
  })
}

export function useReingestDocument() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => api.post<UploadResponse>(`/documents/${id}/reingest`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: documentsKey }),
  })
}

export function useDeleteDocument() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => api.delete(`/documents/${id}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: documentsKey }),
  })
}

export function assetPath(documentId: string, key: string): string {
  return `/documents/${documentId}/assets/${key.split('/').map(encodeURIComponent).join('/')}`
}
