import type { DocumentResponse } from '../api/types'
import { Dialog } from '../ui/Dialog'
import { Spinner } from '../ui/Spinner'
import { useChunks } from './queries'

interface Props {
  document: DocumentResponse | null
  onClose: () => void
}

export function ChunksDialog({ document, onClose }: Props) {
  const { data, isLoading, isError } = useChunks(document?.id ?? null)
  const chunks = data?.chunks ?? []

  return (
    <Dialog
      open={document !== null}
      onOpenChange={(next) => {
        if (!next) onClose()
      }}
      title="Indexed chunks"
      description={
        document ? `${document.filename}${data ? ` — ${data.total} stored` : ''}` : undefined
      }
      size="lg"
    >
      {isLoading ? (
        <Spinner label="Loading chunks" />
      ) : isError ? (
        <p className="text-bad font-ui text-sm">could not load the chunks</p>
      ) : chunks.length === 0 ? (
        <p className="text-ink-3 text-sm">
          Nothing is indexed for this document yet. Chunks appear once ingestion finishes.
        </p>
      ) : (
        <ol className="flex flex-col gap-4">
          {chunks.map((chunk) => (
            <li key={chunk.index} className="border-rule border-b pb-4 last:border-b-0">
              <div className="mb-2 flex flex-wrap items-center gap-3">
                <span className="font-mono text-ink-3 text-[0.625rem]">#{chunk.index}</span>
                <span className="label-xs border-rule border px-1.5 py-0.5 text-[0.625rem]">
                  {chunk.kind}
                </span>
                <span className="font-mono text-ink-3 text-[0.625rem]">
                  {chunk.pages.length > 0 ? `p. ${chunk.pages.join(', ')}` : 'no page'} ·{' '}
                  {chunk.n_tokens} tokens
                </span>
              </div>

              {chunk.heading_path.length > 0 ? (
                <p className="text-ink-3 mb-1.5 truncate text-xs">
                  {chunk.heading_path.join(' › ')}
                </p>
              ) : null}

              <p className="font-read text-ink-2 text-sm leading-relaxed whitespace-pre-wrap">
                {chunk.text}
              </p>
            </li>
          ))}
        </ol>
      )}
    </Dialog>
  )
}
