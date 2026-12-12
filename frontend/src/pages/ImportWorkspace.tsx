import { useEffect, useRef, useState, type FormEvent } from 'react'
import type { AppRole } from '../auth/roleAdapter'
import {
  Badge,
  Busy,
  Card,
  Empty,
  Field,
  Heading,
  LinkButton,
  Notice,
  Table,
} from '../components/ui'
import { href, importContractPreview } from '../routes'
import { ApiError } from '../services/apiClient'
import type { AuthenticatedUser } from '../services/contracts'
import {
  importProfile,
  stages,
  type ProcessingState,
  type SubmissionApi,
  type SubmissionPage,
  type SubmissionResponse,
} from '../services/submissions'
import { ImportDetail } from './ImportDetail'

export function supportsImportPage(role: AppRole, slug: string) {
  if (slug === 'dashboard') return true
  if (role === 'Seller') return slug === 'submit' || slug === 'status'
  if (role === 'Manager') return slug === 'submissions' || slug === 'batch'
  return slug === 'submissions'
}

function SubmissionUpload({ api, statusPath }: { api: SubmissionApi; statusPath: string }) {
  const input = useRef<HTMLInputElement>(null)
  const requestKey = useRef<string | null>(null)
  const sending = useRef(false)
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [rejected, setRejected] = useState(false)
  const [registered, setRegistered] = useState<SubmissionResponse | null>(null)

  function choose(next: File | null) {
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
      if (input.current) input.current.value = ''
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
    <Card title="Upload a sales file">
      <form className="padded form-layout narrow" onSubmit={upload}>
        <Field
          label="Sales file"
          hint="Supported presentation layouts · CSV or XLSX · up to 50 MiB"
        >
          <input
            ref={input}
            type="file"
            accept=".csv,.xlsx"
            disabled={busy}
            onChange={(event) => choose(event.target.files?.[0] ?? null)}
          />
        </Field>
        <p>
          Import profile <strong>{importProfile}</strong>
        </p>
        {error && <Notice error>{error}</Notice>}
        {error && requestKey.current && !rejected && (
          <p>Retry sends the same file with its original request key.</p>
        )}
        <div className="action-row">
          <button className="btn primary" disabled={!file || busy || rejected}>
            {busy
              ? 'Uploading…'
              : requestKey.current && error && !rejected
                ? 'Retry upload'
                : 'Upload file'}
          </button>
          {error && file && !busy && (
            <button
              type="button"
              className="btn secondary"
              onClick={() => {
                choose(null)
                if (input.current) {
                  input.current.value = ''
                  input.current.focus()
                }
              }}
            >
              Start a new upload
            </button>
          )}
        </div>
        {registered && (
          <>
            <Notice>
              Registered {registered.original_filename} · {registered.id}
            </Notice>
            <LinkButton to={statusPath + '?id=' + encodeURIComponent(registered.id)}>
              Open submission status
            </LinkButton>
          </>
        )}
      </form>
    </Card>
  )
}

function ImportRegister({ api, detailPath }: { api: SubmissionApi; detailPath: string }) {
  const [page, setPage] = useState(1)
  const [filter, setFilter] = useState<ProcessingState | ''>('')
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
    <Card title="Submission register">
      <div className="filters">
        <select
          aria-label="Filter by execution status"
          value={filter}
          onChange={(e) => {
            setFilter(e.target.value as ProcessingState | '')
            setPage(1)
          }}
        >
          <option value="">All statuses</option>
          {Object.entries(stages).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <button className="btn secondary" onClick={() => setRefresh((n) => n + 1)}>
          Refresh list
        </button>
      </div>
      {error ? (
        <Notice error>{error}</Notice>
      ) : !data ? (
        <Busy>Loading submissions</Busy>
      ) : (
        <>
          <Table
            headers={['Sales file', 'Submitted by', 'Registered (UTC)', 'Processing']}
            rows={data.results.map((s) => [
              <a className="table-link" href={detailPath + '?id=' + encodeURIComponent(s.id)}>
                {s.original_filename}
              </a>,
              s.submitted_by.username,
              s.created_at,
              <Badge>{stages[s.processing_state]}</Badge>,
            ])}
            empty="No submissions match this view."
          />
          <div className="padded action-row">
            <span>
              {data.count} submissions · Page {page}
            </span>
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
        </>
      )}
    </Card>
  )
}

export function ImportWorkspace({
  user,
  slug,
  selected,
  api,
}: {
  user: AuthenticatedUser
  slug: string
  selected: string | null
  api: SubmissionApi
}) {
  const seller = user.appRole === 'Seller'
  const manager = user.appRole === 'Manager'
  const listPath = href(user.appRole, seller ? 'status' : 'submissions')
  const detailPath = manager ? href('Manager', 'batch') : listPath
  const upload = seller && slug === 'submit'
  const dashboard = slug === 'dashboard'
  return (
    <>
      <Heading
        title={
          dashboard
            ? user.appRole + ' dashboard'
            : upload
              ? 'Submit data'
              : selected
                ? 'Import status and receipt'
                : 'Submissions'
        }
        sub={[
          importContractPreview ? 'API contract preview · Fixture responses only' : 'Sales imports',
          user.businessName,
        ]
          .filter(Boolean)
          .join(' · ')}
        action={
          !dashboard && selected ? (
            <LinkButton to={listPath}>All submissions</LinkButton>
          ) : undefined
        }
      />
      {user.appRole === 'Admin' && (
        <Notice>Read-only access. Sellers upload files and Managers start processing.</Notice>
      )}
      {dashboard ? (
        <Card title="Sales import workspace">
          <div className="padded action-row">
            {seller && (
              <LinkButton primary to={href('Seller', 'submit')}>
                Upload a sales file
              </LinkButton>
            )}
            <LinkButton primary={!seller} to={listPath}>
              {seller ? 'My submissions' : 'Open submissions'}
            </LinkButton>
          </div>
        </Card>
      ) : upload ? (
        <SubmissionUpload api={api} statusPath={listPath} />
      ) : selected ? (
        <ImportDetail api={api} submissionId={selected} canStart={manager} />
      ) : slug === 'batch' ? (
        <Card title="Select a submission">
          <Empty>
            <LinkButton to={listPath}>Open submission register</LinkButton>
          </Empty>
        </Card>
      ) : (
        <ImportRegister api={api} detailPath={detailPath} />
      )}
    </>
  )
}
