import { Fragment, type ReactNode } from 'react'
import type { SourceResponse } from '../api/types'
import { Figure } from '../sources/Figure'
import { useUi } from '../workspace/store'
import { MathBlock } from './MathBlock'
import { hasDisplayMath, splitMath } from './math'

const INLINE = /\[(figure:)?(\d+)\]/g

export type Inline = string | { kind: 'cite' | 'figure'; number: number }

export function splitInline(text: string): Inline[] {
  const parts: Inline[] = []
  let cursor = 0

  for (const match of text.matchAll(INLINE)) {
    const at = match.index
    if (at > cursor) parts.push(text.slice(cursor, at))
    parts.push({ kind: match[1] ? 'figure' : 'cite', number: Number(match[2]) })
    cursor = at + match[0].length
  }

  if (cursor < text.length) parts.push(text.slice(cursor))
  return parts
}

interface Props {
  text: string
  sources?: SourceResponse[]
  streaming?: boolean
  muted?: boolean
}

export function Answer({ text, sources = [], streaming = false, muted = false }: Props) {
  const active = useUi((state) => state.activeCitation)
  const setActive = useUi((state) => state.setActiveCitation)
  const paragraphs = text.split(/\n{2,}/)
  const figures = new Map(
    sources.filter((source) => source.image_path).map((source) => [source.number, source]),
  )

  return (
    <div
      className={`prose-answer max-w-[68ch] ${muted ? 'text-ink-3 italic' : 'text-ink'}`}
      data-testid="answer"
    >
      {paragraphs.map((paragraph, index) => {
        const segments = splitMath(paragraph)
        // A display formula renders as a block, which cannot sit inside a <p>.
        const Block = hasDisplayMath(segments) ? 'div' : 'p'

        return (
          // Paragraph order is the only identity a streamed answer has.
          // biome-ignore lint/suspicious/noArrayIndexKey: streamed text has no stable ids
          <Block key={index} className={index === 0 ? '' : 'mt-[0.9em]'}>
            {segments.map((segment, segmentIndex) =>
              segment.kind === 'math' ? (
                <MathBlock
                  // biome-ignore lint/suspicious/noArrayIndexKey: text runs have no stable ids
                  key={segmentIndex}
                  value={segment.value}
                  display={segment.display}
                />
              ) : (
                splitInline(segment.value).map((part, partIndex) => {
                  const key = `${segmentIndex}-${partIndex}`

                  if (typeof part === 'string') {
                    return <Fragment key={key}>{part}</Fragment>
                  }

                  if (part.kind === 'cite') {
                    return (
                      <Marker
                        key={key}
                        number={part.number}
                        active={active === part.number}
                        onActivate={setActive}
                      />
                    )
                  }

                  const source = figures.get(part.number)
                  // A figure the model named but retrieval did not return is
                  // dropped rather than shown as the literal marker.
                  if (!source?.image_path) return null

                  return (
                    <Figure
                      key={key}
                      documentId={source.document_id}
                      imagePath={source.image_path}
                      alt={`Figure from ${source.filename}`}
                      className="border-rule my-5 block max-h-[26rem] w-full border bg-white object-contain p-2"
                    />
                  )
                })
              ),
            )}
            {streaming && index === paragraphs.length - 1 ? (
              <span className="caret" aria-hidden />
            ) : null}
          </Block>
        )
      })}
    </div>
  )
}

function Marker({
  number,
  active,
  onActivate,
}: {
  number: number
  active: boolean
  onActivate: (value: number | null) => void
}): ReactNode {
  return (
    <button
      type="button"
      data-citation={number}
      aria-label={`Source ${number}`}
      onMouseEnter={() => onActivate(number)}
      onMouseLeave={() => onActivate(null)}
      onFocus={() => onActivate(number)}
      onBlur={() => onActivate(null)}
      onClick={() => {
        onActivate(number)
        document
          .querySelector(`[data-source="${number}"]`)
          ?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
      }}
      className={`font-mono mx-[0.1em] align-super text-[0.6em] leading-none transition-colors duration-150 ${
        active ? 'text-paper bg-accent px-[0.3em] py-[0.15em]' : 'text-accent hover:underline'
      }`}
    >
      {number}
    </button>
  )
}
