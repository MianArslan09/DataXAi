import { expect, test, type Page } from '@playwright/test'
import type { BackendRole } from '../src/auth/roleAdapter'
import type {
  ExecutionResponse,
  ReceiptResponse,
  SubmissionResponse,
} from '../src/services/submissions'
import { apiURL } from './helpers'

// These are contract examples served by Playwright, never live import evidence.
test.beforeEach(async ({ page }) => {
  // Individual cases intercept their endpoints. Unexpected requests cannot reach a real import.
  await page.route('**/api/**', (route) => route.abort())
})

const submissionId = 'eeaa45bf-a3c0-41e3-8f41-2196d35836c3'
const executionId = '76bc4eb0-f3b3-4816-9e80-07ce1ddf22ca'
const ingestionId = '27c8fcb9-dd3e-4b83-8dce-0dd791eb4592'
const created = '2026-12-11T04:00:00.000Z'
const staged = '2026-12-11T04:01:27.000Z'
const sealed = '2026-12-11T04:01:30.000Z'
const seller = { id: 12, username: 'fixture_seller', role: 'business_analyst' } as const
const manager = { id: 13, username: 'fixture_manager', role: 'data_engineer' } as const
const submission: SubmissionResponse = {
  id: submissionId,
  source_reference: 'preview.csv',
  original_filename: 'preview (December).csv',
  source_kind: 'CSV',
  profile: 'pk-presentation',
  size_bytes: 38,
  content_sha256: '3'.repeat(64),
  submitted_by: seller,
  created_at: created,
  processing_state: 'NOT_REQUESTED',
  execution: null,
}
const running: ExecutionResponse = {
  id: executionId,
  submission_id: submissionId,
  ingestion_id: ingestionId,
  state: 'RUNNING',
  stale: false,
  profile: 'pk-presentation',
  transformation_version: 'interpretation-v2',
  batch_size: 50000,
  requested_by: manager,
  requested_at: created,
  started_at: created,
  heartbeat_at: staged,
  finished_at: null,
  attempt_count: 1,
  failure: null,
  receipt_available: false,
  progress: {
    phase: 'PROCESSING',
    rows_staged: 8,
    batches_staged: 1,
    batches_interpreted: 0,
    total_rows: null,
    total_batches: null,
    batches: [
      {
        batch_number: 0,
        source_name: 'csv:preview.csv',
        sheet: null,
        rows: 8,
        staged_at: staged,
        interpreted: false,
        interpreted_at: null,
      },
    ],
  },
}
const queued: ExecutionResponse = {
  ...running,
  state: 'QUEUED',
  started_at: null,
  heartbeat_at: null,
  attempt_count: 0,
  progress: {
    phase: 'WAITING',
    rows_staged: 0,
    batches_staged: 0,
    batches_interpreted: 0,
    total_rows: null,
    total_batches: null,
    batches: [],
  },
}
const completed: ExecutionResponse = {
  ...running,
  state: 'SUCCEEDED',
  finished_at: sealed,
  receipt_available: true,
  progress: {
    ...running.progress,
    phase: 'SEALED',
    batches_interpreted: 1,
    total_rows: 8,
    total_batches: 1,
    batches: [{ ...running.progress.batches[0], interpreted: true, interpreted_at: sealed }],
  },
}
const receipt: ReceiptResponse = {
  execution_id: executionId,
  submission_id: submissionId,
  ingestion_id: ingestionId,
  source_kind: 'CSV',
  source_reference: 'preview.csv',
  profile: 'pk-presentation',
  snapshot_sha256: submission.content_sha256,
  snapshot_size_bytes: submission.size_bytes,
  transformation_version: 'interpretation-v2',
  batch_size: 50000,
  counts: {
    source_rows: 8,
    staged_rows: 8,
    safe_rows: 6,
    unresolved_rows: 2,
    source_batches: 1,
    staged_batches: 1,
    successful_batches: 1,
  },
  sealed_at: sealed,
  receipt_digest: 'a'.repeat(64),
  manifest_digest: 'b'.repeat(64),
}
const detailURL = '**/api/submissions/' + submissionId + '/'
const executionURL = '**/api/executions/' + executionId + '/'

async function mockIdentity(page: Page, role: BackendRole) {
  const payload = Buffer.from(
    JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 300 }),
  ).toString('base64url')
  await page.route('**/api/auth/token/', (route) =>
    route.fulfill({ json: { access: 'fixture.' + payload + '.stub', refresh: 'fixture' } }),
  )
  const user =
    role === 'business_analyst'
      ? seller
      : role === 'data_engineer'
        ? manager
        : { id: 14, username: 'fixture_admin', role: 'admin' }
  await page.route('**/api/auth/me/', (route) =>
    route.fulfill({
      json: {
        ...user,
        full_name: 'Fixture Account',
        email: '',
        is_active: true,
        date_joined: created,
        business: { id: 'fixture-store', name: 'Fixture Store' },
      },
    }),
  )
}

async function signIn(page: Page) {
  await page.getByLabel('Username', { exact: true }).fill('fixture')
  await page.getByLabel('Password', { exact: true }).fill('fixture')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  const context =
    process.env.LIVE_DJANGO === '1' ? /Sales imports · Fixture Store/ : /API contract preview/
  await expect(page.getByText(context)).toBeVisible()
}

test('upload retries the uncertain action with its key; a new upload gets a fresh key', async ({
  page,
}) => {
  await mockIdentity(page, 'business_analyst')
  const attempts: { key: string; body: string }[] = []
  await page.route('**/api/submissions/', async (route) => {
    attempts.push({
      key: route.request().headers()['idempotency-key'],
      body: route.request().postDataBuffer()!.toString(),
    })
    if (attempts.length === 1) return route.abort('connectionreset')
    const nextId = attempts.length === 2 ? submissionId : 'dd349980-44df-4835-9c5c-697e866872bf'
    return route.fulfill({
      status: attempts.length === 2 ? 200 : 201,
      json: { ...submission, id: nextId },
    })
  })
  await page.goto(apiURL + '#/seller/submit')
  await signIn(page)
  const file = {
    name: submission.original_filename,
    mimeType: 'text/csv',
    buffer: Buffer.from('fixture data'),
  }
  await page.getByLabel('Sales file').setInputFiles(file)
  await page.getByRole('button', { name: 'Upload file' }).click()
  await expect(page.getByRole('alert')).toContainText('connection')
  await page.getByRole('button', { name: 'Retry upload' }).click()
  await expect(page.getByRole('link', { name: 'Open submission status' })).toHaveAttribute(
    'href',
    '#/seller/status?id=' + submissionId,
  )
  await page.getByLabel('Sales file').setInputFiles(file)
  await page.getByRole('button', { name: 'Upload file' }).click()
  await expect(page.getByRole('link', { name: 'Open submission status' })).toHaveAttribute(
    'href',
    /dd349980/,
  )
  expect(attempts).toHaveLength(3)
  for (const attempt of attempts) {
    expect(attempt.key).toMatch(
      /^[a-f\d]{8}-(?:[a-f\d]{4}-)4[a-f\d]{3}-[89ab][a-f\d]{3}-[a-f\d]{12}$/i,
    )
    expect(attempt.body).toContain('name="profile"\r\n\r\npk-presentation')
    expect(attempt.body).toContain('fixture data')
  }
  expect(attempts[1].key).toBe(attempts[0].key)
  expect(attempts[2].key).not.toBe(attempts[0].key)
})

test('manager starts an import, polls status, then reopens the sealed counts after refresh', async ({
  page,
}) => {
  await mockIdentity(page, 'data_engineer')
  let started = false
  let starts = 0
  let receipts = 0
  let finish = false
  await page.route('**/api/submissions/?**', (r) =>
    r.fulfill({
      json: {
        count: 1,
        previous: null,
        next: null,
        results: [submission],
      },
    }),
  )
  await page.route(detailURL, (r) =>
    r.fulfill({
      json: started
        ? {
            ...submission,
            processing_state: 'SUCCEEDED',
            execution: {
              id: executionId,
              state: 'SUCCEEDED',
              requested_at: created,
              receipt_available: true,
            },
          }
        : submission,
    }),
  )
  await page.route(detailURL + 'execution/', (r) => {
    starts++
    started = true
    return r.fulfill({ status: 202, json: queued })
  })
  await page.route(executionURL, (r) => r.fulfill({ json: finish ? completed : running }))
  await page.route(executionURL + 'receipt/', (r) => {
    receipts++
    return r.fulfill({ json: receipt })
  })
  await page.goto(apiURL + '#/manager/submissions')
  await signIn(page)
  await page.getByRole('link', { name: submission.original_filename }).click()
  await page.getByRole('button', { name: 'Start processing' }).click()
  await expect(page.getByText('Queued', { exact: true })).toBeVisible()
  await expect(page.getByText('Running', { exact: true })).toBeVisible()
  await expect(page.getByRole('progressbar')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Sealed import receipt' })).toHaveCount(0)
  expect(receipts).toBe(0)
  finish = true
  const safeRow = page.getByRole('row', { name: /Interpreted \(SAFE\)/ })
  await expect(safeRow.getByRole('cell', { name: '6', exact: true })).toBeVisible()
  expect(receipts).toBe(1)
  await page.reload()
  await signIn(page)
  await expect(safeRow.getByRole('cell', { name: '6', exact: true })).toBeVisible()
  const sealedReceipt = page
    .getByRole('heading', { name: 'Sealed import receipt' })
    .locator('..')
    .locator('..')
  await expect(sealedReceipt.getByText(submission.original_filename, { exact: true })).toBeVisible()
  await expect(sealedReceipt.getByText(submission.source_reference, { exact: true })).toHaveCount(0)
  await expect(sealedReceipt.getByText(receipt.receipt_digest)).toBeVisible()
  await expect(
    page.getByRole('row', { name: /UNRESOLVED/ }).getByRole('cell', { name: '2', exact: true }),
  ).toBeVisible()
  expect(starts).toBe(1)
  expect(receipts).toBe(2)
})

test('a concurrent start returning 200 follows the existing execution and reports its failure', async ({
  page,
}) => {
  await mockIdentity(page, 'data_engineer')
  await page.route(detailURL, (route) => route.fulfill({ json: submission }))
  await page.route(detailURL + 'execution/', (route) =>
    route.fulfill({
      status: 200,
      json: { ...running, stale: true },
    }),
  )
  const message = 'The file is missing required columns.'
  const failed: ExecutionResponse = {
    ...running,
    state: 'FAILED',
    finished_at: sealed,
    progress: { ...running.progress, phase: 'STOPPED' },
    failure: { code: 'missing_columns', category: 'CONTENT', retryable: false, message },
  }
  await page.route(executionURL, (route) => route.fulfill({ json: failed }))
  await page.goto(apiURL + '#/manager/batch?id=' + submissionId)
  await signIn(page)
  await page.getByRole('button', { name: 'Start processing' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Worker not responding' })).toBeVisible()
  await expect(page.getByRole('alert')).toContainText(message)
  await expect(page.getByText('Failed', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Start processing' })).toHaveCount(0)
  await expect(page.getByRole('heading', { name: 'Sealed import receipt' })).toHaveCount(0)
})

test('a pending receipt exposes no counts and a foreign submission exposes no prior detail', async ({
  page,
}) => {
  await mockIdentity(page, 'business_analyst')
  await page.route(detailURL, (route) =>
    route.fulfill({
      json: {
        ...submission,
        processing_state: 'SUCCEEDED',
        execution: {
          id: executionId,
          state: 'SUCCEEDED',
          requested_at: created,
          receipt_available: true,
        },
      },
    }),
  )
  await page.route(executionURL, (route) => route.fulfill({ json: completed }))
  await page.route(executionURL + 'receipt/', (route) =>
    route.fulfill({
      status: 409,
      json: { error: { code: 'receipt_not_ready', message: 'Receipt is not ready.' } },
    }),
  )
  const foreign = '83f44129-1c3a-458b-a951-ed528b51b967'
  await page.route('**/api/submissions/' + foreign + '/', (route) =>
    route.fulfill({
      status: 404,
      json: { error: { code: 'not_found', message: 'Submission not found.' } },
    }),
  )
  await page.goto(apiURL + '#/seller/status?id=' + submissionId)
  await signIn(page)
  await expect(page.getByRole('status').filter({ hasText: 'Receipt is not ready.' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Sealed import receipt' })).toHaveCount(0)
  await expect(page.getByRole('row', { name: /Interpreted \(SAFE\)/ })).toHaveCount(0)
  await page.goto(apiURL + '#/seller/status?id=' + foreign)
  await expect(page.getByRole('alert')).toHaveText('Submission not found.')
  await expect(page.getByText(submission.original_filename, { exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Start processing' })).toHaveCount(0)
})

test('permission_denied shows the supplied role message; Admin can only inspect imports', async ({
  page,
}) => {
  const message = 'Only the Manager may start processing.'
  await mockIdentity(page, 'data_engineer')
  await page.route(detailURL, (r) => r.fulfill({ json: submission }))
  await page.route(detailURL + 'execution/', (r) =>
    r.fulfill({
      status: 403,
      json: { error: { code: 'permission_denied', message } },
    }),
  )
  await page.goto(apiURL + '#/manager/batch?id=' + submissionId)
  await signIn(page)
  await page.getByRole('button', { name: 'Start processing' }).click()
  await expect(page.getByRole('alert')).toHaveText(message)
  await page.getByRole('button', { name: 'Sign out' }).click()
  await mockIdentity(page, 'admin')
  await page.goto(apiURL + '#/admin/submissions?id=' + submissionId)
  await signIn(page)
  await expect(page.getByText(submission.original_filename)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Start processing' })).toHaveCount(0)
  await expect(page.locator('input[type=file]')).toHaveCount(0)
})
