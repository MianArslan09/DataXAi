import type { BackendRole } from '../auth/roleAdapter'
import type { BatchEvent, Stage } from './contracts'
import type { DjangoAuth } from './apiClient'

export type ExecutionState = 'QUEUED' | 'RUNNING' | 'SUCCEEDED' | 'FAILED' | 'INTERRUPTED'
export type ProcessingState = 'NOT_REQUESTED' | ExecutionState
type SourceKind = 'CSV' | 'EXCEL'
type UserRef = { id: number; username: string; role: BackendRole }

export const importProfile = 'pk-presentation' as const

export interface SubmissionResponse {
  id: string
  original_filename: string
  source_reference: string
  source_kind: SourceKind
  profile: typeof importProfile
  size_bytes: number
  content_sha256: string
  submitted_by: UserRef
  created_at: string
  processing_state: ProcessingState
  execution: {
    id: string
    state: ExecutionState
    requested_at: string
    receipt_available: boolean
  } | null
}

export interface SubmissionPage {
  count: number
  next: string | null
  previous: string | null
  results: SubmissionResponse[]
}

export interface BatchProgress {
  batch_number: number
  source_name: string
  sheet: string | null
  rows: number
  staged_at: string
  interpreted: boolean
  interpreted_at: string | null
}

export interface ExecutionResponse {
  id: string
  submission_id: string
  ingestion_id: string
  state: ExecutionState
  stale: boolean
  transformation_version: string
  profile: string
  batch_size: number
  requested_by: UserRef
  requested_at: string
  started_at: string | null
  heartbeat_at: string | null
  finished_at: string | null
  attempt_count: number
  progress: {
    phase: 'WAITING' | 'BINDING' | 'PROCESSING' | 'SEALED' | 'STOPPED'
    batches_staged: number
    rows_staged: number
    batches_interpreted: number
    total_batches: number | null
    total_rows: number | null
    batches: BatchProgress[]
  }
  failure: {
    code: string
    category: 'CONTENT' | 'CONFIGURATION' | 'INTEGRITY' | 'TRANSIENT' | 'INTERNAL'
    message: string
    retryable: boolean
  } | null
  receipt_available: boolean
}

export interface ReceiptResponse {
  execution_id: string
  submission_id: string
  ingestion_id: string
  source_kind: SourceKind
  source_reference: string
  snapshot_sha256: string
  snapshot_size_bytes: number
  transformation_version: string
  profile: string
  batch_size: number
  counts: {
    source_rows: number
    staged_rows: number
    source_batches: number
    staged_batches: number
    successful_batches: number
    safe_rows: number
    unresolved_rows: number
  }
  sealed_at: string
  receipt_digest: string
  manifest_digest: string
}

export const stages: Record<ProcessingState, Stage> = {
  NOT_REQUESTED: 'Not Requested',
  QUEUED: 'Queued',
  RUNNING: 'Running',
  SUCCEEDED: 'Succeeded',
  FAILED: 'Failed',
  INTERRUPTED: 'Interrupted',
}

export function batchEvents(batches: BatchProgress[]): BatchEvent[] {
  const events: BatchEvent[] = []
  for (const batch of batches) {
    const details = { batch: batch.batch_number, sheet: batch.sheet, rows: batch.rows }
    events.push({ ...details, state: 'Entered', at: batch.staged_at })
    if (batch.interpreted && batch.interpreted_at) {
      events.push({ ...details, state: 'Completed', at: batch.interpreted_at })
    }
  }
  return events
}

export function executionEvidence(run: ExecutionResponse, receipt?: ReceiptResponse) {
  if (
    receipt &&
    (run.state !== 'SUCCEEDED' ||
      !run.receipt_available ||
      !receipt.sealed_at ||
      !receipt.receipt_digest ||
      receipt.execution_id !== run.id ||
      receipt.submission_id !== run.submission_id ||
      receipt.ingestion_id !== run.ingestion_id)
  ) {
    throw new Error('The receipt does not match this completed execution.')
  }
  return {
    executionId: run.id,
    submissionId: run.submission_id,
    ingestionId: run.ingestion_id,
    stage: stages[run.state],
    rowsStaged: run.progress.rows_staged,
    batchesInterpreted: run.progress.batches_interpreted,
    batchEvents: batchEvents(run.progress.batches),
    receiptId: receipt?.receipt_digest ?? null,
    counts: receipt?.counts ?? null,
  }
}

export function resourceId(id: string) {
  if (!/^[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}$/i.test(id)) {
    throw new Error('Invalid submission or execution reference.')
  }
  return id
}

export class SubmissionApi {
  private readonly auth: DjangoAuth

  constructor(auth: DjangoAuth) {
    this.auth = auth
  }

  // The caller retains the key across network retries of the same upload action.
  upload(file: File, requestId: string) {
    const body = new FormData()
    body.append('file', file)
    body.append('profile', importProfile)
    return this.auth.authorized<SubmissionResponse>('/api/submissions/', {
      method: 'POST',
      headers: { 'Idempotency-Key': requestId },
      body,
    })
  }

  listSubmissions(page = 1, state?: ProcessingState, pageSize = 25) {
    const params = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
    if (state) params.set('processing_state', state)
    return this.auth.authorized<SubmissionPage>('/api/submissions/?' + params)
  }

  getSubmission(id: string) {
    return this.auth.authorized<SubmissionResponse>('/api/submissions/' + resourceId(id) + '/')
  }

  startExecution(submissionId: string) {
    return this.auth.authorized<ExecutionResponse>(
      '/api/submissions/' + resourceId(submissionId) + '/execution/',
      { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' },
    )
  }

  getExecution(id: string) {
    return this.auth.authorized<ExecutionResponse>('/api/executions/' + resourceId(id) + '/')
  }

  getReceipt(id: string) {
    return this.auth.authorized<ReceiptResponse>('/api/executions/' + resourceId(id) + '/receipt/')
  }
}
