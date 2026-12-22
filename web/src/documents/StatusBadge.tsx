import type { DocumentStatus } from '../api/types'

const LOOK: Record<DocumentStatus, string> = {
  Pending: 'text-warn border-warn/30 bg-warn-soft',
  Ready: 'text-ok border-ok/30 bg-ok-soft',
  Failed: 'text-bad border-bad/40 bg-bad-soft',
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
      className={`label-xs rounded-edge inline-flex shrink-0 items-center gap-1.5 border px-2 py-0.5 text-[0.625rem] ${LOOK[status]}`}
    >
      {status === 'Pending' ? (
        <span className="bg-warn/70 block h-1 w-1 animate-pulse rounded-full" aria-hidden />
      ) : null}
      {status}
    </span>
  )
}
