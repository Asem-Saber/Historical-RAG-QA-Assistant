import { Link, useMatch } from 'react-router-dom'
import { Icon } from './Icon'

export function NavRail() {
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
      className="border-rule bg-panel flex shrink-0 gap-1 border-b px-2 py-2 md:w-[12.5rem] md:flex-col md:gap-2 md:border-r md:border-b-0 md:px-4 md:py-7"
    >
      {sections.map((section) => (
        <Link
          key={section.to}
          to={section.to}
          aria-current={section.active ? 'page' : undefined}
          className={`label-xs flex items-center gap-3 px-3 py-2 transition-colors duration-150 md:gap-3.5 md:px-3.5 md:py-3 ${
            section.active ? 'bg-ink text-paper' : 'text-ink-3 hover:text-ink hover:bg-raise/60'
          }`}
        >
          <Icon name={section.icon} />
          {section.label}
        </Link>
      ))}
    </nav>
  )
}
