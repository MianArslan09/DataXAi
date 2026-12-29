import { expect, test, type Page } from '@playwright/test'
import type { BackendRole } from '../src/auth/roleAdapter'
import type {
  ConfirmedMapping,
  ImportSource,
  InspectionJob,
  PreviewJob,
  SubmissionResponse,
} from '../src/services/submissions'
import { apiURL } from './helpers'

// Contract examples for the S1.2 mapping endpoints, served by Playwright. All names and
// values are invented; none is live import evidence.
test.beforeEach(async ({ page }) => {
  await page.route('**/api/**', (route) => route.abort())
})

const submissionId = '5b0d6a2e-7c41-4f3a-9d8e-2a6f1c9e4b70'
const sourceId = 'c3a91f4e-2d7b-4e5a-8f60-91b2d4e7a3c5'
const previewId = '9e4b2c71-6a3d-4f85-b0e2-3c7d1a5f9b48'
const versionId = '1f7c3e9a-4b2d-4a6e-9c81-7d5e2b3a6f04'
const created = '2026-12-25T06:00:00.000Z'
const digest = 'd'.repeat(64)
const seller = { id: 21, username: 'fixture_seller', role: 'business_analyst' } as const
const manager = { id: 22, username: 'fixture_manager', role: 'data_engineer' } as const
const header = ['Bill No', 'Bill Date', 'Item', 'Qty', 'Rate', 'Amount', 'Mobile']

const source: ImportSource = {
  id: sourceId,
  name: 'Invented shop export',
  sales_channel: 'POS',
  source_kind: 'CSV',
  profile: 'pk-retail',
  created_by: seller,
  created_at: created,
  latest_version: null,
}
const submission: SubmissionResponse = {
  id: submissionId,
  source_reference: 'export.csv',
  original_filename: 'export.csv',
  source_kind: 'CSV',
  profile: 'pk-retail',
  size_bytes: 120,
  content_sha256: '4'.repeat(64),
  submitted_by: seller,
  created_at: created,
  processing_state: 'NOT_REQUESTED',
  execution: null,
  import_source: { id: sourceId, name: source.name, sales_channel: 'POS' },
  mapping_state: 'NEEDS_MAPPING',
  mapping: null,
  selected_sheets: null,
}
const confirmedSubmission: SubmissionResponse = {
  ...submission,
  mapping_state: 'CONFIRMED',
  mapping: { id: versionId, version: 1, digest, confirmed_at: created },
}
const inspection = (state: InspectionJob['state']): InspectionJob => ({
  id: '0c5e7a92-1b4d-4f36-8e2a-5d9c3b7f1a60',
  kind: 'INSPECTION',
  state,
  requested_at: created,
  started_at: state === 'QUEUED' ? null : created,
  finished_at: state === 'SUCCEEDED' ? created : null,
  failure: null,
  result:
    state === 'SUCCEEDED'
      ? {
          latest_version: null,
          sheets: [
            {
              name: null,
              columns: header,
              column_count: header.length,
              usable: true,
              // "Amount" is never suggested as the unit price, and Mobile never as a customer.
              suggestions: {
                order_id: 1,
                order_datetime: 2,
                product_name: 3,
                quantity: 4,
                unit_price: 5,
              },
              matches_latest_version: false,
              matching_sources: [],
            },
          ],
        }
      : null,
})
const fields = {
  order_id: 'Bill No',
  order_datetime: 'Bill Date',
  product_name: 'Item',
  quantity: 'Qty',
  unit_price: 'Rate',
}
function preview(overrides: Partial<NonNullable<PreviewJob['result']>> = {}): PreviewJob {
  return {
    id: previewId,
    kind: 'PREVIEW',
    state: 'SUCCEEDED',
    requested_at: created,
    started_at: created,
    finished_at: created,
    failure: null,
    mapping_digest: digest,
    mapping: {
      contract: 'column-mapping-v1',
      header,
      fields,
      not_supplied: ['customer_id'],
      product_code_from_name: true,
    },
    sheet_names: null,
    result: {
      rows: [
        {
          position: 1,
          status: 'SAFE',
          values: {
            order_id: 'INV-1001',
            order_datetime: '25/12/2026 14:05',
            product_name: 'Tea pack',
            quantity: '2',
            unit_price: '450',
          },
          interpreted: { order_datetime: '2026-12-25T09:05:00Z', quantity: '2', unit_price: '450' },
          issues: [],
        },
        {
          position: 2,
          status: 'UNRESOLVED',
          values: {
            order_id: 'INV-1002',
            order_datetime: '25/12/2026',
            product_name: 'Sugar',
            quantity: '1',
            unit_price: '300',
          },
          interpreted: null,
          issues: [{ field: 'order_datetime', code: 'DATE_ONLY' }],
        },
      ],
      row_count: 2,
      safe_rows: 1,
      unresolved_rows: 1,
      interpretation_failed: false,
      customer_id_phone_like: false,
      order_id_prefix_c_rows: 0,
      rows_removed: false,
      ...overrides,
    },
  }
}
const confirmed: ConfirmedMapping = {
  id: versionId,
  source: { id: sourceId, name: source.name, sales_channel: 'POS' },
  version: 1,
  digest,
  header,
  fields,
  not_supplied: ['customer_id'],
  product_code_from_name: true,
  heading_row: 1,
  unit_price_is_selling_price: true,
  return_convention: 'NEGATIVE_QUANTITY',
  currency: 'PKR',
  timezone: 'Asia/Karachi',
  date_order: 'DMY',
  preview_id: previewId,
  confirmed_by: seller,
  confirmed_at: created,
  selected_sheets: null,
}

async function signInAs(page: Page, role: BackendRole, path: string) {
  const payload = Buffer.from(
    JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 300 }),
  ).toString('base64url')
  await page.route('**/api/auth/token/', (route) =>
    route.fulfill({ json: { access: 'fixture.' + payload + '.stub', refresh: 'fixture' } }),
  )
  const user = role === 'business_analyst' ? seller : manager
  await page.route('**/api/auth/me/', (route) =>
    route.fulfill({
      json: {
        ...user,
        full_name: 'Fixture Account',
        is_active: true,
        business: { id: 'fixture-store', name: 'Fixture Store' },
      },
    }),
  )
  await page.goto(apiURL + path)
  await page.getByLabel('Username', { exact: true }).fill('fixture')
  await page.getByLabel('Password', { exact: true }).fill('fixture')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByText(/API contract preview/)).toBeVisible()
}

test('a Seller adds a shop layout and uploads with it, without the fixed profile', async ({
  page,
}) => {
  let sources: ImportSource[] = []
  const saved: unknown[] = []
  let upload = ''
  await page.route('**/api/import-sources/**', async (route) => {
    if (route.request().method() === 'POST') {
      saved.push(route.request().postDataJSON())
      sources = [source]
      return route.fulfill({ status: 201, json: source })
    }
    return route.fulfill({
      json: { count: sources.length, next: null, previous: null, results: sources },
    })
  })
  await page.route('**/api/submissions/', (route) => {
    upload = route.request().postDataBuffer()!.toString()
    return route.fulfill({ status: 201, json: submission })
  })
  await signInAs(page, 'business_analyst', '#/seller/submit')
  await page.getByLabel('Sales file').setInputFiles({
    name: 'export.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from('invented'),
  })
  await page.getByRole('button', { name: 'Add a shop layout' }).click()
  await page.getByLabel('Layout name').fill(source.name)
  await expect(page.getByLabel('File type')).toBeDisabled()
  // The channel is never guessed: the layout cannot be saved without one.
  await expect(page.getByRole('button', { name: 'Save layout' })).toBeDisabled()
  await page.getByLabel('Sales channel').selectOption('POS')
  // Enter saves the layout and must not submit the upload around it.
  await page.getByLabel('Layout name').press('Enter')
  await expect(page.getByLabel('File layout')).toHaveValue(sourceId)
  expect(saved).toEqual([{ name: source.name, source_kind: 'CSV', sales_channel: 'POS' }])
  expect(upload).toBe('')
  await page.getByRole('button', { name: 'Upload file' }).click()
  await expect(page.getByRole('link', { name: 'Match the columns' })).toHaveAttribute(
    'href',
    '#/seller/status?id=' + submissionId,
  )
  expect(upload).toContain('name="import_source"\r\n\r\n' + sourceId)
  expect(upload).not.toContain('name="profile"')
  await expect(page.getByRole('link', { name: 'Order sheet (CSV)' })).toHaveAttribute(
    'href',
    'templates/dataxai-order-sheet.csv',
  )
})

test('a Seller matches columns, previews, confirms the facts and sees the confirmed mapping', async ({
  page,
}) => {
  let checks = 0
  let previewed = false
  let confirmedNow = false
  const draftBodies: unknown[] = []
  const confirmations: unknown[] = []
  const base = '**/api/submissions/' + submissionId + '/'
  await page.route(base, (route) =>
    route.fulfill({ json: confirmedNow ? confirmedSubmission : submission }),
  )
  await page.route(base + 'inspection/', (route) =>
    route.fulfill({ json: inspection(++checks === 1 ? 'RUNNING' : 'SUCCEEDED') }),
  )
  await page.route(base + 'preview/', (route) => {
    if (route.request().method() === 'POST') {
      draftBodies.push(route.request().postDataJSON())
      previewed = true
      return route.fulfill({ status: 202, json: { ...preview(), state: 'QUEUED', result: null } })
    }
    if (!previewed)
      return route.fulfill({
        status: 404,
        json: { error: { code: 'not_found', message: 'Not found.' } },
      })
    return route.fulfill({ json: preview() })
  })
  await page.route(base + 'mapping/', (route) => {
    if (route.request().method() === 'POST') {
      confirmations.push(route.request().postDataJSON())
      confirmedNow = true
    }
    return route.fulfill({ json: confirmed })
  })
  await signInAs(page, 'business_analyst', '#/seller/status?id=' + submissionId)
  await expect(page.getByText('The worker is reading the first row of the file')).toBeVisible()
  await expect(page.getByLabel('Order number')).toHaveValue('Bill No')
  await expect(page.getByLabel('Unit price')).toHaveValue('Rate')
  await expect(page.getByLabel('Customer ID')).toHaveValue('')
  await expect(page.getByRole('button', { name: 'Preview' })).toBeDisabled()
  await page.getByLabel('Customer ID').selectOption({ label: 'The file does not have this' })
  await page.getByLabel('Product code').selectOption({ label: 'Use the product name as the code' })
  await page.getByRole('button', { name: 'Preview' }).click()
  await expect(page.getByRole('cell', { name: 'Tea pack' })).toBeVisible()
  await expect(page.getByRole('cell', { name: 'Order date and time: DATE_ONLY' })).toBeVisible()
  // The phone column is never sent, and the draft names only the chosen columns.
  expect(draftBodies).toEqual([
    {
      columns: [
        { column: 'Bill No', field: 'order_id' },
        { column: 'Bill Date', field: 'order_datetime' },
        { column: 'Item', field: 'product_name' },
        { column: 'Qty', field: 'quantity' },
        { column: 'Rate', field: 'unit_price' },
      ],
      not_supplied: ['customer_id'],
      product_code_from_name: true,
    },
  ])
  const confirm = page.getByRole('button', { name: 'Confirm mapping' })
  await expect(confirm).toBeDisabled()
  await page.getByLabel('The first row of the file holds the column names.').check()
  await page.getByLabel(/is the selling price of one unit/).check()
  const returns = page.getByLabel('How does the file mark returns?')
  await returns.selectOption('STATUS_COLUMN')
  await expect(page.getByText(/treats a line as a return when its status is one of/)).toContainText(
    'Returned, Return, Refunded, Refund, Cancelled, Canceled',
  )
  await returns.selectOption('NEGATIVE_QUANTITY')
  await expect(page.getByText(/treats a line as a return when its status/)).toHaveCount(0)
  await page.getByLabel(/Pakistani rupees/).check()
  await confirm.click()
  await expect(page.getByRole('heading', { name: 'Confirmed column mapping' })).toBeVisible()
  await expect(
    page.getByRole('row', { name: 'Product code Taken from the product name' }),
  ).toBeVisible()
  expect(confirmations).toEqual([
    {
      preview_id: previewId,
      mapping_digest: digest,
      heading_row: 1,
      unit_price_is_selling_price: true,
      return_convention: 'NEGATIVE_QUANTITY',
      currency: 'PKR',
      timezone: 'Asia/Karachi',
      date_order: 'DMY',
    },
  ])
  // A Seller never starts processing.
  await expect(page.getByRole('button', { name: 'Start processing' })).toHaveCount(0)
})

test('a changed choice makes the preview stale, and order numbers with C need that convention', async ({
  page,
}) => {
  const base = '**/api/submissions/' + submissionId + '/'
  await page.route(base, (route) => route.fulfill({ json: submission }))
  await page.route(base + 'inspection/', (route) =>
    route.fulfill({ json: inspection('SUCCEEDED') }),
  )
  await page.route(base + 'preview/', (route) =>
    route.fulfill({ json: preview({ order_id_prefix_c_rows: 3 }) }),
  )
  await signInAs(page, 'business_analyst', '#/seller/status?id=' + submissionId)
  // An earlier preview restores its own choices.
  await expect(page.getByLabel('Customer ID')).toHaveValue('__none__')
  await expect(page.getByText('3 order numbers start with C.')).toBeVisible()
  await page.getByLabel('The first row of the file holds the column names.').check()
  await page.getByLabel(/is the selling price of one unit/).check()
  await page.getByLabel(/Pakistani rupees/).check()
  await page.getByLabel('How does the file mark returns?').selectOption('NO_RETURNS')
  await expect(page.getByText('Some order numbers start with C.')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Confirm mapping' })).toBeDisabled()
  await page.getByLabel('How does the file mark returns?').selectOption('INVOICE_PREFIX_C')
  await expect(page.getByRole('button', { name: 'Confirm mapping' })).toBeEnabled()
  await page.getByLabel('City').selectOption('Mobile')
  await expect(page.getByText('This preview used different choices.')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Confirm mapping' })).toHaveCount(0)
})

test('a Manager waits for the mapping, then starts with the confirmed digest', async ({ page }) => {
  let confirmedNow = false
  const starts: unknown[] = []
  const base = '**/api/submissions/' + submissionId + '/'
  await page.route(base, (route) =>
    route.fulfill({ json: confirmedNow ? confirmedSubmission : submission }),
  )
  await page.route(base + 'mapping/', (route) => route.fulfill({ json: confirmed }))
  await page.route(base + 'execution/', (route) => {
    starts.push(route.request().postDataJSON())
    return route.fulfill({
      status: 409,
      json: { error: { code: 'stop', message: 'Fixture stop.' } },
    })
  })
  await signInAs(page, 'data_engineer', '#/manager/batch?id=' + submissionId)
  await expect(page.getByText('Waiting for the column mapping')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Start processing' })).toHaveCount(0)
  await expect(page.getByLabel('Order number')).toHaveCount(0)
  confirmedNow = true
  await page.getByRole('button', { name: 'Refresh submission' }).click()
  await expect(page.getByRole('heading', { name: 'Confirmed column mapping' })).toBeVisible()
  await page.getByRole('button', { name: 'Start processing' }).click()
  await expect(page.getByRole('alert')).toContainText('Fixture stop.')
  expect(starts).toEqual([{ mapping_digest: digest }])
})

test('nothing is uploaded until the Seller chooses a layout', async ({ page }) => {
  let uploads = 0
  await page.route('**/api/import-sources/**', (route) =>
    route.fulfill({
      json: {
        count: 2,
        next: null,
        previous: null,
        // The second layout was saved before channels were recorded.
        results: [source, { ...source, id: versionId, name: 'Older layout', sales_channel: null }],
      },
    }),
  )
  await page.route('**/api/submissions/', (route) => {
    uploads += 1
    return route.fulfill({ status: 201, json: submission })
  })
  await signInAs(page, 'business_analyst', '#/seller/submit')
  await page.getByLabel('Sales file').setInputFiles({
    name: 'export.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from('invented'),
  })
  const button = page.getByRole('button', { name: 'Upload file' })
  await expect(page.getByLabel('File layout')).toHaveValue('')
  await expect(page.getByText('Choose the file layout to upload this file.')).toBeVisible()
  await expect(button).toBeDisabled()
  await expect(
    page.getByRole('option', { name: /Invented shop export · Shop counter/ }),
  ).toHaveCount(1)
  await expect(page.getByRole('option', { name: /Older layout · Not stated/ })).toHaveCount(1)
  await page.getByLabel('File layout').selectOption(sourceId)
  await expect(button).toBeEnabled()
  // A file of the other type clears the choice instead of falling back to the template.
  await page.getByLabel('Sales file').setInputFiles({
    name: 'export.xlsx',
    mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: Buffer.from('invented'),
  })
  await expect(page.getByLabel('File layout')).toHaveValue('')
  await expect(button).toBeDisabled()
  expect(uploads).toBe(0)
})

test('the preview never shows customer IDs, and a Seller can reopen and keep a confirmed mapping', async ({
  page,
}) => {
  const withCustomer = preview()
  withCustomer.mapping = {
    ...withCustomer.mapping,
    fields: { ...fields, customer_id: 'Amount' },
    not_supplied: [],
  }
  withCustomer.result!.rows[0].values.customer_id = 'CUST-0077'
  const base = '**/api/submissions/' + submissionId + '/'
  await page.route(base, (route) => route.fulfill({ json: confirmedSubmission }))
  await page.route(base + 'mapping/', (route) => route.fulfill({ json: confirmed }))
  await page.route(base + 'inspection/', (route) =>
    route.fulfill({ json: inspection('SUCCEEDED') }),
  )
  await page.route(base + 'preview/', (route) => route.fulfill({ json: withCustomer }))
  await signInAs(page, 'business_analyst', '#/seller/status?id=' + submissionId)
  await expect(page.getByRole('heading', { name: 'Confirmed column mapping' })).toBeVisible()
  await page.getByRole('button', { name: 'Change mapping' }).click()
  await expect(page.getByRole('cell', { name: 'Tea pack' })).toBeVisible()
  await expect(page.getByText('CUST-0077')).toHaveCount(0)
  await expect(page.getByRole('columnheader', { name: 'Customer ID' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Keep the confirmed mapping' }).click()
  await expect(page.getByRole('heading', { name: 'Confirmed column mapping' })).toBeVisible()
  await expect(page.getByLabel('Order number')).toHaveCount(0)
})
