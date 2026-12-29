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
  channelLabel,
  salesChannels,
  type ImportSource,
  type ProcessingState,
  type SalesChannel,
  type SourceKind,
  type SubmissionApi,
  type SubmissionPage,
  type SubmissionResponse,
} from '../services/submissions'
import { ImportDetail } from './ImportDetail'
import { ImportDashboard } from './ImportDashboard'
import '../styles/imports.css'

const kindOf = (file: File): SourceKind => (/\.xlsx$/i.test(file.name) ? 'EXCEL' : 'CSV')

// The template option's value. An empty value means the Seller has not chosen yet.
const templateLayout = 'TEMPLATE'

// Which layout the file uses: the presentation template, or a shop's own columns.
function LayoutChoice({
  api,
  file,
  value,
  disabled,
  onChange,
}: {
  api: SubmissionApi
  file: File | null
  value: string
  disabled: boolean
  onChange: (id: string) => void
}) {
  const [sources, setSources] = useState<ImportSource[] | null>(null)
  const [loadError, setLoadError] = useState('')
  const [adding, setAdding] = useState(false)
  const [name, setName] = useState('')
  const [kind, setKind] = useState<SourceKind>('CSV')
  const [channel, setChannel] = useState<SalesChannel | ''>('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    api.listImportSources().then(
      (page) => active && setSources(page.results),
      (cause: Error) => active && setLoadError(cause.message),
    )
    return () => {
      active = false
    }
  }, [api])
  useEffect(() => {
    if (file) setKind(kindOf(file))
  }, [file])
  const fileKind = file ? kindOf(file) : null
  const chosen = sources?.find((source) => source.id === value)
  // A source of the other file type cannot take this file.
  useEffect(() => {
    if (chosen && fileKind && chosen.source_kind !== fileKind) onChange('')
  }, [chosen, fileKind, onChange])

  async function add(event: { preventDefault: () => void }) {
    event.preventDefault()
    if (saving || !name.trim() || !channel) return
    setSaving(true)
    setError('')
    try {
      const created = await api.createImportSource(name.trim(), kind, channel)
      setSources((current) =>
        [...(current ?? []), created].sort((a, b) => a.name.localeCompare(b.name)),
      )
      if (!fileKind || fileKind === created.source_kind) onChange(created.id)
      setAdding(false)
      setName('')
      setChannel('')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The import source could not be saved.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="layout-choice stack">
      <label className="field">
        <span>File layout</span>
        <select
          aria-label="File layout"
          value={value}
          disabled={disabled || (!sources && !loadError)}
          onChange={(event) => onChange(event.target.value)}
        >
          <option value="" disabled>
            Choose the file layout
          </option>
          <option value={templateLayout}>DataXAi presentation template · no mapping needed</option>
          {(sources ?? [])
            .filter((source) => !fileKind || source.source_kind === fileKind)
            .map((source) => (
              <option key={source.id} value={source.id}>
                {source.name} · {channelLabel(source.sales_channel)} ·{' '}
                {source.source_kind === 'EXCEL' ? 'Excel' : 'CSV'} ·{' '}
                {source.latest_version
                  ? 'mapping version ' + number(source.latest_version.version)
                  : 'not mapped yet'}
              </option>
            ))}
        </select>
        <small>
          Choose your shop's own layout, or add one, to match its columns after the upload. Mapped
          files use Pakistani rupees, Pakistan time and day/month/year dates.
        </small>
      </label>
      {loadError && (
        // The template upload still works without the list, so this is a note, not an alert.
        <div className="soft-note" role="status">
          Shop layouts are unavailable: {loadError}
        </div>
      )}
      {!adding ? (
        <div>
          <button
            type="button"
            className="btn secondary"
            disabled={disabled}
            onClick={() => setAdding(true)}
          >
            Add a shop layout
          </button>
        </div>
      ) : (
        <div className="new-source stack" role="group" aria-label="New shop layout">
          <label className="field">
            <span>Layout name</span>
            <input
              value={name}
              maxLength={100}
              placeholder="For example: Shop sales export"
              onChange={(event) => setName(event.target.value)}
              onKeyDown={(event) => {
                // Enter saves the layout here; it must not submit the upload form around it.
                if (event.key === 'Enter') void add(event)
              }}
            />
          </label>
          <label className="field">
            <span>File type</span>
            <select
              value={kind}
              disabled={!!fileKind}
              onChange={(event) => setKind(event.target.value as SourceKind)}
            >
              <option value="CSV">CSV</option>
              <option value="EXCEL">Excel (.xlsx)</option>
            </select>
          </label>
          <label className="field">
            <span>Sales channel</span>
            <select
              value={channel}
              onChange={(event) => setChannel(event.target.value as SalesChannel)}
            >
              <option value="" disabled>
                Choose where these sales were made
              </option>
              {salesChannels.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
          {error && <Notice error>{error}</Notice>}
          <div className="action-row">
            <button
              type="button"
              className="btn primary"
              disabled={saving || !name.trim() || !channel}
              onClick={add}
            >
              {saving ? 'Saving…' : 'Save layout'}
            </button>
            <button
              type="button"
              className="btn secondary"
              disabled={saving}
              onClick={() => {
                setAdding(false)
                setError('')
              }}
            >
              Cancel
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

function SubmissionUpload({ api, statusPath }: { api: SubmissionApi; statusPath: string }) {
  const input = useRef<HTMLInputElement>(null)
  const [layout, setLayout] = useState('')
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
    if (!file || !layout || sending.current || rejected) return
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
      const saved = await api.upload(
        file,
        requestKey.current,
        layout === templateLayout ? undefined : layout,
      )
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
          <LayoutChoice
            api={api}
            file={file}
            value={layout}
            disabled={busy}
            onChange={(id) => {
              if (sending.current) return
              // A different layout is a different upload, so it gets a new key.
              requestKey.current = null
              setLayout(id)
              setRejected(false)
              setError('')
            }}
          />
          <div className="action-row">
            <button className="btn primary" disabled={!file || !layout || busy || rejected}>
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
          {file && !layout && !busy && (
            <p className="muted">Choose the file layout to upload this file.</p>
          )}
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
              <p>
                {registered.mapping_state === 'NEEDS_MAPPING'
                  ? 'Open the submission to match its columns, preview the file and confirm the mapping.'
                  : 'Open the submission to check processing and receipt availability.'}
              </p>
              <LinkButton to={importLink(statusPath, registered.id)}>
                {registered.mapping_state === 'NEEDS_MAPPING'
                  ? 'Match the columns'
                  : 'Open submission status'}
              </LinkButton>
            </div>
          )}
        </form>
      </Card>
      <Card title="Import guide" icon={ListChecks}>
        <div className="padded stack">
          <div>
            <h3>File layout</h3>
            <p>
              Upload your shop's own sales export with a shop layout and match its columns once. The
              DataXAi order sheet works the same way, and its columns are matched for you.
            </p>
            <p className="action-row">
              <a className="table-link" href="templates/dataxai-order-sheet.csv" download>
                Order sheet (CSV)
              </a>
              <a className="table-link" href="templates/dataxai-order-sheet.xlsx" download>
                Order sheet (Excel)
              </a>
            </p>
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
          canMap={seller}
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
