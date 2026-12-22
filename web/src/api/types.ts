import type { components } from './schema'

type S = components['schemas']

export type TokenResponse = S['TokenResponse']
export type UserResponse = S['UserResponse']
export type DocumentResponse = S['DocumentResponse']
export type UploadResponse = S['UploadResponse']
export type SourceResponse = S['SourceResponse']
export type ChatRequest = S['ChatRequest']
export type ChatResponse = S['ChatResponse']
export type ChatMessageResponse = S['ChatMessageResponse']
export type ChatSessionResponse = S['ChatSessionResponse']
export type ChatSessionDetail = S['ChatSessionDetail']
export type ChunkPage = S['ChunkPage']
export type ChunkResponse = S['ChunkResponse']

export type DocumentStatus = 'Pending' | 'Ready' | 'Failed'

export interface StatusEvent {
  document_id: string
  status: DocumentStatus
  chunk_count: number
  error_message: string | null
}

export interface DeletedEvent {
  document_id: string
}

export interface StartEvent {
  session_id: string
  title: string
}

export interface SourcesEvent {
  sources: SourceResponse[]
}

export interface TokenEvent {
  text: string
}

export interface DoneEvent {
  grounded: boolean
  model: string
  usage: Record<string, unknown>
  cited: number[]
}

export interface ErrorEvent {
  detail: string
}
