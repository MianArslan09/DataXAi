import { useEffect, useState } from 'react'
import {
  Activity,
  ArrowRight,
  CircleAlert,
  CircleCheck,
  Clock3,
  FileCheck2,
  Files,
  Inbox,
  ListChecks,
  PauseCircle,
  RefreshCw,
} from 'lucide-react'
import type { AppRole } from '../auth/roleAdapter'
import { Busy, Card, Empty, Metric, MoreLink, Notice } from '../components/ui'
import { ImportTime, SubmissionTable, importLink } from '../components/ImportUI'
import { number } from '../services/contracts'
import {
  executionEvidence,
  type ProcessingState,
  type ReceiptResponse,
  type SubmissionApi,
  type SubmissionPage,
} from '../services/submissions'

const metrics = {
  ALL: { label: 'Total submissions', note: 'Files from all Sellers', icon: Files, tone: 'blue' },
  NOT_REQUESTED: {
    label: 'Awaiting processing',
    note: 'Ready for a Manager',
    icon: Inbox,
    tone: 'sand',
  },
  QUEUED: { label: 'Queued', note: 'Waiting for a worker', icon: Clock3, tone: 'violet' },
  RUNNING: { label: 'Running', note: 'Imports in progress', icon: Activity, tone: 'blue' },
  SUCCEEDED: { label: 'Completed', note: 'Sealed receipts', icon: CircleCheck, tone: 'teal' },
  FAILED: { label: 'Failed', note: 'Needs attention', icon: CircleAlert, tone: 'bad' },
  INTERRUPTED: {
    label: 'Interrupted',
    note: 'Processing stopped',
    icon: PauseCircle,
    tone: 'sand',
  },
}

type Filter = ProcessingState | 'ALL'
const cards: Record<AppRole, Filter[]> = {
  Seller: ['ALL', 'NOT_REQUESTED', 'RUNNING', 'SUCCEEDED'],
  Manager: ['NOT_REQUESTED', 'QUEUED', 'RUNNING', 'SUCCEEDED'],
  Admin: ['ALL', 'SUCCEEDED', 'RUNNING', 'FAILED'],
}
const attention = ['FAILED', 'INTERRUPTED'] as const

function filteredPath(path: string, state: Filter) {
  return state === 'ALL' ? path : path + '?state=' + state
}

function RecentReceipt({
  api,
  page,
  detailPath,
}: {
  api: SubmissionApi
  page: SubmissionPage
  detailPath: string
}) {
  const item = page.results[0]
  const execution = item?.execution
  const [receipt, setReceipt] = useState<ReceiptResponse | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    if (!execution?.receipt_available || execution.state !== 'SUCCEEDED') return
    let active = true
    async function read(id: string) {
      try {
        const run = await api.getExecution(id)
        if (!active) return
        if (
          run.id !== id ||
          run.submission_id !== item.id ||
          run.state !== 'SUCCEEDED' ||
          !run.receipt_available
        )
          throw new Error('Receipt unavailable for this submission.')
        const result = await api.getReceipt(id)
        if (!active) return
        executionEvidence(run, result)
        setReceipt(result)
      } catch (cause) {
        if (active) setError(cause instanceof Error ? cause.message : 'Receipt unavailable.')
      }
    }
    void read(execution.id)
    return () => {
      active = false
    }
  }, [api, execution, item])

  return (
    <Card
      title="Most recent completed submission"
      icon={FileCheck2}
      action={item && <MoreLink to={importLink(detailPath, item.id)}>Open receipt</MoreLink>}
    >
      {!item ? (
        <Empty>Your first completed import will appear here.</Empty>
      ) : error || !execution?.receipt_available ? (
        <Notice error>{error || 'Receipt unavailable.'}</Notice>
      ) : !receipt ? (
        <Busy>Reading receipt</Busy>
      ) : (
        <div className="receipt-preview padded">
          <div className="file-cell">
            <span className="file-icon">
              <FileCheck2 size={18} />
            </span>
            <div>
              <strong>{item.original_filename}</strong>
              <small>
                Sealed <ImportTime value={receipt.sealed_at} />
              </small>
            </div>
          </div>
          <div>
            <small>Rows received</small>
            <strong>{number(receipt.counts.source_rows)}</strong>
          </div>
          <div>
            <small>Interpreted (SAFE)</small>
            <strong>{number(receipt.counts.safe_rows)}</strong>
          </div>
          <div>
            <small>Unresolved</small>
            <strong>{number(receipt.counts.unresolved_rows)}</strong>
          </div>
        </div>
      )}
    </Card>
  )
}

type DashboardData = Partial<Record<Filter, SubmissionPage | null>>

export function ImportDashboard({
  api,
  role,
  listPath,
  detailPath,
}: {
  api: SubmissionApi
  role: AppRole
  listPath: string
  detailPath: string
}) {
  const [data, setData] = useState<DashboardData>({})
  const [refresh, setRefresh] = useState(0)
  const [updated, setUpdated] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    const filters = new Set<Filter>(['ALL', ...cards[role]])
    if (role === 'Manager') attention.forEach((state) => filters.add(state))
    setData({})
    setUpdated('')
    setError('')
    // Each count is Django's full, role-scoped total. Fetch rows only for the visible previews.
    async function read() {
      const result: DashboardData = {}
      await Promise.all(
        Array.from(filters, async (state) => {
          try {
            result[state] =
              state === 'ALL'
                ? await api.listSubmissions(1, undefined, 4)
                : await api.listSubmissions(1, state, 1)
          } catch (cause) {
            result[state] = null
            if (active)
              setError(cause instanceof Error ? cause.message : 'Some totals are unavailable.')
          }
        }),
      )
      if (active) {
        setData(result)
        setUpdated(new Date().toISOString())
      }
    }
    void read()
    return () => {
      active = false
    }
  }, [api, role, refresh])

  function count(state: Filter) {
    const value = data[state]
    if (value === undefined) return '…'
    return value === null ? '—' : number(value.count)
  }
  function note(state: Filter) {
    if (data[state] === null) return 'Unavailable'
    if (state === 'ALL' && role === 'Seller') return 'Files you uploaded'
    return metrics[state].note
  }
  return (
    <>
      <div className="metrics import-metrics" aria-label="Submission totals" aria-busy={!updated}>
        {cards[role].map((state) => (
          <a
            key={state}
            href={filteredPath(listPath, state)}
            aria-label={
              metrics[state].label + ', ' + (data[state] === null ? 'Unavailable' : count(state))
            }
          >
            <Metric {...metrics[state]} value={count(state)} note={note(state)} />
          </a>
        ))}
      </div>
      {error && <Notice error>{error}</Notice>}
      <Card
        title="Recent submissions"
        icon={Inbox}
        action={
          <MoreLink to={listPath}>{role === 'Seller' ? 'My submissions' : 'View all'}</MoreLink>
        }
      >
        {!updated ? (
          <Busy>Loading submissions</Busy>
        ) : data.ALL ? (
          <SubmissionTable
            items={data.ALL.results}
            detailPath={detailPath}
            empty={
              role === 'Seller' ? 'Upload a sales file to get started.' : 'No submissions yet.'
            }
          />
        ) : (
          <Empty>Submission list unavailable.</Empty>
        )}
        <div className="import-toolbar">
          <small>
            {updated && (
              <>
                Last checked <ImportTime value={updated} />
              </>
            )}
          </small>
          <button className="more" disabled={!updated} onClick={() => setRefresh((n) => n + 1)}>
            <RefreshCw size={14} />
            Refresh dashboard
          </button>
        </div>
      </Card>
      {role === 'Seller' && data.SUCCEEDED && (
        <RecentReceipt api={api} page={data.SUCCEEDED} detailPath={detailPath} />
      )}
      {role === 'Manager' && (
        <Card title="Needs attention" icon={ListChecks}>
          <div className="import-attention">
            {attention.map((state) => {
              const { icon: Icon, label, tone } = metrics[state]
              return (
                <a key={state} href={filteredPath(listPath, state)}>
                  <span className={'icon-box ' + tone}>
                    <Icon size={17} />
                  </span>
                  <span>{label} imports</span>
                  <strong>{data[state] === null ? 'Unavailable' : count(state)}</strong>
                  <ArrowRight size={16} />
                </a>
              )
            })}
          </div>
        </Card>
      )}
    </>
  )
}
