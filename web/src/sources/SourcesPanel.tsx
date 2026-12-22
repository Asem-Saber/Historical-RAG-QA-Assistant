import type { SourceResponse } from '../api/types'
import { Empty } from '../ui/Empty'
import { useUi } from '../workspace/store'
import { Figure } from './Figure'

interface Props {
  sources: SourceResponse[]
  cited: number[]
}

export function SourcesPanel({ sources, cited }: Props) {
  const active = useUi((state) => state.activeCitation)
  const setActive = useUi((state) => state.setActiveCitation)
  const used = new Set(cited)

  return (
    <aside
      aria-label="Sources"
      className="border-rule bg-panel/60 flex h-full w-full flex-col border-l"
    >
      <header className="border-rule flex items-baseline justify-between border-b px-5 py-4">
        <h2 className="label-xs text-ink-3">Sources</h2>
        {sources.length > 0 ? (
          <span className="font-mono text-ink-3 text-[0.6875rem]">{sources.length}</span>
        ) : null}
      </header>

      {sources.length === 0 ? (
        <div className="px-5 py-6">
          <Empty
            title="No passages yet."
            note="Retrieved passages appear here, with the ones actually cited marked."
            compact
          />
        </div>
      ) : (
        <ol className="scroll-rule flex-1 overflow-y-auto">
          {sources.map((source) => {
            const isCited = used.has(source.number)
            const isActive = active === source.number
            const pages = source.pages ?? []
            const headings = source.heading_path ?? []

            return (
              <li
                key={source.chunk_id}
                data-source={source.number}
                data-cited={isCited}
                onMouseEnter={() => setActive(source.number)}
                onMouseLeave={() => setActive(null)}
                className={`border-rule grid grid-cols-[1.75rem_1fr] gap-x-3 border-b px-5 py-4 transition-colors duration-150 ${
                  isActive ? 'bg-accent-soft' : isCited ? 'bg-paper/70' : ''
                }`}
              >
                <span
                  className={`font-mono pt-0.5 text-xs ${isCited ? 'text-accent' : 'text-ink-3/60'}`}
                >
                  {source.number}
                </span>

                <div className="min-w-0">
                  <p className="truncate text-[0.8125rem] font-medium" title={source.filename}>
                    {source.filename}
                  </p>

                  <p className="font-mono text-ink-3 mt-1 text-[0.6875rem]">
                    {pages.length > 0 ? `p. ${pages.join(', ')}` : 'page unknown'}
                    {isCited ? <span className="text-accent"> · cited</span> : null}
                  </p>

                  {headings.length > 0 ? (
                    <p className="text-ink-3 mt-1 truncate text-[0.6875rem]">
                      {headings.join(' › ')}
                    </p>
                  ) : null}

                  {source.image_path ? (
                    <Figure
                      documentId={source.document_id}
                      imagePath={source.image_path}
                      alt={`Figure from ${source.filename}`}
                    />
                  ) : null}

                  <p className="font-read text-ink-2 mt-2 line-clamp-4 text-[0.8125rem] leading-snug">
                    {source.content}
                  </p>

                  <Score value={source.score} />
                </div>
              </li>
            )
          })}
        </ol>
      )}
    </aside>
  )
}

function Score({ value }: { value: number }) {
  const width = Math.max(2, Math.min(100, Math.round(value * 100)))

  return (
    <span className="mt-3 flex items-center gap-2">
      <span className="bg-rule block h-px flex-1">
        <span className="bg-accent/60 block h-px" style={{ width: `${width}%` }} />
      </span>
      <span className="font-mono text-ink-3 text-[0.625rem]">{value.toFixed(2)}</span>
    </span>
  )
}
