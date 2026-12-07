import { create } from 'zustand'

type Tab = 'chats' | 'docs'

interface UiState {
  tab: Tab
  leftOpen: boolean
  sourcesOpen: boolean
  activeCitation: number | null
  scope: string[] | null
  setTab: (tab: Tab) => void
  setLeftOpen: (open: boolean) => void
  setSourcesOpen: (open: boolean) => void
  setActiveCitation: (number: number | null) => void
  setScope: (scope: string[] | null) => void
  toggleInScope: (documentId: string, all: string[]) => string[] | null
}

export const useUi = create<UiState>((set, get) => ({
  tab: 'chats',
  leftOpen: false,
  sourcesOpen: false,
  activeCitation: null,
  scope: null,
  setTab: (tab) => set({ tab }),
  setLeftOpen: (leftOpen) => set({ leftOpen }),
  setSourcesOpen: (sourcesOpen) => set({ sourcesOpen }),
  setActiveCitation: (activeCitation) => set({ activeCitation }),
  setScope: (scope) => set({ scope: scope && scope.length > 0 ? scope : null }),
  toggleInScope: (documentId, all) => {
    const current = get().scope ?? all
    const next = current.includes(documentId)
      ? current.filter((id) => id !== documentId)
      : [...current, documentId]
    // Everything selected is the same as no scope at all, and the API wants null.
    const scope = next.length === 0 || next.length === all.length ? null : next
    set({ scope })
    return scope
  },
}))
