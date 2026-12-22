import { Outlet } from 'react-router-dom'
import { useDocumentEvents } from '../documents/useDocumentEvents'
import { NavRail } from './NavRail'

export function AppShell() {
  useDocumentEvents(true)

  return (
    <div className="bg-paper grid h-screen grid-rows-[auto_1fr] overflow-hidden">
      <header className="border-rule flex items-center border-b px-5 py-4">
        <span className="font-read text-xl tracking-tight">
          Quire<span className="text-accent">.</span>
        </span>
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
