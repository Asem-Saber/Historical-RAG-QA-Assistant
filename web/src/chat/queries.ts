import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import type { ChatSessionDetail, ChatSessionResponse } from '../api/types'

export const sessionsKey = ['sessions'] as const
export const sessionKey = (id: string) => ['session', id] as const

export function useSessions() {
  return useQuery({
    queryKey: sessionsKey,
    queryFn: () => api.get<ChatSessionResponse[]>('/chat/sessions?limit=100'),
  })
}

export function useSession(id: string | undefined) {
  return useQuery({
    queryKey: sessionKey(id ?? ''),
    queryFn: () => api.get<ChatSessionDetail>(`/chat/sessions/${id}`),
    enabled: Boolean(id),
  })
}

export function useRenameSession() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, title }: { id: string; title: string }) =>
      api.patch<ChatSessionResponse>(`/chat/sessions/${id}`, { title }),
    onSuccess: (_, { id }) => {
      void queryClient.invalidateQueries({ queryKey: sessionsKey })
      void queryClient.invalidateQueries({ queryKey: sessionKey(id) })
    },
  })
}

export function useScopeSession() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, documentIds }: { id: string; documentIds: string[] | null }) =>
      api.patch<ChatSessionResponse>(`/chat/sessions/${id}`, { document_ids: documentIds }),
    onSuccess: (_, { id }) => {
      void queryClient.invalidateQueries({ queryKey: sessionKey(id) })
    },
  })
}

export function useRememberSession() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, remember }: { id: string; remember: boolean }) =>
      api.patch<ChatSessionResponse>(`/chat/sessions/${id}`, { remember }),
    onSuccess: (_, { id }) => {
      void queryClient.invalidateQueries({ queryKey: sessionsKey })
      void queryClient.invalidateQueries({ queryKey: sessionKey(id) })
    },
  })
}

export function useDeleteSession() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (id: string) => api.delete(`/chat/sessions/${id}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: sessionsKey }),
  })
}
