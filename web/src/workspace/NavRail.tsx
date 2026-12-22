import { Link, useMatch } from 'react-router-dom'
import { useAuth } from '../auth/AuthProvider'
import { Icon } from './Icon'

export function NavRail() {
  const { user, signOut } = useAuth()
  const atChat = useMatch('/app')
  const atThread = useMatch('/app/c/*')
  const atUpload = useMatch('/app/upload')
  const atQuality = useMatch('/app/quality')

  const sections = [
    {
      to: '/app',
      label: 'Chat',
      icon: 'chat',
      active: atChat !== null || atThread !== null,
    },
    { to: '/app/upload', label: 'Upload', icon: 'upload', active: atUpload !== null },
    { to: '/app/quality', label: 'Quality', icon: 'quality', active: atQuality !== null },
  ] as const

  return (
    <nav
      aria-label="Sections"
      className="border-rule bg-panel flex shrink-0 items-center gap-1 border-b px-2 py-2 md:w-[12.5rem] md:flex-col md:items-stretch md:gap-2 md:border-r md:border-b-0 md:px-4 md:py-7"
    >
      <p className="label-xs text-ink-3/70 mb-1 hidden px-3.5 md:block">Sections</p>

      {sections.map((section) => (
        <Link
          key={section.to}
          to={section.to}
          aria-current={section.active ? 'page' : undefined}
          className={`label-xs rounded-edge flex items-center gap-3 border-l-2 px-3 py-2 transition-colors duration-150 md:gap-3.5 md:px-3.5 md:py-3 ${
            section.active
              ? 'border-accent bg-raise text-ink'
              : 'text-ink-3 hover:text-ink hover:bg-raise/50 border-transparent'
          }`}
        >
          <Icon name={section.icon} />
          {section.label}
        </Link>
      ))}

      <div className="border-rule ml-auto flex items-center gap-3 md:mt-auto md:ml-0 md:flex-col md:items-start md:gap-2 md:border-t md:pt-4">
        <span className="font-mono text-ink-3 truncate px-0 text-[0.6875rem] md:px-3.5">
          {user?.username}
        </span>
        <button
          type="button"
          onClick={signOut}
          className="label-xs text-ink-3 hover:text-ink rounded-edge px-0 transition-colors duration-150 md:px-3.5"
        >
          Sign out
        </button>
      </div>
    </nav>
  )
}
