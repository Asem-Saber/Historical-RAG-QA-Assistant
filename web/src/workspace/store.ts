import { create } from 'zustand'

interface UiState {
  leftOpen: boolean
  sourcesOpen: boolean
  activeCitation: number | null
  scope: string[] | null
  setLeftOpen: (open: boolean) => void
  setSourcesOpen: (open: boolean) => void
  setActiveCitation: (number: number | null) => void
  setScope: (scope: string[] | null) => void
  toggleInScope: (documentId: string, all: string[]) => string[] | null
}

export const useUi = create<UiState>((set, get) => ({
  leftOpen: false,
  sourcesOpen: false,
  activeCitation: null,
  scope: null,
  setLeftOpen: (leftOpen) => set({ leftOpen }),
  setSourcesOpen: (sourcesOpen) => set({ sourcesOpen }),
  setActiveCitation: (activeCitation) => set({ activeCitation }),
  setScope: (scope) => set({ scope: scope && scope.length > 0 ? scope : null }),
  toggleInScope: (documentId, all) => {
    const current = get().scope ?? all
    const next = current.includes(documentId)
      ? current.filter((id) => id !== documentId)
      : [...current, documentId]
    const scope = next.length === 0 || next.length === all.length ? null : next
    set({ scope })
    return scope
  },
}))
