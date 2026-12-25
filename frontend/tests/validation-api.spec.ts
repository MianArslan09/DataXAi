import { expect, test, type Page } from '@playwright/test'
import type { BackendRole } from '../src/auth/roleAdapter'
import {
  fieldChecks,
  type CheckCounts,
  type Finding,
  type ValidationListItem,
  type ValidationReport,
  type ValidationResponse,
} from '../src/services/validation'
import { apiURL } from './helpers'

// Synthetic validation-api-v1 responses served by Playwright, never live evidence.
test.beforeEach(async ({ page }) => {
  await page.route('**/api/**', (route) => route.abort())
})

const submissionId = '5d0f7c9a-0f0e-4a8e-9b1e-0a5fd4b3c111'
const at = '2026-12-24T04:00:00.000Z'
const validationURL = '**/api/submissions/' + submissionId + '/validation/'

function counts(flagged: number): CheckCounts {
  const passed = 1200 - flagged
  return {
    passed,
    flagged,
    not_assessed: 0,
    assessed: 1200,
    pass_rate: passed / 1200,
    findings: flagged,
    fields: {},
  }
}
const flags = [30, 1, 0, 0, 2, 3]
const report: ValidationReport = {
  run_id: 'a7a0d6de-6a52-4c0e-8d54-7f3ce7f4e222',
  summary_digest: 'c'.repeat(64),
  rules_version: 'rules-v1.1',
  thresholds_version: 'thresholds-v1',
  source_profile: 'pk-presentation',
  summary: {
    rows: 1200,
    affected_rows: 40,
    held_rows: 33,
    checks: Object.fromEntries(
      fieldChecks.map((check, i) => [check, counts(flags[i])]),
    ) as ValidationReport['summary']['checks'],
    uses: {
      publication: { passes: 1167, held: 33, excluded: 0 },
      product_demand: { passes: 1100, held: 33, excluded: 67 },
      customer_value: { passes: 900, held: 33, excluded: 267 },
    },
    duplicates: { passed: 1196, candidates: 4, confirmed: 3, not_confirmed: 1 },
    dataset_checks: [
      {
        check_code: 'DS01',
        subject: '',
        status: 'PASSED',
        measured_value: 1,
        threshold: 1,
      },
      {
        check_code: 'DS03',
        subject: 'VALUE_UNREADABLE',
        status: 'WARNING',
        measured_value: 0.025,
        threshold: 0.01,
      },
    ],
  },
  duplicate_samples: {
    CONFIRMED: [
      {
        candidate: { batch: 0, position: 9 },
        first: { batch: 0, position: 4 },
        unconfirmed_fields: [],
      },
    ],
    NOT_CONFIRMED: [],
  },
}
const ready: ValidationResponse = {
  submission_id: submissionId,
  original_filename: 'december.csv',
  source_kind: 'CSV',
  submitted_by: 'fixture_seller',
  receipt_available: true,
  state: 'NOT_REQUESTED',
  stale: false,
  requested_by: null,
  requested_at: null,
  started_at: null,
  finished_at: null,
  failure: null,
  report: null,
}
const queued: ValidationResponse = {
  ...ready,
  state: 'QUEUED',
  requested_by: 'fixture_manager',
  requested_at: at,
}
const running: ValidationResponse = { ...queued, state: 'RUNNING', started_at: at }
const done: ValidationResponse = { ...running, state: 'SUCCEEDED', finished_at: at, report }
const failed: ValidationResponse = {
  ...running,
  state: 'FAILED',
  finished_at: at,
  failure: { code: 'worker_lost', message: 'The worker stopped before validation finished.' },
}
const listed: ValidationListItem = {
  submission_id: submissionId,
  original_filename: ready.original_filename,
  source_kind: 'CSV',
  submitted_by: ready.submitted_by,
  rows: 1200,
  sealed_at: at,
  state: 'NOT_REQUESTED',
  finished_at: null,
}
const finding: Finding = {
  id: 1,
  batch_number: 0,
  position: 6,
  check: 'VALUE_UNREADABLE',
  field: 'unit_price',
  reason: 'PRICE_UNPARSEABLE',
  value: 'Rs. 1,250',
  value_hidden: false,
}
const page1 = <T>(results: T[], count = results.length) => ({
  count,
  next: null,
  previous: null,
  results,
})

async function open(page: Page, role: BackendRole, hash: string) {
  const payload = Buffer.from(
    JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 300 }),
  ).toString('base64url')
  await page.route('**/api/auth/token/', (route) =>
    route.fulfill({ json: { access: 'fixture.' + payload + '.stub', refresh: 'fixture' } }),
  )
  await page.route('**/api/auth/me/', (route) =>
    route.fulfill({
      json: {
        id: 13,
        username: 'fixture_user',
        role,
        full_name: 'Fixture Account',
        email: '',
        is_active: true,
        date_joined: at,
        business: { id: 'fixture-store', name: 'Fixture Store' },
      },
    }),
  )
  await page.goto(apiURL + hash)
  await page.getByLabel('Username', { exact: true }).fill('fixture')
  await page.getByLabel('Password', { exact: true }).fill('fixture')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
}

test('a manager opens validation from the menu, runs it and reads the flagged rows', async ({
  page,
}) => {
  let current = ready
  let starts = 0
  const filters: (string | null)[] = []
  await page.route('**/api/submissions/?**', (r) => r.fulfill({ json: page1([]) }))
  await page.route('**/api/validations/?**', (r) => r.fulfill({ json: page1([listed]) }))
  await page.route(validationURL, (r) => {
    if (r.request().method() === 'POST') {
      starts++
      current = queued
      return r.fulfill({ status: 202, json: queued })
    }
    const shown = current
    if (current.state === 'QUEUED') current = running
    else if (current.state === 'RUNNING') current = done
    return r.fulfill({ json: shown })
  })
  await page.route(validationURL + 'findings/?**', (r) => {
    const check = new URL(r.request().url()).searchParams.get('check')
    filters.push(check)
    const negative: Finding = {
      ...finding,
      id: 2,
      check: 'UNIT_PRICE_NEGATIVE',
      reason: null,
      value: '-5',
    }
    const hidden: Finding = {
      ...finding,
      id: 3,
      field: 'external_customer_id',
      reason: 'IDENTIFIER_NON_INTEGRAL',
      value: null,
      value_hidden: true,
    }
    const blank: Finding = {
      ...finding,
      id: 4,
      check: 'INVOICE_NUMBER_REQUIRED',
      field: 'invoice_no',
      reason: null,
      value: '  ',
    }
    return r.fulfill({ json: page1(check ? [negative] : [finding, negative, hidden, blank]) })
  })
  await open(page, 'data_engineer', '#/manager/dashboard')
  await page
    .getByRole('navigation')
    .getByRole('link', { name: 'Validation Findings', exact: true })
    .click()
  await expect(page.getByRole('cell', { name: 'Not validated' })).toBeVisible()
  await page.getByRole('link', { name: 'december.csv' }).click()
  await page.getByRole('button', { name: 'Run validation' }).click()
  await expect(page.getByText('Waiting for an available worker')).toBeVisible()
  await expect(page.getByText('Checking the rows')).toBeVisible()

  const totals = page.getByRole('table', { name: 'Validation row counts' })
  await expect(totals.getByRole('row', { name: /Rows checked/ })).toContainText('1,200')
  await expect(totals.getByRole('row', { name: /Rows held/ })).toContainText('33')
  await expect(totals.getByRole('row', { name: /without a hold/ })).toContainText('1,167')
  await expect(page.getByRole('row', { name: /Possible repeated sale R07/ })).toContainText('4')
  await expect(page.getByRole('row', { name: /All rows accounted for/ })).toContainText('Passed')
  await expect(page.getByRole('row', { name: /2.5%.*up to 1%/ })).toContainText('Warning')

  const bad = page.getByRole('row', { name: /Rs\. 1,250/ })
  await expect(bad).toContainText('Batch 0, row 7')
  await expect(bad).toContainText('Not written as a plain number')
  await expect(page.getByRole('row', { name: /Customer ID/ })).toContainText('Hidden')
  await expect(page.getByRole('row', { name: /The cell has no value/ })).toContainText(
    'Only spaces',
  )
  await page.getByLabel('Filter by check').selectOption('UNIT_PRICE_NEGATIVE')
  await expect(page.getByText('The price is below zero')).toBeVisible()
  await expect(bad).toHaveCount(0)
  expect(filters).toEqual([null, 'UNIT_PRICE_NEGATIVE'])
  expect(starts).toBe(1)
  await expect(page.getByRole('button', { name: /Run validation|Repair|Fix|Publish/ })).toHaveCount(
    0,
  )
})

test('a failed validation explains itself and can be run again', async ({ page }) => {
  let current = failed
  await page.route(validationURL, (r) => {
    if (r.request().method() === 'POST') current = running
    return r.fulfill({ json: current })
  })
  await open(page, 'data_engineer', '#/manager/validation?id=' + submissionId)
  await expect(page.getByRole('alert')).toContainText('worker stopped before validation finished')
  await page.getByRole('button', { name: 'Run validation again' }).click()
  await expect(page.getByText('Checking the rows')).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('an administrator reads the totals without the start button or the rows', async ({ page }) => {
  let rowReads = 0
  await page.route(validationURL, (r) => r.fulfill({ json: done }))
  await page.route(validationURL + 'findings/?**', (r) => {
    rowReads++
    return r.fulfill({ status: 403, json: {} })
  })
  await open(page, 'admin', '#/admin/validation?id=' + submissionId)
  await expect(page.getByRole('table', { name: 'Validation row counts' })).toBeVisible()
  await expect(page.getByText('Administrators see the totals only.')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Flagged rows' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: /Run validation/ })).toHaveCount(0)
  expect(rowReads).toBe(0)
})

test('a seller has no validation page', async ({ page }) => {
  let reads = 0
  await page.route('**/api/validations/**', (r) => {
    reads++
    return r.abort()
  })
  await open(page, 'business_analyst', '#/seller/validation')
  await page.route('**/api/submissions/?**', (r) => r.fulfill({ json: page1([]) }))
  await expect(page.getByRole('navigation')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Validation Findings' })).toHaveCount(0)
  await page.goto(apiURL + '#/seller/validation')
  await expect(page.getByRole('heading', { name: 'Access denied' })).toBeVisible()
  expect(reads).toBe(0)
})

test('an outdated result can be replaced, a damaged one cannot, and results fit a phone', async ({
  page,
}) => {
  let problem = 'validation_report_outdated'
  await page.route(validationURL, (r) =>
    problem
      ? r.fulfill({
          status: 409,
          json: { error: { code: problem, message: 'Reason: ' + problem, details: {} } },
        })
      : r.fulfill({ json: done }),
  )
  await page.route(validationURL + 'findings/?**', (r) => r.fulfill({ json: page1([finding]) }))
  await open(page, 'data_engineer', '#/manager/validation?id=' + submissionId)
  await expect(page.getByRole('alert')).toContainText('validation_report_outdated')
  await expect(page.getByRole('button', { name: 'Run validation' })).toBeVisible()
  problem = 'validation_report_unavailable'
  await page.getByRole('button', { name: 'Reload' }).click()
  await expect(page.getByRole('alert')).toContainText(problem)
  await expect(page.getByRole('button', { name: 'Run validation' })).toHaveCount(0)
  problem = ''
  await page.getByRole('button', { name: 'Reload' }).click()
  await expect(page.getByText('Rs. 1,250')).toBeVisible()
  await page.setViewportSize({ width: 375, height: 812 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  )
})
