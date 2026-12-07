import type { DocumentStatus } from '../api/types'

const LOOK: Record<DocumentStatus, string> = {
  Pending: 'text-warn border-warn/35',
  Ready: 'text-ok border-ok/35',
  Failed: 'text-bad border-bad/45 bg-bad-soft',
}

interface Props {
  status: DocumentStatus
  title?: string | null
}

export function StatusBadge({ status, title }: Props) {
  return (
    <span
      title={title ?? undefined}
      data-status={status}
      className={`label-xs inline-flex shrink-0 items-center gap-1.5 border px-1.5 py-0.5 text-[0.625rem] ${LOOK[status]}`}
    >
      {status === 'Pending' ? (
        <span className="bg-warn/70 block h-1 w-1 animate-pulse rounded-full" aria-hidden />
      ) : null}
      {status}
    </span>
  )
}
