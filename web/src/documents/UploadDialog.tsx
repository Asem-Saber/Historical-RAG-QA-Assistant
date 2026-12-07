import { useRef, useState } from 'react'
import { ApiError } from '../api/client'
import { Button } from '../ui/Button'
import { Dialog } from '../ui/Dialog'
import { Spinner } from '../ui/Spinner'
import { useUploadDocument } from './queries'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  onUploaded: (documentId: string) => void
}

interface Outcome {
  filename: string
  message: string
  tone: 'ok' | 'dedup' | 'bad'
}

export function UploadDialog({ open, onOpenChange, onUploaded }: Props) {
  const upload = useUploadDocument()
  const field = useRef<HTMLInputElement>(null)
  const [outcome, setOutcome] = useState<Outcome | null>(null)
  const [dragging, setDragging] = useState(false)

  async function send(file: File) {
    setOutcome(null)
    try {
      const result = await upload.mutateAsync(file)
      onUploaded(result.document.id)
      setOutcome({
        filename: file.name,
        tone: result.ingesting ? 'ok' : 'dedup',
        message: result.ingesting
          ? 'uploaded — indexing has started'
          : 'already uploaded, so nothing was added',
      })
    } catch (caught) {
      setOutcome({
        filename: file.name,
        tone: 'bad',
        message: caught instanceof ApiError ? caught.message : 'the upload failed',
      })
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) setOutcome(null)
        onOpenChange(next)
      }}
      title="Add a document"
      description="PDFs only. Parsing and indexing run in the background."
    >
      {/* biome-ignore lint/a11y/noStaticElementInteractions: the drop zone's control is the button inside it */}
      <div
        onDragOver={(event) => {
          event.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault()
          setDragging(false)
          const file = event.dataTransfer.files[0]
          if (file) void send(file)
        }}
        className={`flex flex-col items-center gap-4 border border-dashed px-6 py-10 transition-colors duration-150 ${
          dragging ? 'border-accent bg-accent-soft/50' : 'border-rule'
        }`}
      >
        <p className="font-read text-ink-2 text-center text-lg">
          Drop a PDF here
          <span className="text-ink-3 block text-sm">or choose one from your machine</span>
        </p>

        <input
          ref={field}
          type="file"
          accept="application/pdf,.pdf"
          aria-label="Choose a PDF"
          className="sr-only"
          onChange={(event) => {
            const file = event.target.files?.[0]
            if (file) void send(file)
            event.target.value = ''
          }}
        />

        <Button
          variant="quiet"
          onClick={() => field.current?.click()}
          disabled={upload.isPending}
        >
          Choose file
        </Button>

        {upload.isPending ? <Spinner label="Uploading" /> : null}
      </div>

      {outcome ? (
        <p
          data-testid="upload-outcome"
          data-tone={outcome.tone}
          className={`font-ui mt-4 text-sm ${outcome.tone === 'bad' ? 'text-bad' : 'text-ink-2'}`}
        >
          <span className="font-mono text-[0.75rem]">{outcome.filename}</span> —{' '}
          {outcome.message}
        </p>
      ) : null}
    </Dialog>
  )
}
