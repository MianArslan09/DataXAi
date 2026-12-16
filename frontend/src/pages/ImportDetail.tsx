import { useEffect, useRef, useState } from 'react'
import { Badge, Busy, Card, Notice, Table } from '../components/ui'
import { ApiError } from '../services/apiClient'
import {
  executionEvidence,
  stages,
  type ExecutionResponse,
  type ReceiptResponse,
  type SubmissionApi,
  type SubmissionResponse,
} from '../services/submissions'

function SealedReceipt({ receipt, filename }: { receipt: ReceiptResponse; filename: string }) {
  const counts = receipt.counts
  return (
    <Card title="Sealed import receipt">
      <div className="padded">
        <dl className="details">
          <dt>Receipt reference</dt>
          <dd>{receipt.receipt_digest}</dd>
          <dt>Sealed at (UTC)</dt>
          <dd>{receipt.sealed_at}</dd>
          <dt>Sales file</dt>
          <dd>{filename}</dd>
          <dt>Total source batches</dt>
          <dd>{counts.source_batches}</dd>
          <dt>Interpretation version</dt>
          <dd>{receipt.transformation_version}</dd>
        </dl>
      </div>
      <Table
        headers={['Receipt measure', 'Rows', 'Meaning']}
        rows={[
          [
            'Rows received',
            counts.source_rows,
            'Data rows read from the source, excluding headers.',
          ],
          ['Rows saved to staging', counts.staged_rows, 'Source rows retained in staging.'],
          [
            'Interpreted (SAFE)',
            counts.safe_rows,
            'Values converted and dates interpreted. Validation and warehouse loading are separate stages.',
          ],
          [
            'UNRESOLVED',
            counts.unresolved_rows,
            'Rows retained in staging with an unresolved conversion or date issue.',
          ],
        ]}
      />
    </Card>
  )
}

function ExecutionStatus({
  api,
  submission,
  executionId,
  accepted,
}: {
  api: SubmissionApi
  submission: SubmissionResponse
  executionId: string
  accepted: ExecutionResponse | null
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
    <>
      <Card title="Execution status">
        <div className="padded stack">
          {error && <Notice error>{error}</Notice>}
          {!error && !run && <Busy>Reading execution status</Busy>}
          {run && (
            <>
              <div className="action-row">
                <Badge>{stages[run.state]}</Badge>
                <span>{run.progress.phase}</span>
              </div>
              <dl className="details">
                <dt>Processing request</dt>
                <dd>{run.id}</dd>
                <dt>Requested by</dt>
                <dd>{run.requested_by.username}</dd>
                <dt>Rows saved to staging</dt>
                <dd>{run.progress.rows_staged}</dd>
                <dt>Staged batches</dt>
                <dd>{run.progress.batches_staged}</dd>
                <dt>Interpreted batches</dt>
                <dd>{run.progress.batches_interpreted}</dd>
              </dl>
              {(run.state === 'QUEUED' || run.state === 'RUNNING') && (
                <div>
                  <progress aria-label="Processing in progress" />{' '}
                  <span>Waiting for a sealed receipt.</span>
                </div>
              )}
              {run.stale && (
                <Notice>
                  Worker not responding. Last heartbeat (UTC): {run.heartbeat_at ?? 'Unavailable'}
                </Notice>
              )}
              {run.failure && (
                <Notice error>
                  {run.failure.message} ({run.failure.category} · {run.failure.code})
                </Notice>
              )}
              {run.progress.batches.length > 0 && (
                <details>
                  <summary>Batch evidence</summary>
                  <Table
                    headers={[
                      'Batch',
                      'Source or worksheet',
                      'Rows',
                      'Entered (UTC)',
                      'Completed (UTC)',
                    ]}
                    rows={run.progress.batches.map((b) => [
                      b.batch_number,
                      b.sheet ?? submission.original_filename,
                      b.rows,
                      b.staged_at,
                      b.interpreted && b.interpreted_at ? b.interpreted_at : 'Unavailable',
                    ])}
                  />
                </details>
              )}
              <details>
                <summary>ETL reference</summary>
                <p>ETL ingestion ID · {run.ingestion_id}</p>
              </details>
              {run.state === 'SUCCEEDED' &&
                run.receipt_available &&
                !receipt &&
                !receiptPending &&
                !error && <Busy>Reading sealed receipt</Busy>}
              {!run.receipt_available && <p>Receipt counts are unavailable until sealing.</p>}
            </>
          )}
          {receiptPending && <Notice>{receiptPending}</Notice>}
          {(error || receiptPending || run?.state === 'FAILED' || run?.state === 'INTERRUPTED') && (
            <button className="btn secondary" onClick={() => setRefresh((n) => n + 1)}>
              Reload status
            </button>
          )}
        </div>
      </Card>
      {receipt && <SealedReceipt receipt={receipt} filename={submission.original_filename} />}
    </>
  )
}

export function ImportDetail({
  api,
  submissionId,
  canStart,
}: {
  api: SubmissionApi
  submissionId: string
  canStart: boolean
}) {
  const [submission, setSubmission] = useState<SubmissionResponse | null>(null)
  const [accepted, setAccepted] = useState<ExecutionResponse | null>(null)
  const [error, setError] = useState('')
  const [starting, setStarting] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const startingNow = useRef(false)

  useEffect(() => {
    let active = true
    setSubmission(null)
    setAccepted(null)
    setError('')
    async function read() {
      try {
        const current = await api.getSubmission(submissionId)
        if (current.id !== submissionId) throw new Error('The submission reference does not match.')
        if (active) setSubmission(current)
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
    startingNow.current = true
    setStarting(true)
    setError('')
    try {
      const result = await api.startExecution(submission.id)
      if (result.submission_id !== submission.id)
        throw new Error('The processing request does not match this submission.')
      setAccepted(result)
    } catch (cause) {
      if (cause instanceof ApiError && [403, 404].includes(cause.status)) setSubmission(null)
      setError(cause instanceof Error ? cause.message : 'Processing request unavailable.')
    } finally {
      startingNow.current = false
      setStarting(false)
    }
  }

  return (
    <div className="stack import-detail">
      <Card title="Submission details">
        <div className="padded stack">
          {error && <Notice error>{error}</Notice>}
          {!error && !submission && <Busy>Reading submission</Busy>}
          {submission && (
            <>
              <h3>{submission.original_filename}</h3>
              <dl className="details">
                <dt>Submission reference</dt>
                <dd>{submission.id}</dd>
                <dt>Source type</dt>
                <dd>{submission.source_kind}</dd>
                <dt>Profile</dt>
                <dd>{submission.profile}</dd>
                <dt>Submitted by</dt>
                <dd>{submission.submitted_by.username}</dd>
                <dt>Registered (UTC)</dt>
                <dd>{submission.created_at}</dd>
              </dl>
              {!executionId && <p>Registered. Awaiting a processing request from a Manager.</p>}
            </>
          )}
          {!executionId && (submission || error) && (
            <div className="action-row">
              {canStart && submission && (
                <button className="btn primary" disabled={starting} onClick={start}>
                  {starting ? 'Requesting processing…' : 'Start processing'}
                </button>
              )}
              <button
                className="btn secondary"
                disabled={starting}
                onClick={() => setRefresh((n) => n + 1)}
              >
                Refresh submission
              </button>
            </div>
          )}
        </div>
      </Card>
      {submission && executionId && (
        <ExecutionStatus
          key={executionId}
          api={api}
          submission={submission}
          executionId={executionId}
          accepted={accepted}
        />
      )}
    </div>
  )
}
