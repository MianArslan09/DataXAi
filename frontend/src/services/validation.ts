import type { DjangoAuth } from './apiClient'
import { resourceId } from './submissions'

export type ValidationState = 'NOT_REQUESTED' | 'QUEUED' | 'RUNNING' | 'SUCCEEDED' | 'FAILED'
type SourceKind = 'CSV' | 'EXCEL'

export const fieldChecks = [
  'VALUE_UNREADABLE',
  'DATE_UNRESOLVED',
  'INVOICE_NUMBER_REQUIRED',
  'REQUIRED_VALUE_MISSING',
  'UNIT_PRICE_NEGATIVE',
  'SIGN_CONFLICT_UNEXPLAINED',
] as const
export type FieldCheck = (typeof fieldChecks)[number]

export interface CheckCounts {
  passed: number
  flagged: number
  not_assessed: number
  assessed: number
  pass_rate: number | null
  findings: number
  fields: Record<string, number>
}

export interface DatasetCheck {
  check_code: 'DS01' | 'DS02' | 'DS03'
  subject: '' | FieldCheck
  status: 'PASSED' | 'WARNING' | 'FAILED' | 'NOT_ASSESSED'
  measured_value: number | null
  threshold: number
}

export interface UseCounts {
  passes: number
  held: number
  excluded: number
}

interface StagedPosition {
  batch: number
  position: number
}

export interface RepeatSample {
  candidate: StagedPosition
  first: StagedPosition
  unconfirmed_fields: unknown[]
}

export interface ValidationReport {
  run_id: string
  summary_digest: string
  rules_version: string
  thresholds_version: string
  source_profile: string
  summary: {
    rows: number
    affected_rows: number
    held_rows: number
    checks: Record<FieldCheck, CheckCounts>
    uses: Record<'publication' | 'product_demand' | 'customer_value', UseCounts>
    duplicates: {
      passed: number
      candidates: number
      confirmed: number
      not_confirmed: number
    }
    dataset_checks: DatasetCheck[]
  }
  duplicate_samples: Record<'CONFIRMED' | 'NOT_CONFIRMED', RepeatSample[]>
}

export interface ValidationResponse {
  submission_id: string
  original_filename: string
  source_kind: SourceKind
  submitted_by: string
  receipt_available: boolean
  state: ValidationState
  stale: boolean
  requested_by: string | null
  requested_at: string | null
  started_at: string | null
  finished_at: string | null
  failure: { code: string; message: string } | null
  report: ValidationReport | null
}

export interface ValidationListItem {
  submission_id: string
  original_filename: string
  source_kind: SourceKind
  submitted_by: string
  rows: number
  sealed_at: string
  state: ValidationState
  finished_at: string | null
}

export interface Finding {
  id: number
  batch_number: number
  position: number
  check: FieldCheck
  field: string
  reason: string | null
  value: string | null
  value_hidden: boolean
}

export interface Page<T> {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}

export class ValidationApi {
  private readonly auth: DjangoAuth

  constructor(auth: DjangoAuth) {
    this.auth = auth
  }

  private path(submissionId: string) {
    return '/api/submissions/' + resourceId(submissionId) + '/validation/'
  }

  list(page = 1) {
    return this.auth.authorized<Page<ValidationListItem>>('/api/validations/?page=' + page)
  }

  get(submissionId: string) {
    return this.auth.authorized<ValidationResponse>(this.path(submissionId))
  }

  start(submissionId: string) {
    return this.auth.authorized<ValidationResponse>(this.path(submissionId), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: '{}',
    })
  }

  findings(submissionId: string, page = 1, check?: FieldCheck) {
    const params = new URLSearchParams({ page: String(page) })
    if (check) params.set('check', check)
    return this.auth.authorized<Page<Finding>>(this.path(submissionId) + 'findings/?' + params)
  }
}
