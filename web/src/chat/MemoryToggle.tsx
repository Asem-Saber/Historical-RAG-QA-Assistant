interface Props {
  remember: boolean
  busy: boolean
  onChange: (remember: boolean) => void
}

export function MemoryToggle({ remember, busy, onChange }: Props) {
  return (
    <button
      type="button"
      aria-pressed={remember}
      disabled={busy}
      onClick={() => onChange(!remember)}
      title={
        remember
          ? 'Earlier turns in this chat are sent with your question.'
          : 'Each question is answered on its own, with no earlier turns.'
      }
      className="label-xs text-ink-3 hover:text-ink-2 border-rule flex items-center gap-2 border px-2 py-1 transition-colors disabled:opacity-50"
    >
      <span
        aria-hidden="true"
        className={`h-1.5 w-1.5 rounded-full ${remember ? 'bg-ok' : 'bg-ink-3/40'}`}
      />
      Memory {remember ? 'on' : 'off'}
    </button>
  )
}
