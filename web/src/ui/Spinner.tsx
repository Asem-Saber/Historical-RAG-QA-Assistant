export function Spinner({ label = 'Working' }: { label?: string }) {
  return (
    <span className="inline-flex items-center gap-2" role="status" aria-live="polite">
      <span className="bg-rule relative block h-px w-8 overflow-hidden">
        <span className="bg-accent absolute inset-y-0 left-0 w-1/4 animate-[sweep_1.1s_linear_infinite]" />
      </span>
      <span className="label-xs text-ink-3">{label}</span>
    </span>
  )
}
