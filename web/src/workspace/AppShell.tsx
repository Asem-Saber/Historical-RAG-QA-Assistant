import { Outlet } from 'react-router-dom'
import { useAuth } from '../auth/AuthProvider'
import { useDocumentEvents } from '../documents/useDocumentEvents'
import { NavRail } from './NavRail'

export function AppShell() {
  const { user, signOut } = useAuth()

  useDocumentEvents(true)

  return (
    <div className="bg-paper grid h-screen grid-rows-[auto_1fr] overflow-hidden">
      <header className="border-rule flex items-center justify-between gap-4 border-b px-4 py-2.5">
        <span className="font-read text-lg tracking-tight">
          Quire<span className="text-accent">.</span>
        </span>

        <div className="flex items-center gap-4">
          <span className="font-mono text-ink-3 hidden text-[0.6875rem] sm:inline">
            {user?.username}
          </span>
          <button
            type="button"
            onClick={signOut}
            className="label-xs text-ink-3 hover:text-ink"
          >
            Sign out
          </button>
        </div>
      </header>

      <div className="flex min-h-0 flex-col md:flex-row">
        <NavRail />
        <div className="min-h-0 min-w-0 flex-1">
          <Outlet />
        </div>
      </div>
    </div>
  )
}
