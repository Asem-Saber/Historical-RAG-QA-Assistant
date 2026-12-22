import { useEffect, useState } from 'react'
import { ApiError } from '../api/client'
import type { DocumentResponse } from '../api/types'
import { Dialog } from '../ui/Dialog'
import { Spinner } from '../ui/Spinner'
import { fetchRaw } from './queries'

interface Props {
  document: DocumentResponse | null
  onClose: () => void
}

export function ViewerDialog({ document, onClose }: Props) {
  const [url, setUrl] = useState<string | null>(null)
  const [fault, setFault] = useState<string | null>(null)
  const id = document?.id ?? null

  useEffect(() => {
    if (id === null) return
    let objectUrl: string | null = null
    let dropped = false

    setUrl(null)
    setFault(null)

    fetchRaw(id)
      .then((blob) => {
        if (dropped) return
        objectUrl = URL.createObjectURL(blob)
        setUrl(objectUrl)
      })
      .catch((caught) => {
        if (dropped) return
        setFault(
          caught instanceof ApiError && caught.status === 404
            ? 'the original file is no longer stored'
            : 'could not open the file',
        )
      })

    return () => {
      dropped = true
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [id])

  return (
    <Dialog
      open={document !== null}
      onOpenChange={(next) => {
        if (!next) onClose()
      }}
      title={document?.filename ?? 'Document'}
      size="xl"
    >
      {fault ? (
        <p className="text-bad font-ui text-sm">{fault}</p>
      ) : url ? (
        <iframe src={url} title={document?.filename ?? 'Document'} className="h-full w-full" />
      ) : (
        <Spinner label="Opening" />
      )}
    </Dialog>
  )
}
