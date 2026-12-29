import { useEffect, useRef, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  Check,
  CircleAlert,
  CircleCheck,
  ClipboardCheck,
  Clock3,
  Database,
  FileCheck2,
  Inbox,
  Layers,
  LoaderCircle,
  Play,
  RefreshCw,
  Workflow,
} from 'lucide-react'
import { Badge, Busy, Card, LinkButton, Notice, Table } from '../components/ui'
import {
  FileIcon,
  ImportTime,
  Reference,
  formatName,
  importLink,
  statusLabels,
} from '../components/ImportUI'
import { ApiError } from '../services/apiClient'
import { number } from '../services/contracts'
import {
  channelLabel,
  executionEvidence,
  type ConfirmedMapping,
  type ExecutionResponse,
  type ReceiptResponse,
  type SubmissionApi,
  type SubmissionResponse,
} from '../services/submissions'
import { ConfirmedMappingCard, ImportMapping } from './ImportMapping'

const profileNames: Record<string, string> = {
  'pk-presentation': 'Pakistan retail presentation',
  'pk-retail': "Pakistan retail · the shop's own columns",
}
const profileName = (profile: string) => profileNames[profile] ?? profile

function SubmissionSummary({
  submission,
  run,
}: {
  submission: SubmissionResponse
  run?: ExecutionResponse | null
}) {
  return (
    <Card className="import-summary">
      <div className="file-cell">
        <FileIcon kind={submission.source_kind} />
        <div>
          <h2>{submission.original_filename}</h2>
          <small>
            {formatName(submission.source_kind)} · Submitted by {submission.submitted_by.username} ·{' '}
            <ImportTime value={submission.created_at} />
          </small>
        </div>
      </div>
      <div>
        <small>Submission</small>
        <Reference label="submission reference" value={submission.id} />
      </div>
      <div aria-live="polite">
        {run !== null && <Badge>{statusLabels[run?.state ?? submission.processing_state]}</Badge>}
      </div>
    </Card>
  )
}

function SealedReceipt({ receipt, filename }: { receipt: ReceiptResponse; filename: string }) {
  const counts = receipt.counts
  const measures = [
    {
      label: 'Rows received',
      value: counts.source_rows,
      icon: Inbox,
      note: 'Read from the sales file',
      tone: 'blue',
    },
    {
      label: 'Rows staged',
      value: counts.staged_rows,
      icon: Database,
      note: 'Saved to staging',
      tone: 'violet',
    },
    {
      label: 'Interpreted (SAFE)',
      value: counts.safe_rows,
      icon: CircleCheck,
      note: 'Values and dates interpreted',
      tone: 'teal',
    },
    {
      label: 'UNRESOLVED',
      value: counts.unresolved_rows,
      icon: CircleAlert,
      note: 'Conversion or date issues',
      tone: 'sand',
    },
  ]
  return (
    <Card
      title="Sealed import receipt"
      icon={FileCheck2}
      className="sealed-receipt"
      action={<Reference label="receipt reference" value={receipt.receipt_digest} />}
    >
      <div className="receipt-body">
        <div className="receipt-meta">
          <strong>{filename}</strong>
          <span>
            Sealed <ImportTime value={receipt.sealed_at} />
          </span>
          <span>
            {number(counts.source_batches)} {counts.source_batches === 1 ? 'batch' : 'batches'}
          </span>
        </div>
        <table className="receipt-tiles" aria-label="Sealed receipt row counts" role="table">
          <thead className="import-sr-only" role="rowgroup">
            <tr role="row">
              <th>Measure</th>
              <th>Rows</th>
              <th>Meaning</th>
            </tr>
          </thead>
          <tbody role="rowgroup">
            {measures.map(({ label, value, note, icon: Icon, tone }) => (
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
        {counts.staged_rows > 0 && (
          <div className="outcome-strip" aria-hidden="true">
            <span style={{ flexGrow: counts.safe_rows }} />
            <span style={{ flexGrow: counts.unresolved_rows }} />
          </div>
        )}
        <div className="receipt-key">
          <span>
            <i />
            SAFE rows completed interpretation. Validation is a separate step.
          </span>
          <span>
            <i />
            Unresolved rows stay in staging for investigation.
          </span>
        </div>
      </div>
    </Card>
  )
}

function Timeline({
  submission,
  run,
  receipt,
}: {
  submission: SubmissionResponse
  run?: ExecutionResponse | null
  receipt?: ReceiptResponse | null
}) {
  const stopped = run?.state === 'FAILED' || run?.state === 'INTERRUPTED'
  const waiting = run?.state === 'QUEUED'
  const running = run?.state === 'RUNNING'
  const steps = [
    { label: 'File registered', time: submission.created_at, done: true },
    { label: 'Processing requested', time: run?.requested_at, done: !!run },
    {
      label: 'Worker queue',
      done: !!run?.started_at || !!receipt,
      current: waiting,
      hint: waiting ? 'Waiting for a worker' : undefined,
    },
    {
      label: 'Processing started',
      time: run?.started_at,
      done: !!receipt || run?.state === 'SUCCEEDED' || (stopped && !!run?.started_at),
      current: running,
    },
    {
      label: stopped ? 'Processing stopped' : receipt ? 'Receipt sealed' : 'Receipt pending',
      time: stopped ? run.finished_at : receipt?.sealed_at,
      done: !!receipt,
      stopped,
    },
  ]
  return (
    <Card title="Processing timeline" icon={Clock3} className="import-timeline">
      <ol className="timeline">
        {steps.map((step, i) => {
          const state = step.stopped
            ? 'stopped'
            : step.done
              ? 'reached'
              : step.current
                ? 'current'
                : 'pending'
          return (
            <li key={step.label} className={state} aria-current={step.current ? 'step' : undefined}>
              <i aria-hidden="true">
                {step.stopped ? (
                  <CircleAlert size={16} />
                ) : step.done ? (
                  <Check size={15} />
                ) : step.current ? (
                  <LoaderCircle className="spin" size={16} />
                ) : (
                  i + 1
                )}
              </i>
              <div>
                <b>{step.label}</b>
                {step.time ? (
                  <small>
                    <ImportTime value={step.time} precision="seconds" />
                  </small>
                ) : step.hint ? (
                  <small>{step.hint}</small>
                ) : (
                  <span className="import-sr-only">
                    {step.done
                      ? 'Complete'
                      : stopped
                        ? 'Incomplete'
                        : step.current
                          ? 'In progress'
                          : 'Pending'}
                  </span>
                )}
              </div>
            </li>
          )
        })}
      </ol>
    </Card>
  )
}

const phaseLabels: Record<ExecutionResponse['progress']['phase'], string> = {
  WAITING: 'Waiting for an available worker',
  BINDING: 'Preparing the uploaded file',
  PROCESSING: 'Staging and interpreting sales rows',
  SEALED: 'Interpretation complete',
  STOPPED: 'Processing stopped',
}

function RunDetails({
  run,
  receipt,
  submission,
}: {
  run: ExecutionResponse
  receipt: ReceiptResponse | null
  submission: SubmissionResponse
}) {
  const active = run.state === 'QUEUED' || run.state === 'RUNNING'
  const { progress } = run
  return (
    <Card
      title="Execution status"
      icon={Workflow}
      action={<Reference label="processing request" value={run.id} />}
    >
      <div className="padded import-run">
        <div className={progress.phase === 'STOPPED' ? 'phase-label stopped' : 'phase-label'}>
          <Activity size={18} />
          <strong>{phaseLabels[progress.phase]}</strong>
        </div>
        {active && <progress aria-label="Processing in progress" />}
        <div className="import-stats">
          <div>
            <small>Rows saved to staging</small>
            <strong>{number(progress.rows_staged)}</strong>
          </div>
          <div>
            <small>Staged batches</small>
            <strong>{number(progress.batches_staged)}</strong>
          </div>
          <div>
            <small>Interpreted batches</small>
            <strong>{number(progress.batches_interpreted)}</strong>
          </div>
        </div>
        {run.stale && (
          <div className="worker-warning" role="status">
            <AlertTriangle size={17} />
            <span>
              Worker not responding. Last heartbeat <ImportTime value={run.heartbeat_at} />
            </span>
          </div>
        )}
        {run.failure && <Notice error>{run.failure.message}</Notice>}
        {!run.receipt_available && (
          <p className="muted">
            {active
              ? 'Final row counts are available once the receipt is sealed.'
              : 'No sealed receipt is available for this execution.'}
          </p>
        )}
        <details>
          <summary>Technical details</summary>
          <dl className="details">
            <dt>Submission reference</dt>
            <dd>{submission.id}</dd>
            <dt>Processing request</dt>
            <dd>{run.id}</dd>
            <dt>Requested by</dt>
            <dd>{run.requested_by.username}</dd>
            <dt>ETL ingestion ID</dt>
            <dd>{run.ingestion_id}</dd>
            <dt>Import profile</dt>
            <dd>{profileName(run.profile)}</dd>
            {submission.mapping && (
              <>
                <dt>Column mapping</dt>
                <dd>
                  {submission.import_source?.name} · version {number(submission.mapping.version)} ·{' '}
                  {submission.mapping.digest}
                </dd>
              </>
            )}
            <dt>Interpretation version</dt>
            <dd>{run.transformation_version}</dd>
            {receipt && (
              <>
                <dt>Receipt reference</dt>
                <dd>{receipt.receipt_digest}</dd>
              </>
            )}
            {run.failure && (
              <>
                <dt>Failure category</dt>
                <dd>{run.failure.category}</dd>
                <dt>Failure code</dt>
                <dd>{run.failure.code}</dd>
              </>
            )}
          </dl>
        </details>
      </div>
    </Card>
  )
}

function BatchEvidence({ run, filename }: { run: ExecutionResponse; filename: string }) {
  return (
    <Card className="import-batches">
      <details>
        <summary>
          <Layers size={17} />
          Batch evidence
        </summary>
        <div className="import-table">
          <Table
            headers={['Batch', 'Source or worksheet', 'Rows', 'Staged', 'Interpretation completed']}
            rows={run.progress.batches.map((b) => [
              number(b.batch_number),
              b.sheet ?? filename,
              number(b.rows),
              <ImportTime value={b.staged_at} />,
              b.interpreted && b.interpreted_at ? (
                <ImportTime value={b.interpreted_at} />
              ) : (
                'Unavailable'
              ),
            ])}
          />
        </div>
      </details>
    </Card>
  )
}

function ExecutionStatus({
  api,
  submission,
  executionId,
  accepted,
  validationPath,
}: {
  api: SubmissionApi
  submission: SubmissionResponse
  executionId: string
  accepted: ExecutionResponse | null
  validationPath?: string
}) {
  const submissionId = submission.id
  const [run, setRun] = useState<ExecutionResponse | null>(null)
  const [receipt, setReceipt] = useState<ReceiptResponse | null>(null)
  const [receiptPending, setReceiptPending] = useState('')
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    let active = true
    let timer: number | undefined
    const started = Date.now()
    setRun(null)
    setReceipt(null)
    setReceiptPending('')
    setError('')

    async function load(initial?: ExecutionResponse) {
      try {
        const current = initial ?? (await api.getExecution(executionId))
        if (!active) return
        if (current.submission_id !== submissionId || current.id !== executionId)
          throw new Error('The execution does not match this submission.')
        setRun(current)
        if (current.state === 'QUEUED' || current.state === 'RUNNING') {
          timer = window.setTimeout(() => void load(), Date.now() - started < 60000 ? 2000 : 5000)
        } else if (current.state === 'SUCCEEDED' && current.receipt_available) {
          const sealed = await api.getReceipt(executionId)
          if (!active) return
          executionEvidence(current, sealed)
          setReceipt(sealed)
        }
      } catch (cause) {
        if (!active) return
        if (
          cause instanceof ApiError &&
          cause.status === 409 &&
          cause.code === 'receipt_not_ready'
        ) {
          setReceiptPending(cause.message)
          return
        }
        setRun(null)
        setError(cause instanceof Error ? cause.message : 'Execution status unavailable.')
      }
    }
    const inProgress = accepted?.state === 'QUEUED' || accepted?.state === 'RUNNING'
    void load(refresh === 0 && inProgress && accepted ? accepted : undefined)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [api, executionId, submissionId, accepted, refresh])

  return (
    <div className="stack import-detail">
      <SubmissionSummary submission={submission} run={run} />
      {receipt && <SealedReceipt receipt={receipt} filename={submission.original_filename} />}
      {receipt && validationPath && (
        <div>
          <LinkButton primary to={importLink(validationPath, submissionId)}>
            <ClipboardCheck size={16} />
            Open validation
          </LinkButton>
        </div>
      )}
      {error && <Notice error>{error}</Notice>}
      {!error && !run && <Busy>Reading execution status</Busy>}
      {run && (
        <div className="wide-grid import-execution">
          <div className="stack">
            <RunDetails run={run} submission={submission} receipt={receipt} />
            {run.state === 'SUCCEEDED' &&
              run.receipt_available &&
              !receipt &&
              !receiptPending &&
              !error && <Busy>Reading sealed receipt</Busy>}
            {receiptPending && (
              <div className="soft-note" role="status">
                {receiptPending}
              </div>
            )}
            {!!run.progress.batches.length && (
              <BatchEvidence run={run} filename={submission.original_filename} />
            )}
          </div>
          <Timeline submission={submission} run={run} receipt={receipt} />
        </div>
      )}
      {(error || receiptPending || run?.state === 'FAILED' || run?.state === 'INTERRUPTED') && (
        <div>
          <button className="btn secondary" onClick={() => setRefresh((n) => n + 1)}>
            <RefreshCw size={15} />
            Reload status
          </button>
        </div>
      )}
    </div>
  )
}

export function ImportDetail({
  api,
  submissionId,
  canStart,
  canMap = false,
  validationPath,
}: {
  api: SubmissionApi
  submissionId: string
  canStart: boolean
  canMap?: boolean
  validationPath?: string
}) {
  const [submission, setSubmission] = useState<SubmissionResponse | null>(null)
  const [mapping, setMapping] = useState<ConfirmedMapping | null>(null)
  const [remapping, setRemapping] = useState(false)
  const [accepted, setAccepted] = useState<ExecutionResponse | null>(null)
  const [error, setError] = useState('')
  const [starting, setStarting] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const startingNow = useRef(false)

  useEffect(() => {
    let active = true
    setSubmission(null)
    setAccepted(null)
    setMapping(null)
    setRemapping(false)
    setError('')
    async function read() {
      try {
        const current = await api.getSubmission(submissionId)
        if (current.id !== submissionId) throw new Error('The submission reference does not match.')
        const confirmed =
          current.mapping_state === 'CONFIRMED' && !current.execution
            ? await api.getMapping(submissionId)
            : null
        if (confirmed && confirmed.digest !== current.mapping?.digest)
          throw new Error('The confirmed mapping does not match this submission.')
        if (!active) return
        setMapping(confirmed)
        setSubmission(current)
      } catch (cause) {
        if (active) setError(cause instanceof Error ? cause.message : 'Submission unavailable.')
      }
    }
    void read()
    return () => {
      active = false
    }
  }, [api, submissionId, refresh])

  const executionId = accepted?.id ?? submission?.execution?.id
  async function start() {
    if (!submission || !canStart || executionId || startingNow.current) return
    if (submission.mapping_state === 'NEEDS_MAPPING') return
    startingNow.current = true
    setStarting(true)
    setError('')
    try {
      // Starting a mapped file approves exactly the mapping the Manager was shown.
      const digest = submission.mapping_state === 'CONFIRMED' ? mapping?.digest : undefined
      if (submission.mapping_state === 'CONFIRMED' && !digest)
        throw new Error('The confirmed mapping is not loaded. Refresh the submission.')
      const result = await api.startExecution(submission.id, digest)
      if (result.submission_id !== submission.id)
        throw new Error('The processing request does not match this submission.')
      setAccepted(result)
    } catch (cause) {
      if (cause instanceof ApiError && [403, 404].includes(cause.status)) setSubmission(null)
      setError(cause instanceof Error ? cause.message : 'Processing request unavailable.')
      // The Seller changed the mapping since this page loaded: show the current one.
      if (cause instanceof ApiError && cause.code === 'mapping_digest_mismatch')
        setRefresh((n) => n + 1)
    } finally {
      startingNow.current = false
      setStarting(false)
    }
  }

  if (submission && executionId) {
    return (
      <ExecutionStatus
        key={executionId}
        api={api}
        submission={submission}
        executionId={executionId}
        accepted={accepted}
        validationPath={validationPath}
      />
    )
  }

  return (
    <div className="stack import-detail">
      {error && <Notice error>{error}</Notice>}
      {!error && !submission && <Busy>Reading submission</Busy>}
      {submission ? (
        <>
          <SubmissionSummary submission={submission} />
          {canMap && (submission.mapping_state === 'NEEDS_MAPPING' || remapping) && (
            <ImportMapping
              api={api}
              submission={submission}
              onConfirmed={() => setRefresh((n) => n + 1)}
              onCancel={remapping ? () => setRemapping(false) : undefined}
            />
          )}
          {mapping && !remapping && <ConfirmedMappingCard mapping={mapping} />}
          <div className="wide-grid import-execution">
            <Card title="Processing request" icon={Workflow}>
              <div className="padded stack">
                <div className="phase-label">
                  <Clock3 size={18} />
                  <strong>
                    {submission.mapping_state === 'NEEDS_MAPPING'
                      ? 'Waiting for the column mapping'
                      : 'Ready for a Manager to start'}
                  </strong>
                </div>
                <p>
                  {submission.mapping_state === 'NEEDS_MAPPING'
                    ? canMap
                      ? 'Match the columns, preview the file and confirm the mapping. A Manager can then start processing.'
                      : 'The Seller must confirm how the columns of this file match DataXAi before processing can start.'
                    : canStart
                      ? submission.mapping_state === 'CONFIRMED'
                        ? 'Check the confirmed mapping. Starting processing approves it and stages the file through it.'
                        : 'Start processing to stage the sales file and interpret its values and dates.'
                      : 'A Manager can start processing this submission. Refresh to check its progress.'}
                </p>
                <div className="action-row">
                  {canMap && submission.mapping_state === 'CONFIRMED' && !remapping && (
                    <button className="btn secondary" onClick={() => setRemapping(true)}>
                      Change mapping
                    </button>
                  )}
                  {canStart && submission.mapping_state !== 'NEEDS_MAPPING' && (
                    <button className="btn primary" disabled={starting} onClick={start}>
                      <Play size={15} />
                      {starting ? 'Requesting processing…' : 'Start processing'}
                    </button>
                  )}
                  <button
                    className="btn secondary"
                    disabled={starting}
                    onClick={() => setRefresh((n) => n + 1)}
                  >
                    <RefreshCw size={15} />
                    Refresh submission
                  </button>
                </div>
                <details>
                  <summary>Technical details</summary>
                  <dl className="details">
                    <dt>Submission reference</dt>
                    <dd>{submission.id}</dd>
                    <dt>Import profile</dt>
                    <dd>{profileName(submission.profile)}</dd>
                    {submission.import_source && (
                      <>
                        <dt>Import source</dt>
                        <dd>
                          {submission.import_source.name} ·{' '}
                          {channelLabel(submission.import_source.sales_channel)}
                        </dd>
                      </>
                    )}
                  </dl>
                </details>
              </div>
            </Card>
            <Timeline submission={submission} />
          </div>
        </>
      ) : (
        error && (
          <div>
            <button className="btn secondary" onClick={() => setRefresh((n) => n + 1)}>
              <RefreshCw size={15} />
              Refresh submission
            </button>
          </div>
        )
      )}
    </div>
  )
}
