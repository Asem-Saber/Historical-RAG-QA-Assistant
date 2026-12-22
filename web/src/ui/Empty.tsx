interface Props {
  title: string
  note?: string
  compact?: boolean
}

export function Empty({ title, note, compact }: Props) {
  return (
    <div
      className={`border-rule rounded-edge border text-center ${
        compact ? 'px-4 py-8' : 'px-6 py-12'
      }`}
    >
      <p className={`font-read text-ink-2 ${compact ? 'text-base' : 'text-lg'}`}>{title}</p>
      {note ? <p className="text-ink-3 mx-auto mt-2 max-w-md text-sm">{note}</p> : null}
    </div>
  )
}
