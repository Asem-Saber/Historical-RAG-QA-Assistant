import type { InputHTMLAttributes } from 'react'
import { useId } from 'react'

interface Props extends InputHTMLAttributes<HTMLInputElement> {
  label: string
  hint?: string | null
}

export function Input({ label, hint, className = '', ...rest }: Props) {
  const id = useId()

  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={id} className="label-xs text-ink-3">
        {label}
      </label>
      <input
        id={id}
        {...rest}
        className={`border-rule focus:border-accent bg-transparent border-0 border-b py-2 text-[0.95rem] outline-none transition-colors duration-150 ${className}`}
      />
      {hint ? <p className="text-bad font-ui text-xs">{hint}</p> : null}
    </div>
  )
}
