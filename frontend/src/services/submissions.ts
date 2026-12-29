import type { BackendRole } from '../auth/roleAdapter'
import type { BatchEvent, Stage } from './contracts'
import type { DjangoAuth } from './apiClient'

export type ExecutionState = 'QUEUED' | 'RUNNING' | 'SUCCEEDED' | 'FAILED' | 'INTERRUPTED'
export type ProcessingState = 'NOT_REQUESTED' | ExecutionState
export type SourceKind = 'CSV' | 'EXCEL'
type UserRef = { id: number; username: string; role: BackendRole }

export const importProfile = 'pk-presentation' as const

export interface SubmissionResponse {
  id: string
  original_filename: string
  source_reference: string
  source_kind: SourceKind
  profile: string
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
  import_source: ImportSourceRef | null
  mapping_state: MappingState
  mapping: MappingSummary | null
  selected_sheets: string[] | null
}

// Where a shop layout's sales were made, declared by the Seller when adding it.
export type SalesChannel = 'POS' | 'WHATSAPP' | 'INSTAGRAM' | 'OTHER'
export const salesChannels: { value: SalesChannel; label: string }[] = [
  { value: 'POS', label: 'Shop counter (POS)' },
  { value: 'WHATSAPP', label: 'WhatsApp' },
  { value: 'INSTAGRAM', label: 'Instagram' },
  { value: 'OTHER', label: 'Another channel' },
]
// Null for a layout saved before the channel was recorded.
export const channelLabel = (value: SalesChannel | null) =>
  salesChannels.find((channel) => channel.value === value)?.label ?? 'Not stated'
export interface ImportSourceRef {
  id: string
  name: string
  sales_channel: SalesChannel | null
}

// S1.2 additions (docs/backend-api-integration.md, Import mapping endpoints).
export type MappingState = 'NOT_NEEDED' | 'NEEDS_MAPPING' | 'CONFIRMED'
export interface MappingSummary {
  id: string
  version: number
  digest: string
  confirmed_at: string
}

export interface ImportSource extends ImportSourceRef {
  source_kind: SourceKind
  profile: string
  created_by: UserRef
  created_at: string
  latest_version: (MappingSummary & { column_count: number }) | null
}

export interface ImportSourcePage {
  count: number
  next: string | null
  previous: string | null
  results: ImportSource[]
}

export type JobState = 'QUEUED' | 'RUNNING' | 'SUCCEEDED' | 'FAILED'
export interface JobFailure {
  code: string
  category: string
  retryable: boolean
  message: string
}

export interface InspectedSheet {
  name: string | null
  columns: (string | null)[] | null
  column_count: number
  usable: boolean
  suggestions: Partial<Record<StandardField, number>>
  matches_latest_version: boolean
  matching_sources: { id: string; name: string }[]
}

export interface InspectionJob {
  id: string
  kind: 'INSPECTION'
  state: JobState
  requested_at: string
  started_at: string | null
  finished_at: string | null
  failure: JobFailure | null
  result: { sheets: InspectedSheet[]; latest_version: ImportSource['latest_version'] } | null
}

export type RowStatus = 'SAFE' | 'UNRESOLVED'
export interface PreviewRow {
  position: number
  status: RowStatus
  values: Partial<Record<StandardField, string | null>>
  // null for an UNRESOLVED row: nothing of it was interpreted.
  interpreted: {
    order_datetime: string | null
    quantity: string | null
    unit_price: string | null
  } | null
  issues: { field: string; code: string }[]
}

export interface MappingContent {
  contract: string
  header: string[]
  fields: Partial<Record<StandardField, string>>
  not_supplied: StandardField[]
  product_code_from_name: boolean
}

export interface PreviewJob {
  id: string
  kind: 'PREVIEW'
  state: JobState
  requested_at: string
  started_at: string | null
  finished_at: string | null
  failure: JobFailure | null
  mapping_digest: string
  mapping: MappingContent
  sheet_names: string[] | null
  result: {
    rows: PreviewRow[]
    row_count: number
    safe_rows: number
    unresolved_rows: number
    interpretation_failed: boolean
    customer_id_phone_like: boolean
    order_id_prefix_c_rows: number
    rows_removed: boolean
  } | null
}

export interface DraftMapping {
  columns: { column: string; field: StandardField }[]
  not_supplied: StandardField[]
  product_code_from_name: boolean
  sheet_names?: string[] | null
}

export type ReturnConvention =
  'NEGATIVE_QUANTITY' | 'INVOICE_PREFIX_C' | 'STATUS_COLUMN' | 'NO_RETURNS'

export interface Confirmation {
  preview_id: string
  mapping_digest: string
  heading_row: number
  unit_price_is_selling_price: boolean
  return_convention: ReturnConvention
  currency: string
  timezone: string
  date_order: string
}

export interface ConfirmedMapping extends Omit<MappingContent, 'contract'> {
  id: string
  source: ImportSourceRef
  version: number
  digest: string
  heading_row: number
  unit_price_is_selling_price: boolean
  return_convention: ReturnConvention
  currency: string
  timezone: string
  date_order: string
  preview_id: string
  confirmed_by: UserRef
  confirmed_at: string
  selected_sheets?: string[] | null
}

// The DataXAi Standard Sales Format fields (etl/column_mapping.py), in their order.
export type StandardField =
  | 'order_id'
  | 'order_datetime'
  | 'product_code'
  | 'product_name'
  | 'quantity'
  | 'unit_price'
  | 'customer_id'
  | 'unit'
  | 'order_status'
  | 'discount'
  | 'city'
  | 'payment_method'
export type FieldNeed = 'required' | 'code_or_name' | 'declared' | 'optional'
export const standardFields: { name: StandardField; label: string; need: FieldNeed }[] = [
  { name: 'order_id', label: 'Order number', need: 'required' },
  { name: 'order_datetime', label: 'Order date and time', need: 'required' },
  { name: 'product_code', label: 'Product code', need: 'code_or_name' },
  { name: 'product_name', label: 'Product name', need: 'code_or_name' },
  { name: 'quantity', label: 'Quantity', need: 'required' },
  { name: 'unit_price', label: 'Unit price', need: 'required' },
  { name: 'customer_id', label: 'Customer ID', need: 'declared' },
  { name: 'unit', label: 'Unit', need: 'optional' },
  { name: 'order_status', label: 'Order status', need: 'optional' },
  { name: 'discount', label: 'Discount', need: 'optional' },
  { name: 'city', label: 'City', need: 'optional' },
  { name: 'payment_method', label: 'Payment method', need: 'optional' },
]
export const fieldLabel = (name: string) =>
  standardFields.find((field) => field.name === name)?.label ?? name
export const returnConventions: { value: ReturnConvention; label: string }[] = [
  { value: 'NEGATIVE_QUANTITY', label: 'A return is a line with a negative quantity' },
  { value: 'INVOICE_PREFIX_C', label: "A return's order number starts with C" },
  { value: 'STATUS_COLUMN', label: 'The order status column marks returns' },
  { value: 'NO_RETURNS', label: 'The file has no returns' },
]

// The status words validation reads as a return (rules-v1.2, list return-status-v1).
export const returnStatusWords = [
  'Returned',
  'Return',
  'Refunded',
  'Refund',
  'Cancelled',
  'Canceled',
]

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

function json(body: unknown): RequestInit {
  return {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }
}

export class SubmissionApi {
  private readonly auth: DjangoAuth

  constructor(auth: DjangoAuth) {
    this.auth = auth
  }

  // The caller retains the key across network retries of the same upload action.
  upload(file: File, requestId: string, importSourceId?: string) {
    const body = new FormData()
    body.append('file', file)
    // A mapped upload takes its profile from the import source.
    if (importSourceId) body.append('import_source', resourceId(importSourceId))
    else body.append('profile', importProfile)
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

  // A submission with an import source must name the digest of its confirmed mapping.
  startExecution(submissionId: string, mappingDigest?: string) {
    return this.auth.authorized<ExecutionResponse>(
      '/api/submissions/' + resourceId(submissionId) + '/execution/',
      json(mappingDigest ? { mapping_digest: mappingDigest } : {}),
    )
  }

  listImportSources(page = 1, pageSize = 100) {
    const params = new URLSearchParams({ page: String(page), page_size: String(pageSize) })
    return this.auth.authorized<ImportSourcePage>('/api/import-sources/?' + params)
  }

  createImportSource(name: string, sourceKind: SourceKind, salesChannel: SalesChannel) {
    return this.auth.authorized<ImportSource>(
      '/api/import-sources/',
      json({ name, source_kind: sourceKind, sales_channel: salesChannel }),
    )
  }

  getInspection(submissionId: string) {
    return this.auth.authorized<InspectionJob>(
      '/api/submissions/' + resourceId(submissionId) + '/inspection/',
    )
  }

  requestPreview(submissionId: string, draft: DraftMapping) {
    return this.auth.authorized<PreviewJob>(
      '/api/submissions/' + resourceId(submissionId) + '/preview/',
      json(draft),
    )
  }

  getPreview(submissionId: string) {
    return this.auth.authorized<PreviewJob>(
      '/api/submissions/' + resourceId(submissionId) + '/preview/',
    )
  }

  confirmMapping(submissionId: string, confirmation: Confirmation) {
    return this.auth.authorized<ConfirmedMapping>(
      '/api/submissions/' + resourceId(submissionId) + '/mapping/',
      json(confirmation),
    )
  }

  getMapping(submissionId: string) {
    return this.auth.authorized<ConfirmedMapping>(
      '/api/submissions/' + resourceId(submissionId) + '/mapping/',
    )
  }

  getExecution(id: string) {
    return this.auth.authorized<ExecutionResponse>('/api/executions/' + resourceId(id) + '/')
  }

  getReceipt(id: string) {
    return this.auth.authorized<ReceiptResponse>('/api/executions/' + resourceId(id) + '/receipt/')
  }
}
