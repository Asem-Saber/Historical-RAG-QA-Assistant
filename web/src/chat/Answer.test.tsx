import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { Answer } from './Answer'

function paint(text: string) {
  return render(<Answer text={text} />)
}

describe('Answer maths', () => {
  it('renders a display formula as katex, not as raw latex', () => {
    const { container } = paint('The equation is:\n\n$$\nE = mc^2\n$$')

    expect(container.querySelector('.katex')).toBeInTheDocument()
    expect(screen.getByTestId('answer').textContent).not.toContain('$$')
  })

  it('renders the real multi-head equation docling produces', () => {
    const { container } = paint(
      '$$\nM u l t i H e a d ( Q , K , V ) = \\text {Concat} ( h e a d _ { 1 } ) W ^ { O }\n$$',
    )

    const katex = container.querySelector('.katex')
    expect(katex).toBeInTheDocument()
    expect(katex?.textContent).toContain('Concat')
  })

  it('keeps citations clickable beside a formula', () => {
    const { container } = paint('As shown [2]:\n\n$$\nx_1 = 1\n$$')

    expect(screen.getByRole('button', { name: 'Source 2' })).toBeInTheDocument()
    expect(container.querySelector('.katex')).toBeInTheDocument()
  })

  it('does not wrap a block formula in a paragraph', () => {
    const { container } = paint('$$\nE = mc^2\n$$')

    expect(container.querySelector('p .katex-display')).toBeNull()
  })

  it('shows a half-streamed formula as plain text', () => {
    paint('The equation is:\n\n$$\nMultiHead(Q,K')

    expect(screen.getByTestId('answer').textContent).toContain('$$')
  })

  it('leaves a currency figure as prose', () => {
    paint('Freight fell by $12 million to $90 million.')

    expect(screen.getByTestId('answer').textContent).toBe(
      'Freight fell by $12 million to $90 million.',
    )
  })

  it('leaves an image out of the answer entirely', () => {
    const { container } = paint(
      'The architecture is below.\n\n[figure:1]\n\nIt stacks six [1].',
    )

    expect(container.querySelector('img')).toBeNull()
  })
})
