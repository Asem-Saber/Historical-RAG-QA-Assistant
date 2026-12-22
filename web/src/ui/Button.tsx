import type { ButtonHTMLAttributes } from 'react'

type Variant = 'solid' | 'quiet' | 'ghost' | 'danger'

const VARIANTS: Record<Variant, string> = {
  solid: 'bg-ink text-paper hover:bg-accent disabled:bg-ink-3',
  quiet: 'bg-transparent text-ink border border-rule hover:border-ink hover:bg-raise/60',
  ghost: 'bg-transparent text-ink-2 hover:text-ink hover:bg-raise/70',
  danger: 'bg-transparent text-bad border border-bad/40 hover:bg-bad-soft',
}

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant
}

export function Button({ variant = 'solid', className = '', ...rest }: Props) {
  return (
    <button
      type="button"
      {...rest}
      className={`label-xs rounded-edge inline-flex items-center justify-center gap-2 px-3 py-2 transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-60 ${VARIANTS[variant]} ${className}`}
    />
  )
}
