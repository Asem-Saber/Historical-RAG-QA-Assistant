import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import type { ChunkPage } from '../api/types'

export function useChunks(documentId: string | null) {
  return useQuery({
    queryKey: ['chunks', documentId ?? ''] as const,
    queryFn: () => api.get<ChunkPage>(`/documents/${documentId}/chunks?limit=200`),
    enabled: documentId !== null,
    staleTime: 60_000,
  })
}

export function fetchRaw(documentId: string): Promise<Blob> {
  return api.blob(`/documents/${documentId}/assets/raw.pdf`)
}
