import { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowLeft,
  CircleAlert,
  CircleCheck,
  CircleMinus,
  ClipboardCheck,
  Copy,
  Database,
  Files,
  ListChecks,
  Play,
  RefreshCw,
  TriangleAlert,
} from 'lucide-react'
import type { AppRole } from '../auth/roleAdapter'
import { Badge, Busy, Card, Heading, LinkButton, MoreLink, Notice, Table } from '../components/ui'
import { FileIcon, ImportTime, Reference, formatName, importLink } from '../components/ImportUI'
import { href, importContractPreview } from '../routes'
import { ApiError } from '../services/apiClient'
import { number, type AuthenticatedUser } from '../services/contracts'
import {
  fieldChecks,
  type DatasetCheck,
  type FieldCheck,
  type Finding,
  type Page,
  type ValidationApi,
  type ValidationListItem,
  type ValidationReport,
  type ValidationResponse,
  type ValidationState,
} from '../services/validation'
import '../styles/imports.css'
import '../styles/validation.css'

const stateLabels: Record<ValidationState, string> = {
  NOT_REQUESTED: 'Not validated',
  QUEUED: 'Queued',
  RUNNING: 'Running',
  SUCCEEDED: 'Completed',
  FAILED: 'Failed',
}

const checkText: Record<FieldCheck, { code: string; name: string; meaning: string }> = {
  VALUE_UNREADABLE: {
    code: 'R01',
    name: 'Value cannot be read',
    meaning: 'A quantity, price or number is not written as a plain number.',
  },
  DATE_UNRESOLVED: {
    code: 'R02',
    name: 'Date is not clear',
    meaning: 'The sale date or time is missing or cannot be understood.',
  },
  INVOICE_NUMBER_REQUIRED: {
    code: 'R03',
    name: 'Order number missing',
    meaning: 'The sale has no order number.',
  },
  REQUIRED_VALUE_MISSING: {
    code: 'R04',
    name: 'Required value missing',
    meaning: 'The product code, quantity or price is empty.',
  },
  UNIT_PRICE_NEGATIVE: {
    code: 'R05',
    name: 'Negative price',
    meaning: 'The price for one unit is below zero.',
  },
  SIGN_CONFLICT_UNEXPLAINED: {
    code: 'R06',
    name: 'Return does not match',
    meaning: 'The quantity sign and the cancellation mark disagree. The sale is not held.',
  },
}

const fieldNames: Record<string, string> = {
  invoice_no: 'Order number',
  stock_code: 'Product code',
  description: 'Product name',
  quantity: 'Quantity',
  invoice_date: 'Sale date',
  unit_price: 'Unit price',
  external_customer_id: 'Customer ID',
  country: 'Country',
}

const reasons: Record<string, string> = {
  PRICE_UNPARSEABLE: 'Not written as a plain number',
  QUANTITY_UNPARSEABLE: 'Not written as a plain number',
  QUANTITY_FRACTIONAL: 'Not a whole number',
  PRICE_TOO_MANY_DECIMALS: 'Too many decimal places',
  PRICE_TOO_LARGE: 'Larger than the system can store',
  QUANTITY_OUT_OF_RANGE: 'Larger than the system can store',
  MISSING_DATE: 'The date is empty',
  DATE_ONLY: 'The time is missing',
  UNSUPPORTED_DATE_FORMAT: 'The date format is not supported',
  AMBIGUOUS_DATE_FORMAT: 'Day and month cannot be told apart',
  DATE_ORDER_CONFLICT: 'Day and month are in the wrong order',
  INVALID_CALENDAR_DATE: 'This date does not exist',
  NO_RETURNS_DECLARED: 'A negative quantity, but the shop declared no returns',
  STATUS_DISAGREES: 'The quantity and the order status disagree',
}

const emptyReasons: Partial<Record<FieldCheck, string>> = {
  INVOICE_NUMBER_REQUIRED: 'The cell has no value',
  REQUIRED_VALUE_MISSING: 'The cell has no value',
  UNIT_PRICE_NEGATIVE: 'The price is below zero',
  SIGN_CONFLICT_UNEXPLAINED: 'Quantity and cancellation mark disagree',
}

function reasonText(finding: Finding) {
  if (!finding.reason) return emptyReasons[finding.check] ?? 'No further detail'
  const known = reasons[finding.reason]
  if (known) return known
  const words = finding.reason.replace(/_/g, ' ').toLowerCase()
  return words[0].toUpperCase() + words.slice(1)
}

function percent(value: number | null) {
  if (value === null) return 'Not assessed'
  const shown = value * 100
  if (shown > 0 && shown < 0.01) return 'under 0.01%'
  return shown.toLocaleString('en-GB', { maximumFractionDigits: 2 }) + '%'
}

const outcomes = {
  PASSED: { label: 'Passed', tone: 'good', icon: CircleCheck },
  WARNING: { label: 'Warning', tone: 'warn', icon: TriangleAlert },
  FAILED: { label: 'Failed', tone: 'bad', icon: CircleAlert },
  NOT_ASSESSED: { label: 'Not assessed', tone: 'neutral', icon: CircleMinus },
} as const

function Outcome({ status }: { status: DatasetCheck['status'] }) {
  const { label, tone, icon: Icon } = outcomes[status]
  return (
    <span className={'badge ' + tone}>
      <Icon size={12} />
      {label}
    </span>
  )
}

function Results({ report }: { report: ValidationReport }) {
  const { summary } = report
  const repeats = summary.duplicates
  const tiles = [
    {
      label: 'Rows checked',
      value: summary.rows,
      note: 'Every stored row of this import',
      icon: Database,
      tone: 'blue',
    },
    {
      label: 'Rows with a problem',
      value: summary.affected_rows,
      note: 'Flagged by R01 to R06; repeats are separate',
      icon: ListChecks,
      tone: 'violet',
    },
    {
      label: 'Rows without a hold',
      value: summary.rows - summary.held_rows,
      note: 'No check held these rows back',
      icon: CircleCheck,
      tone: 'teal',
    },
    {
      label: 'Rows held',
      value: summary.held_rows,
      note: 'Kept back until someone decides',
      icon: CircleAlert,
      tone: 'sand',
    },
  ]
  return (
    <Card
      title="Validation result"
      icon={ClipboardCheck}
      className="sealed-receipt"
      action={<Reference label="validation run reference" value={report.run_id} />}
    >
      <div className="receipt-body">
        <table className="receipt-tiles" aria-label="Validation row counts" role="table">
          <thead className="import-sr-only" role="rowgroup">
            <tr role="row">
              <th>Measure</th>
              <th>Rows</th>
              <th>Meaning</th>
            </tr>
          </thead>
          <tbody role="rowgroup">
            {tiles.map(({ label, value, note, icon: Icon, tone }) => (
              <tr key={label} role="row">
                <th scope="row" role="rowheader">
                  {label}
                  <span className={'icon-box ' + tone}>
                    <Icon size={17} aria-hidden="true" />
                  </span>
                </th>
                <td role="cell">{number(value)}</td>
                <td role="cell">{note}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {summary.rows > 0 && (
          <div className="outcome-strip" aria-hidden="true">
            <span style={{ flexGrow: summary.rows - summary.held_rows }} />
            <span style={{ flexGrow: summary.held_rows }} />
          </div>
        )}
        <div className="receipt-key">
          <span>
            <i />
            Rows without a hold are not published yet. Publishing is a later step.
          </span>
          <span>
            <i />
            Held rows stay unchanged. Validation never edits a sale.
          </span>
        </div>
      </div>
      <div className="validation-table">
        <Table
          headers={['Row check', 'Passed', 'Flagged', 'Not assessed', 'Pass rate']}
          rows={[
            ...fieldChecks.map((check) => {
              const counts = summary.checks[check]
              return [
                <span className="check-name">
                  <strong>
                    {checkText[check].name} <small>{checkText[check].code}</small>
                  </strong>
                  <small>{checkText[check].meaning}</small>
                </span>,
                number(counts.passed),
                <span className={counts.flagged ? 'flag-count' : ''}>
                  {number(counts.flagged)}
                </span>,
                number(counts.not_assessed),
                percent(counts.pass_rate),
              ]
            }),
            [
              <span className="check-name">
                <strong>
                  Possible repeated sale <small>R07</small>
                </strong>
                <small>The row matches an earlier one. Both sales are kept.</small>
              </span>,
              number(repeats.passed),
              <span className={repeats.candidates ? 'flag-count' : ''}>
                {number(repeats.candidates)}
              </span>,
              number(0),
              percent(summary.rows ? repeats.passed / summary.rows : null),
            ],
          ]}
        />
      </div>
    </Card>
  )
}

const useNames = {
  publication: 'Sales records',
  product_demand: 'Product demand',
  customer_value: 'Customer spending',
} as const

function datasetName(check: DatasetCheck) {
  if (check.check_code === 'DS01') return 'All rows accounted for'
  if (check.check_code === 'DS02') return 'Sales without a customer'
  return check.subject ? checkText[check.subject].name : check.check_code
}

function WholeFile({ report }: { report: ValidationReport }) {
  const { summary } = report
  return (
    <div className="wide-grid validation-pair">
      <Card title="Whole-file checks" icon={ListChecks}>
        <div className="validation-table">
          <Table
            headers={['Check', 'Measured', 'Limit', 'Result']}
            rows={summary.dataset_checks.map((check) => [
              datasetName(check),
              percent(check.measured_value),
              (check.check_code === 'DS01' ? 'exactly ' : 'up to ') + percent(check.threshold),
              <Outcome status={check.status} />,
            ])}
          />
        </div>
      </Card>
      <Card title="What the rows can be used for" icon={Files}>
        <div className="validation-table">
          <Table
            headers={['Use', 'Pass', 'Held', 'Left out']}
            rows={(Object.keys(useNames) as (keyof typeof useNames)[]).map((use) => [
              useNames[use],
              number(summary.uses[use].passes),
              number(summary.uses[use].held),
              number(summary.uses[use].excluded),
            ])}
          />
        </div>
        <p className="soft-note validation-note">
          Left out means a delivery charge or similar item, or a guest sale when customer spending
          is studied.
        </p>
      </Card>
    </div>
  )
}

function rowName(batch: number, position: number) {
  return 'Batch ' + number(batch) + ', row ' + number(position + 1)
}

function Repeats({ report }: { report: ValidationReport }) {
  const { duplicates } = report.summary
  const { CONFIRMED, NOT_CONFIRMED } = report.duplicate_samples
  if (!duplicates.candidates) return null
  const rows = [
    ...CONFIRMED.map((pair) => ({ pair, basis: 'All stored values match' })),
    ...NOT_CONFIRMED.map((pair) => ({ pair, basis: 'Match could not be fully confirmed' })),
  ]
  return (
    <Card className="import-batches">
      <details>
        <summary>
          <Copy size={17} />
          Possible repeated sales ({number(duplicates.candidates)})
        </summary>
        <div className="import-table">
          <Table
            headers={['Row', 'Matches earlier row', 'How sure']}
            rows={rows.map(({ pair, basis }) => [
              rowName(pair.candidate.batch, pair.candidate.position),
              rowName(pair.first.batch, pair.first.position),
              basis,
            ])}
          />
        </div>
        {rows.length < duplicates.candidates && (
          <p className="soft-note validation-note">
            Showing {number(rows.length)} examples of {number(duplicates.candidates)}.
          </p>
        )}
      </details>
    </Card>
  )
}

function FlaggedRows({
  api,
  submissionId,
  report,
}: {
  api: ValidationApi
  submissionId: string
  report: ValidationReport
}) {
  const [page, setPage] = useState(1)
  const [check, setCheck] = useState<FieldCheck | ''>('')
  const [data, setData] = useState<Page<Finding> | null>(null)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  useEffect(() => {
    let active = true
    setData(null)
    setError('')
    api.findings(submissionId, page, check || undefined).then(
      (result) => active && setData(result),
      (cause: Error) => active && setError(cause.message),
    )
    return () => {
      active = false
    }
  }, [api, submissionId, page, check, refresh])
  return (
    <Card title="Flagged rows" icon={CircleAlert} className="import-register">
      <div className="filters">
        <label>
          Check
          <select
            aria-label="Filter by check"
            value={check}
            onChange={(event) => {
              setCheck(event.target.value as FieldCheck | '')
              setPage(1)
            }}
          >
            <option value="">All checks</option>
            {fieldChecks.map((code) => (
              <option key={code} value={code}>
                {checkText[code].name} ({number(report.summary.checks[code].findings)})
              </option>
            ))}
          </select>
        </label>
      </div>
      {error ? (
        <div className="padded stack">
          <Notice error>{error}</Notice>
          <div>
            <button className="btn secondary" onClick={() => setRefresh((n) => n + 1)}>
              <RefreshCw size={14} />
              Try again
            </button>
          </div>
        </div>
      ) : !data ? (
        <Busy>Loading flagged rows</Busy>
      ) : (
        <>
          <div className="validation-table">
            <Table
              headers={['Row', 'Check', 'Field', 'Value in the file', 'Reason']}
              empty="No rows were flagged by this check."
              rows={data.results.map((finding) => [
                rowName(finding.batch_number, finding.position),
                checkText[finding.check].name,
                fieldNames[finding.field] ?? finding.field,
                finding.value_hidden ? (
                  <span className="muted">Hidden</span>
                ) : !finding.value?.trim() ? (
                  <span className="muted">{finding.value ? 'Only spaces' : 'Empty'}</span>
                ) : (
                  <code className="cell-value">{finding.value}</code>
                ),
                reasonText(finding),
              ])}
            />
          </div>
          <div className="import-toolbar">
            <span>
              {number(data.count)} {data.count === 1 ? 'problem' : 'problems'} · Page {number(page)}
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
          <p className="soft-note validation-note">
            Rows are counted within each stored batch, without the heading row. One row can have
            more than one problem.
          </p>
        </>
      )}
    </Card>
  )
}

function Status({
  data,
  canStart,
  busy,
  onStart,
}: {
  data: ValidationResponse
  canStart: boolean
  busy: boolean
  onStart: () => void
}) {
  const active = data.state === 'QUEUED' || data.state === 'RUNNING'
  const button = (label: string) =>
    canStart && (
      <div>
        <button className="btn primary" disabled={busy} onClick={onStart}>
          <Play size={15} />
          {busy ? 'Requesting…' : label}
        </button>
      </div>
    )
  return (
    <Card title="Validation status" icon={ClipboardCheck}>
      <div className="padded import-run">
        {data.state === 'NOT_REQUESTED' && !data.receipt_available && (
          <p>This import has no sealed receipt yet. Validation is possible after processing.</p>
        )}
        {data.state === 'NOT_REQUESTED' && data.receipt_available && (
          <>
            <p>
              {canStart
                ? 'Check every stored row for unreadable values, unclear dates, missing values, negative prices and repeated sales.'
                : 'A Manager can run validation for this import.'}
            </p>
            {button('Run validation')}
          </>
        )}
        {active && (
          <>
            <div className="phase-label">
              <strong>
                {data.state === 'QUEUED' ? 'Waiting for an available worker' : 'Checking the rows'}
              </strong>
            </div>
            <progress aria-label="Validation in progress" />
            <p className="muted">
              This can take a few minutes. You can leave this page and come back.
            </p>
            {data.stale && (
              <div className="worker-warning" role="status">
                <AlertTriangle size={17} />
                <span>The worker is not responding.</span>
              </div>
            )}
          </>
        )}
        {data.state === 'FAILED' && (
          <>
            <Notice error>{data.failure?.message ?? 'Validation failed.'}</Notice>
            <p className="muted">No results were saved. The import itself is unchanged.</p>
            {button('Run validation again')}
          </>
        )}
      </div>
    </Card>
  )
}

function ValidationDetail({
  api,
  submissionId,
  manager,
}: {
  api: ValidationApi
  submissionId: string
  manager: boolean
}) {
  const [data, setData] = useState<ValidationResponse | null>(null)
  const [error, setError] = useState('')
  const [outdated, setOutdated] = useState(false)
  const [busy, setBusy] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const starting = useRef(false)

  useEffect(() => {
    let active = true
    let timer: number | undefined
    const opened = Date.now()
    setError('')
    setOutdated(false)
    async function load() {
      try {
        const current = await api.get(submissionId)
        if (!active) return
        if (current.submission_id !== submissionId)
          throw new Error('The validation does not match this submission.')
        setData(current)
        if (current.state === 'QUEUED' || current.state === 'RUNNING')
          timer = window.setTimeout(() => void load(), Date.now() - opened < 60000 ? 2000 : 5000)
      } catch (cause) {
        if (!active) return
        setData(null)
        setOutdated(cause instanceof ApiError && cause.code === 'validation_report_outdated')
        setError(cause instanceof Error ? cause.message : 'Validation unavailable.')
      }
    }
    void load()
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [api, submissionId, refresh])

  async function start() {
    if (starting.current) return
    starting.current = true
    setBusy(true)
    try {
      await api.start(submissionId)
      setRefresh((n) => n + 1)
    } catch (cause) {
      setData(null)
      setError(cause instanceof Error ? cause.message : 'Validation could not be started.')
    } finally {
      starting.current = false
      setBusy(false)
    }
  }

  if (error)
    return (
      <div className="stack">
        <Notice error>{error}</Notice>
        <div className="action-row">
          <button className="btn secondary" onClick={() => setRefresh((n) => n + 1)}>
            <RefreshCw size={15} />
            Reload
          </button>
          {manager && outdated && (
            <button className="btn secondary" disabled={busy} onClick={start}>
              <Play size={15} />
              Run validation
            </button>
          )}
        </div>
      </div>
    )
  if (!data) return <Busy>Reading validation</Busy>
  return (
    <div className="stack import-detail">
      <Card className="import-summary">
        <div className="file-cell">
          <FileIcon kind={data.source_kind} />
          <div>
            <h2>{data.original_filename}</h2>
            <small>
              {formatName(data.source_kind)} · Submitted by {data.submitted_by}
              {data.finished_at && (
                <>
                  {' '}
                  · Validated <ImportTime value={data.finished_at} />
                </>
              )}
            </small>
          </div>
        </div>
        <div>
          <small>Submission</small>
          <Reference label="submission reference" value={data.submission_id} />
        </div>
        <div aria-live="polite">
          <Badge>{stateLabels[data.state]}</Badge>
        </div>
      </Card>
      {data.report ? (
        <>
          <Results report={data.report} />
          {manager ? (
            <FlaggedRows api={api} submissionId={submissionId} report={data.report} />
          ) : (
            <div className="soft-note">
              The Manager reviews the flagged rows. Administrators see the totals only.
            </div>
          )}
          <WholeFile report={data.report} />
          <Repeats report={data.report} />
          <Card className="import-batches">
            <details>
              <summary>Technical details</summary>
              <dl className="details padded">
                <dt>Validation run</dt>
                <dd>{data.report.run_id}</dd>
                <dt>Requested by</dt>
                <dd>{data.requested_by}</dd>
                <dt>Rules version</dt>
                <dd>{data.report.rules_version}</dd>
                <dt>Limits version</dt>
                <dd>{data.report.thresholds_version}</dd>
                <dt>File profile</dt>
                <dd>{data.report.source_profile}</dd>
                <dt>Result reference</dt>
                <dd>{data.report.summary_digest}</dd>
              </dl>
            </details>
          </Card>
        </>
      ) : (
        <Status data={data} canStart={manager} busy={busy} onStart={start} />
      )}
    </div>
  )
}

function ValidationRegister({ api, path }: { api: ValidationApi; path: string }) {
  const [page, setPage] = useState(1)
  const [refresh, setRefresh] = useState(0)
  const [data, setData] = useState<Page<ValidationListItem> | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    setData(null)
    setError('')
    api.list(page).then(
      (result) => active && setData(result),
      (cause: Error) => active && setError(cause.message),
    )
    return () => {
      active = false
    }
  }, [api, page, refresh])
  return (
    <Card
      title="Imports ready for validation"
      icon={ClipboardCheck}
      className="import-register"
      action={
        <button className="btn secondary" onClick={() => setRefresh((n) => n + 1)}>
          <RefreshCw size={14} />
          Refresh list
        </button>
      }
    >
      {error ? (
        <Notice error>{error}</Notice>
      ) : !data ? (
        <Busy>Loading imports</Busy>
      ) : (
        <>
          <div className="import-table submission-list">
            <Table
              headers={['Sales file', 'Rows', 'Submitted by', 'Receipt sealed', 'Status', 'Action']}
              empty="Imports appear here after processing seals their receipt."
              rows={data.results.map((item) => {
                const link = importLink(path, item.submission_id)
                return [
                  <span className="file-cell">
                    <FileIcon kind={item.source_kind} />
                    <a className="table-link" href={link}>
                      {item.original_filename}
                    </a>
                  </span>,
                  number(item.rows),
                  item.submitted_by,
                  <ImportTime value={item.sealed_at} />,
                  <Badge>{stateLabels[item.state]}</Badge>,
                  <MoreLink to={link}>
                    {item.state === 'SUCCEEDED' ? 'View result' : 'Open'}
                  </MoreLink>,
                ]
              })}
            />
          </div>
          <div className="import-toolbar">
            <span>
              {number(data.count)} {data.count === 1 ? 'import' : 'imports'} · Page {number(page)}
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

export function Validation({
  user,
  selected,
  api,
}: {
  user: AuthenticatedUser
  selected: string | null
  api: ValidationApi
}) {
  const role: AppRole = user.appRole
  const path = href(role, 'validation')
  return (
    <div className="imports">
      <Heading
        title={selected ? 'Validation result' : 'Validation findings'}
        sub={
          (importContractPreview
            ? 'API contract preview · Fixture responses only'
            : 'Data quality checks') +
          ' · ' +
          user.businessName
        }
        action={
          selected ? (
            <LinkButton to={path}>
              <ArrowLeft size={16} />
              All validations
            </LinkButton>
          ) : undefined
        }
      />
      {role === 'Admin' && (
        <div className="soft-note admin-access">
          Read-only access. Managers run validation and review the flagged rows.
        </div>
      )}
      {selected ? (
        <ValidationDetail
          key={selected}
          api={api}
          submissionId={selected}
          manager={role === 'Manager'}
        />
      ) : (
        <ValidationRegister api={api} path={path} />
      )}
    </div>
  )
}
