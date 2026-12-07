export type Segment =
  | { kind: 'text'; value: string }
  | { kind: 'math'; value: string; display: boolean }

// $$…$$ and \[…\] are display, \(…\) is inline. A lone $ is deliberately not a
// delimiter: answers quote figures like "$12 million" far more often than they
// open inline maths, and the model emits the escaped forms anyway.
const OPENERS: Array<{ open: string; close: string; display: boolean }> = [
  { open: '$$', close: '$$', display: true },
  { open: '\\[', close: '\\]', display: true },
  { open: '\\(', close: '\\)', display: false },
]

export function splitMath(text: string): Segment[] {
  const segments: Segment[] = []
  let buffer = ''
  let cursor = 0

  const flush = () => {
    if (buffer) segments.push({ kind: 'text', value: buffer })
    buffer = ''
  }

  while (cursor < text.length) {
    const found = OPENERS.find((d) => text.startsWith(d.open, cursor))
    if (!found) {
      buffer += text[cursor]
      cursor += 1
      continue
    }

    const from = cursor + found.open.length
    const end = text.indexOf(found.close, from)
    // An unclosed delimiter is a half-streamed answer, not maths yet.
    if (end === -1) {
      buffer += text.slice(cursor)
      break
    }

    const body = text.slice(from, end).trim()
    if (body) {
      flush()
      segments.push({ kind: 'math', value: body, display: found.display })
    }
    cursor = end + found.close.length
  }

  flush()
  return segments
}

export function hasDisplayMath(segments: Segment[]): boolean {
  return segments.some((s) => s.kind === 'math' && s.display)
}
