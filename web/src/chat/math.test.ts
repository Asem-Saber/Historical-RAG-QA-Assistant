import { describe, expect, it } from 'vitest'
import { hasDisplayMath, splitMath } from './math'

describe('splitMath', () => {
  it('leaves prose without delimiters alone', () => {
    expect(splitMath('Margin rose 180 basis points.')).toEqual([
      { kind: 'text', value: 'Margin rose 180 basis points.' },
    ])
  })

  it('pulls a display block out of its surrounding prose', () => {
    expect(splitMath('The equation is:\n$$\nE = mc^2\n$$\nwhere c is light.')).toEqual([
      { kind: 'text', value: 'The equation is:\n' },
      { kind: 'math', value: 'E = mc^2', display: true },
      { kind: 'text', value: '\nwhere c is light.' },
    ])
  })

  it('reads the escaped bracket forms', () => {
    expect(splitMath('so \\(a+b\\) and \\[c+d\\] both')).toEqual([
      { kind: 'text', value: 'so ' },
      { kind: 'math', value: 'a+b', display: false },
      { kind: 'text', value: ' and ' },
      { kind: 'math', value: 'c+d', display: true },
      { kind: 'text', value: ' both' },
    ])
  })

  // A lone $ is prose far more often than it is maths.
  it('does not treat a currency figure as a delimiter', () => {
    expect(splitMath('Freight fell by $12 million to $90 million.')).toEqual([
      { kind: 'text', value: 'Freight fell by $12 million to $90 million.' },
    ])
  })

  it('keeps an unclosed delimiter as text while the answer is still streaming', () => {
    expect(splitMath('The equation is:\n$$\nMultiHead(Q,K')).toEqual([
      { kind: 'text', value: 'The equation is:\n$$\nMultiHead(Q,K' },
    ])
  })

  it('ignores an empty block', () => {
    expect(splitMath('before $$  $$ after')).toEqual([{ kind: 'text', value: 'before  after' }])
  })

  it('keeps citation markers in the text run, not the maths', () => {
    const segments = splitMath('As shown [2]: $$x_1 = 1$$')

    expect(segments[0]).toEqual({ kind: 'text', value: 'As shown [2]: ' })
    expect(segments[1]).toEqual({ kind: 'math', value: 'x_1 = 1', display: true })
  })

  it('handles the character-spaced latex docling produces', () => {
    const [segment] = splitMath(
      '$$\nM u l t i H e a d ( Q , K , V ) = \\text {Concat} ( h e a d _ { 1 } ) W ^ { O }\n$$',
    )

    expect(segment).toEqual({
      kind: 'math',
      value: 'M u l t i H e a d ( Q , K , V ) = \\text {Concat} ( h e a d _ { 1 } ) W ^ { O }',
      display: true,
    })
  })
})

describe('hasDisplayMath', () => {
  it('is true only for a block formula', () => {
    expect(hasDisplayMath(splitMath('$$x$$'))).toBe(true)
    expect(hasDisplayMath(splitMath('\\(x\\)'))).toBe(false)
    expect(hasDisplayMath(splitMath('plain'))).toBe(false)
  })
})
