import katex from 'katex'
import { useMemo } from 'react'

interface Props {
  value: string
  display: boolean
}

export function MathBlock({ value, display }: Props) {
  const html = useMemo(() => {
    try {
      return katex.renderToString(value, {
        displayMode: display,
        throwOnError: false,
        strict: false,
        output: 'html',
      })
    } catch {
      return null
    }
  }, [value, display])

  // A formula KaTeX cannot parse is still worth showing as the source text.
  if (html === null) {
    return <code className="font-mono text-ink-2 text-[0.85em]">{value}</code>
  }

  const className = display
    ? 'my-[0.9em] overflow-x-auto text-center'
    : 'inline-block align-middle'

  return (
    <span
      className={className}
      // biome-ignore lint/security/noDangerouslySetInnerHtml: katex renders its own markup
      dangerouslySetInnerHTML={{ __html: html }}
    />
  )
}
