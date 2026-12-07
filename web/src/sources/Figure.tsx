import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { assetPath } from '../documents/queries'

type Props = {
  documentId: string
  imagePath: string
  alt: string
  className?: string
}

// The assets route is bearer-authenticated and an <img src> cannot carry a
// header, so the bytes are fetched and handed to the tag as an object URL.
export function Figure({
  documentId,
  imagePath,
  alt,
  className = 'border-rule mt-3 max-h-40 w-full border object-contain',
}: Props) {
  const path = assetPath(documentId, imagePath)
  const { data } = useQuery({
    queryKey: ['asset', path] as const,
    queryFn: ({ signal }) => api.blob(path, signal),
    staleTime: Number.POSITIVE_INFINITY,
  })

  const [src, setSrc] = useState<string | null>(null)

  useEffect(() => {
    if (!data) return
    const url = URL.createObjectURL(data)
    setSrc(url)
    return () => {
      URL.revokeObjectURL(url)
      setSrc(null)
    }
  }, [data])

  if (!src) return null

  return <img src={src} alt={alt} className={className} />
}
