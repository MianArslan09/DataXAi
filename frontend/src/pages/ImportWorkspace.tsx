import { useEffect, useRef, useState, type FormEvent } from 'react'
import {
  ArrowLeft,
  CircleCheck,
  FileUp,
  Inbox,
  ListChecks,
  RefreshCw,
  UploadCloud,
} from 'lucide-react'
import { Busy, Card, Heading, LinkButton, Notice } from '../components/ui'
import {
  FileIcon,
  Reference,
  SubmissionTable,
  importLink,
  statusLabels,
} from '../components/ImportUI'
import { href, importContractPreview } from '../routes'
import { ApiError } from '../services/apiClient'
import { number, type AuthenticatedUser } from '../services/contracts'
import {
  type ProcessingState,
  type SubmissionApi,
  type SubmissionPage,
  type SubmissionResponse,
} from '../services/submissions'
import { ImportDetail } from './ImportDetail'
import { ImportDashboard } from './ImportDashboard'
import '../styles/imports.css'

function SubmissionUpload({ api, statusPath }: { api: SubmissionApi; statusPath: string }) {
  const input = useRef<HTMLInputElement>(null)
  const requestKey = useRef<string | null>(null)
  const sending = useRef(false)
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [rejected, setRejected] = useState(false)
  const [registered, setRegistered] = useState<SubmissionResponse | null>(null)

  const [dragging, setDragging] = useState(false)
  function choose(next: File | null) {
    if (sending.current) return
    requestKey.current = null
    setFile(next)
    setError('')
    setRejected(false)
    setRegistered(null)
  }

  async function upload(event: FormEvent) {
    event.preventDefault()
    if (!file || sending.current || rejected) return
    if (!/\.(csv|xlsx)$/i.test(file.name) || file.size === 0 || file.size > 50 * 1024 * 1024) {
      setError('Choose a non-empty CSV or XLSX file of 50 MiB or less.')
      return
    }
    sending.current = true
    setBusy(true)
    setError('')
    try {
      // The file and key identify one action, including manual retry after an uncertain response.
      requestKey.current ??= crypto.randomUUID()
      const saved = await api.upload(file, requestKey.current)
      setRegistered(saved)
      setFile(null)
      requestKey.current = null
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Upload unavailable.')
      if (
        cause instanceof ApiError &&
        cause.status < 500 &&
        cause.status !== 408 &&
        cause.status !== 429
      )
        setRejected(true)
    } finally {
      sending.current = false
      setBusy(false)
    }
  }

  return (
    <div className="wide-grid import-upload">
      <Card title="Upload a sales file" icon={FileUp}>
        <form className="padded form-layout" onSubmit={upload}>
          <label
            className={'import-drop' + (dragging ? ' dragging' : '')}
            onDragOver={(event) => {
              event.preventDefault()
              if (!busy) setDragging(true)
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(event) => {
              event.preventDefault()
              setDragging(false)
              if (busy) return
              const files = event.dataTransfer.files
              if (files.length === 1) choose(files[0])
              else {
                choose(null)
                setError('Choose one sales file at a time.')
              }
            }}
          >
            <input
              ref={input}
              type="file"
              aria-label="Sales file"
              aria-describedby="import-selection"
              accept=".csv,.xlsx"
              disabled={busy}
              onChange={(event) => {
                const next = event.target.files?.[0]
                if (next) choose(next)
                event.target.value = ''
              }}
            />
            {file ? (
              <FileIcon kind={/\.xlsx$/i.test(file.name) ? 'EXCEL' : 'CSV'} />
            ) : (
              <UploadCloud size={32} />
            )}
            <strong id="import-selection" aria-live="polite">
              {file ? file.name : 'Drop a sales file here'}
            </strong>
            <span>
              {file ? number(file.size) + ' bytes' : 'CSV or Excel (.xlsx) · Up to 50 MiB'}
            </span>
            <span className="btn secondary">{file ? 'Choose another file' : 'Browse files'}</span>
          </label>
          <div className="action-row">
            <button className="btn primary" disabled={!file || busy || rejected}>
              <FileUp size={16} />
              {busy
                ? 'Uploading…'
                : requestKey.current && error && !rejected
                  ? 'Retry upload'
                  : 'Upload file'}
            </button>
            {file && !busy && (
              <button
                type="button"
                className="btn secondary"
                onClick={() => {
                  choose(null)
                  input.current?.focus()
                }}
              >
                Clear selection
              </button>
            )}
          </div>
          {error && <Notice error>{error}</Notice>}
          {error && requestKey.current && !rejected && (
            <p className="muted">
              Retrying uses the original upload request to prevent duplicates.
            </p>
          )}
          {registered && (
            <div className="upload-success">
              <div role="status">
                <CircleCheck size={18} />
                <strong>{registered.original_filename} registered</strong>
              </div>
              <Reference label="submission reference" value={registered.id} />
              <p>Open the submission to check processing and receipt availability.</p>
              <LinkButton to={importLink(statusPath, registered.id)}>
                Open submission status
              </LinkButton>
            </div>
          )}
        </form>
      </Card>
      <Card title="Import guide" icon={ListChecks}>
        <div className="padded stack">
          <div>
            <h3>File layout</h3>
            <p>Use the Pakistan retail presentation template in CSV or Excel format.</p>
          </div>
          <div>
            <h3>Processing</h3>
            <p>
              A Manager starts processing after the upload is registered. Follow its progress in
              Submission Status.
            </p>
          </div>
          <div>
            <h3>Receipt</h3>
            <p>
              Open the sealed receipt to see the rows received, staged and interpreted, including
              any unresolved issues.
            </p>
          </div>
        </div>
      </Card>
    </div>
  )
}

function ImportRegister({
  api,
  detailPath,
  initialFilter,
  batch,
}: {
  api: SubmissionApi
  detailPath: string
  initialFilter: string | null
  batch: boolean
}) {
  const [page, setPage] = useState(1)
  const [filter, setFilter] = useState<ProcessingState | ''>(
    initialFilter && Object.hasOwn(statusLabels, initialFilter)
      ? (initialFilter as ProcessingState)
      : '',
  )
  const [refresh, setRefresh] = useState(0)
  const [data, setData] = useState<SubmissionPage | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    setData(null)
    setError('')
    api.listSubmissions(page, filter || undefined).then(
      (result) => {
        if (active) setData(result)
      },
      (cause: Error) => {
        if (active) setError(cause.message)
      },
    )
    return () => {
      active = false
    }
  }, [api, page, filter, refresh])

  return (
    <Card
      title={batch ? 'Select a submission' : 'Submission register'}
      icon={Inbox}
      className="import-register"
    >
      <div className="filters">
        <label>
          Status
          <select
            aria-label="Filter by execution status"
            value={filter}
            onChange={(e) => {
              setFilter(e.target.value as ProcessingState | '')
              setPage(1)
            }}
          >
            <option value="">All statuses</option>
            {Object.entries(statusLabels).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <button className="btn secondary" onClick={() => setRefresh((n) => n + 1)}>
          <RefreshCw size={14} />
          Refresh list
        </button>
      </div>
      {error ? (
        <Notice error>{error}</Notice>
      ) : !data ? (
        <Busy>Loading submissions</Busy>
      ) : (
        <>
          <SubmissionTable
            items={data.results}
            detailPath={detailPath}
            empty="No submissions match this view."
          />
          <div className="import-toolbar">
            <span>
              {number(data.count)} {data.count === 1 ? 'submission' : 'submissions'} · Page{' '}
              {number(page)}
            </span>
            <div className="action-row">
              <button
                className="btn secondary"
                disabled={!data.previous}
                onClick={() => setPage(page - 1)}
              >
                Previous
              </button>
              <button
                className="btn secondary"
                disabled={!data.next}
                onClick={() => setPage(page + 1)}
              >
                Next
              </button>
            </div>
          </div>
        </>
      )}
    </Card>
  )
}

export function ImportWorkspace({
  user,
  slug,
  selected,
  filter,
  api,
}: {
  user: AuthenticatedUser
  slug: string
  selected: string | null
  filter: string | null
  api: SubmissionApi
}) {
  const seller = user.appRole === 'Seller'
  const manager = user.appRole === 'Manager'
  const listPath = href(user.appRole, seller ? 'status' : 'submissions')
  const detailPath = manager ? href('Manager', 'batch') : listPath
  const upload = seller && slug === 'submit'
  const dashboard = slug === 'dashboard'
  const detail = !dashboard && !upload && selected
  const title = dashboard
    ? user.appRole + ' dashboard'
    : upload
      ? 'Submit data'
      : detail
        ? 'Import status and receipt'
        : slug === 'batch'
          ? 'Batch processing'
          : seller
            ? 'My submissions'
            : 'Submissions'
  const subtitle = importContractPreview
    ? 'API contract preview · Fixture responses only'
    : 'Sales imports'
  let action
  if (detail || upload) {
    action = (
      <LinkButton to={listPath}>
        <ArrowLeft size={16} />
        All submissions
      </LinkButton>
    )
  } else if (seller) {
    action = (
      <LinkButton primary to={href('Seller', 'submit')}>
        <FileUp size={16} />
        Upload a sales file
      </LinkButton>
    )
  } else if (dashboard) {
    action = (
      <LinkButton primary to={listPath}>
        <Inbox size={16} />
        Open submissions
      </LinkButton>
    )
  }
  return (
    <div className="imports">
      <Heading title={title} sub={subtitle + ' · ' + user.businessName} action={action} />
      {user.appRole === 'Admin' && (
        <div className="soft-note admin-access">
          Read-only access to all imports for this business. Sellers upload files and Managers start
          processing.
        </div>
      )}
      {dashboard ? (
        <ImportDashboard
          role={user.appRole}
          api={api}
          listPath={listPath}
          detailPath={detailPath}
        />
      ) : upload ? (
        <SubmissionUpload api={api} statusPath={listPath} />
      ) : detail ? (
        <ImportDetail
          api={api}
          submissionId={detail}
          canStart={manager}
          validationPath={seller ? undefined : href(user.appRole, 'validation')}
        />
      ) : (
        <ImportRegister
          api={api}
          detailPath={detailPath}
          initialFilter={filter}
          batch={slug === 'batch'}
        />
      )}
    </div>
  )
}
