import { useEffect, useState } from 'react'
import { Check, Copy, FileSpreadsheet, FileText } from 'lucide-react'
import { Badge, MoreLink, Table } from './ui'
import type { ProcessingState, SubmissionResponse } from '../services/submissions'

const pakistanTimeOptions: Intl.DateTimeFormatOptions = {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  hour: 'numeric',
  minute: '2-digit',
  hour12: true,
  timeZone: 'Asia/Karachi',
}
const pakistanTime = new Intl.DateTimeFormat('en-GB', pakistanTimeOptions)
const pakistanTimeWithSeconds = new Intl.DateTimeFormat('en-GB', {
  ...pakistanTimeOptions,
  second: '2-digit',
})

export function ImportTime({ value, precision }: { value: string | null; precision?: 'seconds' }) {
  if (!value || !Number.isFinite(Date.parse(value))) return <>Unavailable</>
  const formatted = (precision === 'seconds' ? pakistanTimeWithSeconds : pakistanTime)
    .format(new Date(value))
    .replace(/(am|pm)$/i, (period) => period.toUpperCase())
  return (
    <time dateTime={value} title={value}>
      {formatted} PKT
    </time>
  )
}

export const statusLabels: Record<ProcessingState, string> = {
  NOT_REQUESTED: 'Awaiting processing',
  QUEUED: 'Queued',
  RUNNING: 'Running',
  SUCCEEDED: 'Completed',
  FAILED: 'Failed',
  INTERRUPTED: 'Interrupted',
}

export function shortReference(value: string) {
  return value.length > 16 ? value.slice(0, 8) + '…' + value.slice(-4) : value
}

export function Reference({ label, value }: { label: string; value: string }) {
  const [feedback, setFeedback] = useState<'copied' | 'manual' | null>(null)
  useEffect(() => {
    if (feedback !== 'copied') return
    const timer = window.setTimeout(() => setFeedback(null), 2200)
    return () => window.clearTimeout(timer)
  }, [feedback])

  async function copy() {
    try {
      await navigator.clipboard.writeText(value)
      setFeedback('copied')
    } catch {
      setFeedback('manual')
    }
  }

  return (
    <span className="import-reference">
      <span title={value}>{shortReference(value)}</span>
      <button
        type="button"
        className="icon-btn"
        onClick={copy}
        title={'Copy ' + label}
        aria-label={'Copy ' + label}
      >
        {feedback === 'copied' ? <Check size={15} /> : <Copy size={15} />}
      </button>
      <span aria-live="polite">{feedback === 'copied' && 'Copied'}</span>
      {feedback === 'manual' && (
        <input
          readOnly
          aria-label={'Full ' + label}
          value={value}
          onFocus={(event) => event.currentTarget.select()}
        />
      )}
    </span>
  )
}

export function FileIcon({ kind }: { kind: SubmissionResponse['source_kind'] }) {
  const Icon = kind === 'EXCEL' ? FileSpreadsheet : FileText
  return (
    <span className={'file-icon ' + (kind === 'EXCEL' ? '' : 'blue')}>
      <Icon size={18} aria-hidden="true" />
    </span>
  )
}

export function formatName(kind: SubmissionResponse['source_kind']) {
  return kind === 'EXCEL' ? 'Excel workbook' : 'CSV'
}

export function importLink(path: string, id: string) {
  return path + '?id=' + encodeURIComponent(id)
}

export function SubmissionTable({
  items,
  detailPath,
  empty,
}: {
  items: SubmissionResponse[]
  detailPath: string
  empty: string
}) {
  return (
    <div className="import-table submission-list">
      <Table
        headers={['Sales file', 'Format', 'Submitted by', 'Registered', 'Status', 'Action']}
        empty={empty}
        rows={items.map((item) => {
          const link = importLink(detailPath, item.id)
          return [
            <span className="file-cell">
              <FileIcon kind={item.source_kind} />
              <span>
                <a className="table-link" href={link}>
                  {item.original_filename}
                </a>
                <small title={item.id}>{shortReference(item.id)}</small>
              </span>
            </span>,
            formatName(item.source_kind),
            item.submitted_by.username,
            <ImportTime value={item.created_at} />,
            <Badge>{statusLabels[item.processing_state]}</Badge>,
            <MoreLink to={link}>
              {item.execution?.receipt_available ? 'View receipt' : 'Inspect'}
            </MoreLink>,
          ]
        })}
      />
    </div>
  )
}
