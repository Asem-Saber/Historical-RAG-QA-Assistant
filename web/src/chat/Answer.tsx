import { Fragment, type ReactNode } from 'react'
import { useUi } from '../workspace/store'
import { MathBlock } from './MathBlock'
import { hasDisplayMath, splitMath } from './math'

const CITATION = /\[(\d+)\]/g

export function splitCitations(text: string): Array<string | number> {
  const parts: Array<string | number> = []
  let cursor = 0

  for (const match of text.matchAll(CITATION)) {
    const at = match.index
    if (at > cursor) parts.push(text.slice(cursor, at))
    parts.push(Number(match[1]))
    cursor = at + match[0].length
  }

  if (cursor < text.length) parts.push(text.slice(cursor))
  return parts
}

interface Props {
  text: string
  streaming?: boolean
  muted?: boolean
}

export function Answer({ text, streaming = false, muted = false }: Props) {
  const active = useUi((state) => state.activeCitation)
  const setActive = useUi((state) => state.setActiveCitation)
  const paragraphs = text.split(/\n{2,}/)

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
                splitCitations(segment.value).map((part, partIndex) =>
                  typeof part === 'string' ? (
                    // biome-ignore lint/suspicious/noArrayIndexKey: text runs have no stable ids
                    <Fragment key={`${segmentIndex}-${partIndex}`}>{part}</Fragment>
                  ) : (
                    <Marker
                      // biome-ignore lint/suspicious/noArrayIndexKey: text runs have no stable ids
                      key={`${segmentIndex}-${partIndex}`}
                      number={part}
                      active={active === part}
                      onActivate={setActive}
                    />
                  ),
                )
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
