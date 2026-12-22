import { useMemo, useState } from 'react'
import { ApiError } from '../api/client'
import type { DocumentResponse, DocumentStatus } from '../api/types'
import { useDeleteDocument, useDocuments, useReingestDocument } from '../documents/queries'
import { StatusBadge } from '../documents/StatusBadge'
import { UploadDialog } from '../documents/UploadDialog'
import { Empty } from '../ui/Empty'
import { Icon } from '../workspace/Icon'
import { ChunksDialog } from './ChunksDialog'
import { fetchRaw } from './queries'
import { ViewerDialog } from './ViewerDialog'

type Column = 'filename' | 'status' | 'created_at' | 'indexed_at'

const SIZES = [10, 25, 50]

export function UploadPage() {
  const { data, isLoading } = useDocuments()
  const remove = useDeleteDocument()
  const rebuild = useReingestDocument()

  const [filter, setFilter] = useState('')
  const [sort, setSort] = useState<{ by: Column; descending: boolean }>({
    by: 'created_at',
    descending: true,
  })
  const [size, setSize] = useState(10)
  const [page, setPage] = useState(0)
  const [adding, setAdding] = useState(false)
  const [viewing, setViewing] = useState<DocumentResponse | null>(null)
  const [inspecting, setInspecting] = useState<DocumentResponse | null>(null)
  const [fault, setFault] = useState<string | null>(null)

  const documents = useMemo(() => {
    const needle = filter.trim().toLowerCase()
    const kept = (data ?? []).filter((document) =>
      document.filename.toLowerCase().includes(needle),
    )
    const direction = sort.descending ? -1 : 1
    return [...kept].sort((a, b) => direction * compare(a, b, sort.by))
  }, [data, filter, sort])

  const pages = Math.max(1, Math.ceil(documents.length / size))
  const current = Math.min(page, pages - 1)
  const shown = documents.slice(current * size, current * size + size)

  function sortBy(column: Column) {
    setSort((old) => ({ by: column, descending: old.by === column ? !old.descending : true }))
    setPage(0)
  }

  async function download(document_: DocumentResponse) {
    setFault(null)
    try {
      const blob = await fetchRaw(document_.id)
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = document_.filename
      anchor.click()
      URL.revokeObjectURL(url)
    } catch (caught) {
      setFault(caught instanceof ApiError ? caught.message : 'could not download the file')
    }
  }

  function start(document_: DocumentResponse) {
    setFault(null)
    rebuild.mutate(document_.id, {
      onError: (caught) =>
        setFault(caught instanceof ApiError ? caught.message : 'could not start a rebuild'),
    })
  }

  return (
    <div className="flex h-full min-h-0 flex-col overflow-y-auto px-6 py-6 lg:px-10">
      <div className="mb-6 flex flex-wrap items-center gap-3">
        <input
          value={filter}
          onChange={(event) => {
            setFilter(event.target.value)
            setPage(0)
          }}
          aria-label="Filter by name"
          className="border-rule focus:border-accent rounded-edge min-w-0 flex-1 border bg-transparent px-3 py-2 text-sm outline-none transition-colors duration-150"
        />
        <button
          type="button"
          onClick={() => setAdding(true)}
          className="label-xs bg-ink text-paper hover:bg-ink/85 rounded-edge px-4 py-2.5 transition-colors duration-150"
        >
          + Add document
        </button>
      </div>

      {fault ? <p className="text-bad font-ui mb-4 text-xs">{fault}</p> : null}

      {isLoading ? (
        <p className="text-ink-3 text-sm">Loading…</p>
      ) : documents.length === 0 ? (
        <Empty
          title={filter ? 'Nothing matches that name.' : 'Nothing indexed yet.'}
          note={
            filter ? undefined : 'Add a PDF and Quire will parse it, chunk it and index it.'
          }
        />
      ) : (
        <div className="border-rule overflow-x-auto border">
          <table className="w-full min-w-[44rem] border-collapse text-sm">
            <thead>
              <tr className="border-rule bg-raise/40 border-b">
                <Head label="Title" column="filename" sort={sort} onSort={sortBy} />
                <th className="label-xs text-ink-3 px-4 py-3 text-left">Type</th>
                <Head label="Indexing status" column="status" sort={sort} onSort={sortBy} />
                <Head label="Created at" column="created_at" sort={sort} onSort={sortBy} />
                <Head label="Last indexed at" column="indexed_at" sort={sort} onSort={sortBy} />
                <th className="label-xs text-ink-3 px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((document_) => (
                <tr
                  key={document_.id}
                  className="border-rule hover:bg-raise/30 border-b last:border-b-0 transition-colors duration-150"
                >
                  <td
                    className="text-ink max-w-[22rem] truncate px-4 py-3"
                    title={document_.filename}
                  >
                    {document_.filename}
                  </td>
                  <td className="font-mono text-ink-3 px-4 py-3 text-xs">
                    {kindOf(document_.mime_type)}
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge
                      status={document_.status as DocumentStatus}
                      title={document_.error_message}
                    />
                  </td>
                  <When value={document_.created_at} />
                  <When value={document_.indexed_at} />
                  <td className="px-4 py-3">
                    <div className="flex items-center justify-end gap-1">
                      <Action
                        label={`View ${document_.filename}`}
                        icon="eye"
                        onClick={() => setViewing(document_)}
                      />
                      <Action
                        label={`Re-run ingestion for ${document_.filename}`}
                        icon="rerun"
                        busy={rebuild.isPending && rebuild.variables === document_.id}
                        onClick={() => start(document_)}
                      />
                      <Action
                        label={`Download ${document_.filename}`}
                        icon="download"
                        onClick={() => void download(document_)}
                      />
                      <Action
                        label={`View indexed chunks of ${document_.filename}`}
                        icon="layers"
                        onClick={() => setInspecting(document_)}
                      />
                      <span className="bg-rule mx-2 h-5 w-px" aria-hidden />
                      <Action
                        label={`Delete ${document_.filename}`}
                        icon="trash"
                        tone="bad"
                        onClick={() => remove.mutate(document_.id)}
                      />
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {documents.length > 0 ? (
        <div className="mt-5 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-1">
            <Step label="First" sign="«" to={0} at={current} last={pages - 1} go={setPage} />
            <Step
              label="Previous"
              sign="‹"
              to={current - 1}
              at={current}
              last={pages - 1}
              go={setPage}
            />
            <Step
              label="Next"
              sign="›"
              to={current + 1}
              at={current}
              last={pages - 1}
              go={setPage}
            />
            <Step
              label="Last"
              sign="»"
              to={pages - 1}
              at={current}
              last={pages - 1}
              go={setPage}
            />
          </div>

          <p className="label-xs text-ink-3">
            Page {current + 1} of {pages}
          </p>

          <label className="label-xs text-ink-3 flex items-center gap-2">
            Show
            <select
              value={size}
              onChange={(event) => {
                setSize(Number(event.target.value))
                setPage(0)
              }}
              className="border-rule rounded-edge border bg-transparent px-2 py-1.5"
            >
              {SIZES.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          </label>
        </div>
      ) : null}

      <UploadDialog open={adding} onOpenChange={setAdding} onUploaded={() => setPage(0)} />
      <ViewerDialog document={viewing} onClose={() => setViewing(null)} />
      <ChunksDialog document={inspecting} onClose={() => setInspecting(null)} />
    </div>
  )
}

function Head({
  label,
  column,
  sort,
  onSort,
}: {
  label: string
  column: Column
  sort: { by: Column; descending: boolean }
  onSort: (column: Column) => void
}) {
  const active = sort.by === column
  return (
    <th
      className="px-4 py-3 text-left"
      aria-sort={active ? (sort.descending ? 'descending' : 'ascending') : 'none'}
    >
      <button
        type="button"
        onClick={() => onSort(column)}
        className={`label-xs inline-flex items-center gap-1.5 transition-colors duration-150 ${
          active ? 'text-ink' : 'text-ink-3 hover:text-ink'
        }`}
      >
        {label}
        <span aria-hidden className="text-[0.6rem]">
          {active ? (sort.descending ? '▼' : '▲') : '⇅'}
        </span>
      </button>
    </th>
  )
}

function Action({
  label,
  icon,
  onClick,
  tone,
  busy,
}: {
  label: string
  icon: 'eye' | 'rerun' | 'trash' | 'download' | 'layers'
  onClick: () => void
  tone?: 'bad'
  busy?: boolean
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={busy}
      title={label}
      aria-label={label}
      className={`rounded-edge p-1.5 transition-colors duration-150 disabled:opacity-40 ${
        tone === 'bad'
          ? 'text-ink-3 hover:text-bad hover:bg-bad-soft'
          : 'text-ink-3 hover:text-accent hover:bg-accent-soft'
      }`}
    >
      <Icon name={icon} />
    </button>
  )
}

function Step({
  label,
  sign,
  to,
  at,
  last,
  go,
}: {
  label: string
  sign: string
  to: number
  at: number
  last: number
  go: (page: number) => void
}) {
  const blocked = to < 0 || to > last || to === at
  return (
    <button
      type="button"
      onClick={() => go(to)}
      disabled={blocked}
      aria-label={label}
      className="border-rule text-ink-3 hover:text-ink hover:border-ink-3 rounded-edge border px-2.5 py-1 text-xs transition-colors duration-150 disabled:opacity-30"
    >
      {sign}
    </button>
  )
}

function compare(a: DocumentResponse, b: DocumentResponse, by: Column): number {
  if (by === 'filename') return a.filename.localeCompare(b.filename)
  if (by === 'status') return a.status.localeCompare(b.status)
  return String(a[by] ?? '').localeCompare(String(b[by] ?? ''))
}

function When({ value }: { value: string | null | undefined }) {
  const exact = value ? new Date(value) : null
  return (
    <td
      className="font-mono text-ink-3 px-4 py-3 text-xs whitespace-nowrap"
      title={exact ? exact.toLocaleString() : undefined}
    >
      {ago(value)}
    </td>
  )
}

function kindOf(mime: string): string {
  return mime === 'application/pdf' ? 'file (.pdf)' : mime
}

const DAY = 86_400_000

function ago(value: string | null | undefined): string {
  if (!value) return '—'
  const then = new Date(value)
  if (Number.isNaN(then.getTime())) return '—'

  const gap = Date.now() - then.getTime()
  if (gap < 0 || gap >= 7 * DAY) return then.toISOString().slice(0, 10)
  if (gap < 60_000) return 'just now'
  if (gap < 3_600_000) return `${Math.floor(gap / 60_000)} min ago`
  if (gap < DAY) return `${Math.floor(gap / 3_600_000)} h ago`
  if (gap < 2 * DAY) return 'yesterday'
  return then.toLocaleDateString(undefined, { weekday: 'long' })
}
