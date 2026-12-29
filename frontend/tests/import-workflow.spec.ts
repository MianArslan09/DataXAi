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
  import_source: null,
  mapping_state: 'NOT_NEEDED',
  mapping: null,
  selected_sheets: null,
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
  await page.getByLabel('File layout').selectOption('TEMPLATE')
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
  await expect(page.getByText('Receipt sealed', { exact: true })).toBeInViewport({ ratio: 1 })
  await page.reload()
  await signIn(page)
  await expect(safeRow.getByRole('cell', { name: '6', exact: true })).toBeVisible()
  const sealedReceipt = page
    .getByRole('heading', { name: 'Sealed import receipt' })
    .locator('..')
    .locator('..')
  await expect(sealedReceipt.getByText(submission.original_filename, { exact: true })).toBeVisible()
  await expect(sealedReceipt.getByText(submission.source_reference, { exact: true })).toHaveCount(0)
  await expect(sealedReceipt.getByText('aaaaaaaa…aaaa')).toBeVisible()
  await page.getByText('Technical details', { exact: true }).click()
  await expect(page.getByText(receipt.receipt_digest, { exact: true })).toBeVisible()
  await expect(page.getByText(submissionId, { exact: true })).toBeVisible()
  await expect(page.getByText(executionId, { exact: true })).toBeVisible()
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

const finishedSubmission: SubmissionResponse = {
  ...submission,
  processing_state: 'SUCCEEDED',
  execution: {
    id: executionId,
    state: 'SUCCEEDED',
    requested_at: created,
    receipt_available: true,
  },
}

async function noOverflow(page: Page) {
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
    .toBe(true)
}

test('Seller dashboard uses whole-register counts, real receipt fields and keyboard-accessible links', async ({
  page,
}) => {
  await mockIdentity(page, 'business_analyst')
  await page.route('**/api/submissions/?**', (route) => {
    const params = new URL(route.request().url()).searchParams
    const state = params.get('processing_state')
    const results = state === null || state === 'SUCCEEDED' ? [finishedSubmission] : []
    return route.fulfill({
      json: {
        count: state === null ? 1240 : state === 'SUCCEEDED' ? 1180 : 0,
        results,
        next: null,
        previous: null,
      },
    })
  })
  await page.route(executionURL, (r) => r.fulfill({ json: completed }))
  await page.route(executionURL + 'receipt/', (r) => r.fulfill({ json: receipt }))
  await page.goto(apiURL + '#/seller/dashboard')
  await signIn(page)
  await expect(page.getByRole('link', { name: /Total submissions/ })).toContainText('1,240')
  await expect(page.getByRole('link', { name: /Total submissions/ })).toContainText(
    'Files you uploaded',
  )
  await expect(page.getByRole('link', { name: /Completed/ })).toContainText('1,180')
  await expect(page.getByRole('link', { name: /Running/ })).toContainText('0')
  await expect(page.getByRole('link', { name: 'Open receipt', exact: true })).toHaveAttribute(
    'href',
    '#/seller/status?id=' + submissionId,
  )
  await expect(page.getByText('6', { exact: true })).toBeVisible()
  await expect(page.getByRole('table').getByText(/11 Dec 2026.*9:00 AM PKT/)).toBeVisible()
  await expect(page.getByText('UPCOMING MODULES')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Forecasts' })).toHaveCount(0)
  await noOverflow(page)
  await page.setViewportSize({ width: 390, height: 844 })
  await noOverflow(page)
  const link = page.getByRole('link', { name: /Completed/ })
  await link.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByLabel('Filter by execution status')).toHaveValue('SUCCEEDED')
  await expect(page.getByRole('link', { name: submission.original_filename })).toBeVisible()
  await noOverflow(page)
})

test('Manager dashboard opens attention filters and distinguishes unavailable totals from zero', async ({
  page,
}) => {
  await mockIdentity(page, 'data_engineer')
  await page.route('**/api/submissions/?**', (r) => {
    const filter = new URL(r.request().url()).searchParams.get('processing_state')
    if (filter === 'RUNNING') return r.fulfill({ status: 503, json: {} })
    return r.fulfill({
      json: { count: filter === 'INTERRUPTED' ? 7 : 0, results: [], previous: null, next: null },
    })
  })
  await page.goto(apiURL + '#/manager/dashboard')
  await signIn(page)
  await expect(page.getByRole('link', { name: /Running/ })).toContainText('Unavailable')
  await expect(page.getByRole('link', { name: /Queued/ })).toContainText('0')
  await expect(page.getByRole('alert')).toContainText('Django')
  const interrupted = page.getByRole('link', { name: /Interrupted imports/ })
  await expect(interrupted).toContainText('7')
  await interrupted.click()
  await expect(page.getByLabel('Filter by execution status')).toHaveValue('INTERRUPTED')
  await expect(page.getByText('No submissions match this view.')).toBeVisible()
})

test('Admin dashboard is read-only and an empty register has a clear status', async ({ page }) => {
  await mockIdentity(page, 'admin')
  await page.route('**/api/submissions/?**', (route) =>
    route.fulfill({ json: { count: 0, results: [], next: null, previous: null } }),
  )
  await page.goto(apiURL + '#/admin/dashboard')
  await signIn(page)
  await expect(page.getByText('No submissions yet.')).toBeVisible()
  await expect(page.getByText(/Read-only access to all imports for this business/)).toBeVisible()
  await expect(page.getByRole('link', { name: /Total submissions/ })).toContainText(
    'Files from all Sellers',
  )
  await expect(page.getByRole('link', { name: 'Open submissions' })).toHaveAttribute(
    'href',
    '#/admin/submissions',
  )
  await expect(
    page.getByRole('link', { name: /Upload|Start processing|Create Account/ }),
  ).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'Upcoming modules' })).toContainText(
    'Create Account',
  )
})

test('API mode keeps the configured business and excludes assignment links and bookmarks', async ({
  page,
}) => {
  await mockIdentity(page, 'admin')
  await page.route('**/api/submissions/?**', (route) =>
    route.fulfill({ json: { count: 0, results: [], next: null, previous: null } }),
  )
  const oldLink = apiURL + '#/admin/assignments?business=indus'
  await page.goto(oldLink)
  await signIn(page)
  await expect(page).toHaveURL(/#\/admin\/dashboard$/)
  await expect(page.getByRole('banner').getByText('Fixture Store')).toBeVisible()
  await expect(page.getByText('Business Assignments', { exact: true })).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'Upcoming modules' })).toContainText('Users')
  await page.goto(oldLink)
  await expect(page.getByRole('heading', { name: 'Access denied' })).toBeVisible()
  await expect(page.getByRole('combobox')).toHaveCount(0)
  await expect(page.getByText('Indus Textiles')).toHaveCount(0)
  await page.getByRole('link', { name: 'Return to dashboard' }).click()
  await expect(page.getByRole('heading', { name: 'Admin dashboard' })).toBeVisible()
})

test('sealed receipt fits desktop and mobile and preserves the full digest for copying', async ({
  page,
  context,
}) => {
  await mockIdentity(page, 'business_analyst')
  await context.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: apiURL })
  const largeReceipt = {
    ...receipt,
    counts: {
      ...receipt.counts,
      source_rows: 14325,
      staged_rows: 14325,
      safe_rows: 14124,
      unresolved_rows: 201,
    },
  }
  await page.route(detailURL, (r) =>
    r.fulfill({
      json: {
        ...finishedSubmission,
        original_filename: 'Example Sales File '.repeat(8) + '.xlsx',
        source_kind: 'EXCEL',
      },
    }),
  )
  await page.route(executionURL, (r) =>
    r.fulfill({
      json: {
        ...completed,
        progress: { ...completed.progress, total_rows: 14325, rows_staged: 14325 },
      },
    }),
  )
  await page.route(executionURL + 'receipt/', (r) =>
    r.fulfill({ json: { ...largeReceipt, source_kind: 'EXCEL' } }),
  )
  await page.goto(apiURL + '#/seller/status?id=' + submissionId)
  await signIn(page)
  const table = page.getByRole('table', { name: 'Sealed receipt row counts' })
  await expect(table.getByRole('cell', { name: '14,325', exact: true })).toHaveCount(2)
  await expect(table.getByRole('cell', { name: '14,124', exact: true })).toBeInViewport()
  await expect(table.getByRole('cell', { name: '201', exact: true })).toBeInViewport()
  await page.getByRole('button', { name: 'Copy receipt reference' }).click()
  await expect
    .poll(() => page.evaluate(() => navigator.clipboard.readText()))
    .toBe(receipt.receipt_digest)
  await noOverflow(page)
  await page.setViewportSize({ width: 375, height: 812 })
  await page.getByText('Batch evidence', { exact: true }).click()
  await noOverflow(page)
  await expect(page.getByRole('cell', { name: '201', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Toggle navigation' }).click()
  await expect(page.getByRole('link', { name: 'Submission Status', exact: true })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', { name: 'Toggle navigation' })).toBeFocused()
})

test('a different execution receipt is never shown on the dashboard or detail page', async ({
  page,
}) => {
  await mockIdentity(page, 'business_analyst')
  await page.route('**/api/submissions/?**', (r) =>
    r.fulfill({ json: { count: 1, results: [finishedSubmission], previous: null, next: null } }),
  )
  await page.route(detailURL, (r) => r.fulfill({ json: finishedSubmission }))
  await page.route(executionURL, (r) => r.fulfill({ json: completed }))
  await page.route(executionURL + 'receipt/', (r) =>
    r.fulfill({ json: { ...receipt, execution_id: ingestionId } }),
  )
  await page.goto(apiURL + '#/seller/dashboard')
  await signIn(page)
  await expect(page.getByRole('alert')).toContainText('does not match')
  await expect(page.getByText('Interpreted (SAFE)', { exact: true })).toHaveCount(0)
  await page.getByRole('link', { name: submission.original_filename }).click()
  await expect(page.getByRole('alert')).toContainText('does not match')
  await expect(page.getByRole('table', { name: 'Sealed receipt row counts' })).toHaveCount(0)
})

test('the file picker and drag area accept a single workbook and reject a multi-file drop', async ({
  page,
}) => {
  await mockIdentity(page, 'business_analyst')
  await page.goto(apiURL + '#/seller/submit')
  await signIn(page)
  const chooser = page.waitForEvent('filechooser')
  await page.getByText('Browse files', { exact: true }).click()
  await (
    await chooser
  ).setFiles({
    name: 'sales.xlsx',
    mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: Buffer.from('contract fixture'),
  })
  await expect(page.getByText('sales.xlsx', { exact: true })).toBeVisible()
  const drop = page.locator('label').filter({ has: page.getByLabel('Sales file') })
  const files = await page.evaluateHandle(() => {
    const transfer = new DataTransfer()
    transfer.items.add(new File(['fixture'], 'new sales.xlsx'))
    transfer.items.add(new File(['fixture'], 'second.csv'))
    return transfer
  })
  await drop.dispatchEvent('drop', { dataTransfer: files })
  await expect(page.getByRole('alert')).toContainText('one sales file')
  await expect(page.getByRole('button', { name: 'Upload file' })).toBeDisabled()
  await files.evaluate((transfer) => transfer.items.remove(1))
  await drop.dispatchEvent('drop', { dataTransfer: files })
  await expect(page.getByText('new sales.xlsx', { exact: true })).toBeVisible()
  await page.getByLabel('File layout').selectOption('TEMPLATE')
  await expect(page.getByRole('button', { name: 'Upload file' })).toBeEnabled()
  await page.getByRole('button', { name: 'Clear selection' }).click()
  await expect(page.getByRole('button', { name: 'Upload file' })).toBeDisabled()
  await files.dispose()
})
