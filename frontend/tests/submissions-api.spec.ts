import { test, expect } from '@playwright/test'
import { DjangoAuth } from '../src/services/apiClient'
import {
  SubmissionApi,
  executionEvidence,
  type ExecutionResponse,
} from '../src/services/submissions'
import { apiURL } from './helpers'

const submissionId = '3f9c2b1e-5a7d-4c8e-9a51-1d2f0e6b7a90'
const key = '0b6f8a52-6a39-4d55-9d0b-4b1c6c2f8e11'
const identity = {
  id: 7,
  username: 'seller_a',
  full_name: 'Sample Seller',
  role: 'business_analyst',
  is_active: true,
  business: { id: 'store', name: 'Sample Store' },
}

function token(marker: string) {
  const payload = JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 300 })
  return marker + '.' + Buffer.from(payload).toString('base64url') + '.stub'
}

test('login restores an authorised submission link and business context', async ({ page }) => {
  await page.route('**/api/auth/token/', (route) =>
    route.fulfill({ json: { access: token('first'), refresh: 'fixture' } }),
  )
  await page.route('**/api/auth/me/', (route) => route.fulfill({ json: identity }))
  const link = apiURL + '#/seller/status?id=' + submissionId
  await page.goto(link)
  await page.getByLabel('Username', { exact: true }).fill(identity.username)
  await page.getByLabel('Password', { exact: true }).fill('fixture')
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByText(identity.business.name, { exact: true })).toBeVisible()
  await expect(page).toHaveURL(link)
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(apiURL + '#/login')
})

test('concurrent upload and list renew once and preserve file and key on retry', async () => {
  const originalFetch = globalThis.fetch
  const first = token('first')
  const second = token('second')
  let renewals = 0
  const uploads: { key: string | null; name: string; content: string }[] = []
  const auth = new DjangoAuth()
  const api = new SubmissionApi(auth)
  globalThis.fetch = async (input, init) => {
    const path = String(input)
    if (path === '/api/auth/token/') return Response.json({ access: first, refresh: 'fixture' })
    if (path === '/api/auth/me/') return Response.json(identity)
    if (path === '/api/auth/token/refresh/') {
      renewals++
      return Response.json({ access: second })
    }
    const headers = new Headers(init?.headers)
    const upload = init?.body instanceof FormData ? init.body : null
    if (upload) {
      const file = upload.get('file') as File
      uploads.push({
        key: headers.get('Idempotency-Key'),
        name: file.name,
        content: await file.text(),
      })
    }
    if (headers.get('Authorization') !== 'Bearer ' + second)
      return Response.json({}, { status: 401 })
    return Response.json(upload ? { id: submissionId } : { results: [], count: 0 })
  }
  try {
    await auth.login(identity.username, 'fixture')
    const [submission, list] = await Promise.all([
      api.upload(new File(['invoice'], 'orders.csv'), key),
      api.listSubmissions(),
    ])
    expect(submission.id).toBe(submissionId)
    expect(list.count).toBe(0)
    expect(renewals).toBe(1)
    const expected = { key, name: 'orders.csv', content: 'invoice' }
    expect(uploads).toEqual([expected, expected])
    auth.logout()
    await expect(api.getSubmission(submissionId)).rejects.toThrow('Session expired')
  } finally {
    globalThis.fetch = originalFetch
  }
})

test('signing out cancels the current refresh token and always ends the local session', async () => {
  const originalFetch = globalThis.fetch
  const cancelled: string[] = []
  const auth = new DjangoAuth()
  globalThis.fetch = async (input, init) => {
    const path = String(input)
    if (path === '/api/auth/token/')
      return Response.json({ access: token('first'), refresh: 'refresh-1' })
    if (path === '/api/auth/token/refresh/')
      return Response.json({ access: token('second'), refresh: 'refresh-2' })
    if (path === '/api/auth/me/') return Response.json(identity)
    if (path === '/api/auth/logout/') {
      cancelled.push(JSON.parse(String(init?.body)).refresh)
      throw new TypeError('offline')
    }
    throw new Error('Unexpected request: ' + path)
  }
  try {
    await auth.login(identity.username, 'fixture')
    await auth.renew()
    auth.logout()
    expect(cancelled).toEqual(['refresh-2'])
    await expect(auth.authorized('/api/submissions/')).rejects.toThrow('Session expired')
    auth.logout()
    expect(cancelled).toHaveLength(1)

    await auth.login(identity.username, 'fixture')
    const renewal = auth.renew()
    auth.logout()
    await expect(renewal).rejects.toThrow('Session ended')
    expect(cancelled).toEqual(['refresh-2', 'refresh-1', 'refresh-2'])
  } finally {
    globalThis.fetch = originalFetch
  }
})

test('staging and interpretation use separate timestamps and no premature receipt', () => {
  const staged = '2026-12-11T05:13:20.010Z'
  const interpreted = '2026-12-11T05:13:41.300Z'
  const run: ExecutionResponse = {
    id: 'a41d9764-518b-4521-aa17-5ac241ad433d',
    submission_id: submissionId,
    ingestion_id: 'c7e2534e-0968-45d5-928b-7ec4eefb7104',
    state: 'RUNNING',
    stale: false,
    transformation_version: 'interpretation-v2',
    profile: 'pk-presentation',
    batch_size: 50000,
    requested_by: { id: 8, role: 'data_engineer', username: 'manager' },
    requested_at: '2026-12-11T05:13:00.000Z',
    started_at: '2026-12-11T05:13:01.250Z',
    heartbeat_at: interpreted,
    finished_at: null,
    attempt_count: 1,
    progress: {
      phase: 'PROCESSING',
      batches_staged: 1,
      rows_staged: 12,
      batches_interpreted: 1,
      total_batches: null,
      total_rows: null,
      batches: [
        {
          batch_number: 0,
          source_name: 'csv:orders.csv',
          sheet: null,
          rows: 12,
          staged_at: staged,
          interpreted: true,
          interpreted_at: interpreted,
        },
      ],
    },
    failure: null,
    receipt_available: false,
  }
  const evidence = executionEvidence(run)
  expect(evidence.batchEvents.map((event) => event.at)).toEqual([staged, interpreted])
  expect(evidence.receiptId).toBeNull()
  expect(evidence.counts).toBeNull()
  expect(evidence.rowsStaged).toBe(12)
  expect(evidence.batchesInterpreted).toBe(1)
})
