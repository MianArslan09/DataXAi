import { useEffect, useMemo, useRef, useState } from 'react'
import { Columns3, Eye, FileCheck2, RefreshCw, ShieldCheck } from 'lucide-react'
import { Badge, Busy, Card, Notice, Table } from '../components/ui'
import { ImportTime, Reference, shortReference } from '../components/ImportUI'
import { ApiError } from '../services/apiClient'
import { number } from '../services/contracts'
import {
  channelLabel,
  fieldLabel,
  returnConventions,
  returnStatusWords,
  standardFields,
  type ConfirmedMapping,
  type DraftMapping,
  type InspectedSheet,
  type InspectionJob,
  type PreviewJob,
  type ReturnConvention,
  type StandardField,
  type SubmissionApi,
  type SubmissionResponse,
} from '../services/submissions'

// Fixed facts of each mapped profile (apps/submissions/processing.py). The Seller
// confirms them; the server refuses values that differ from the profile.
const profileFacts: Record<string, { currency: string; timezone: string; date_order: string }> = {
  'pk-retail': { currency: 'PKR', timezone: 'Asia/Karachi', date_order: 'DMY' },
}
const NONE = '__none__'
const FROM_NAME = '__from_name__'
const declarable: StandardField[] = ['product_code', 'product_name', 'customer_id']
const pollDelay = (started: number) => (Date.now() - started < 60000 ? 2000 : 5000)

type Choices = Partial<Record<StandardField, string>>

function message(cause: unknown, fallback: string) {
  return cause instanceof Error ? cause.message : fallback
}

// Columns with a usable name, in file order. Blank headings cannot be mapped.
function namedColumns(sheet: InspectedSheet | undefined) {
  return (sheet?.columns ?? []).filter((name): name is string => typeof name === 'string')
}

function suggested(sheet: InspectedSheet): Choices {
  const choices: Choices = {}
  for (const [field, position] of Object.entries(sheet.suggestions)) {
    const name = sheet.columns?.[(position as number) - 1]
    if (typeof name === 'string') choices[field as StandardField] = name
  }
  return choices
}

function fromPreview(preview: PreviewJob): Choices {
  const choices: Choices = { ...preview.mapping.fields }
  for (const field of preview.mapping.not_supplied) choices[field] = NONE
  if (preview.mapping.product_code_from_name) choices.product_code = FROM_NAME
  return choices
}

// The draft the server receives, or an error naming the first field that needs a choice.
function draftOf(choices: Choices, sheets: string[] | null): DraftMapping | string {
  const draft: DraftMapping = { columns: [], not_supplied: [], product_code_from_name: false }
  if (sheets) draft.sheet_names = sheets
  const used = new Map<string, StandardField>()
  for (const { name, need } of standardFields) {
    const choice = choices[name] ?? ''
    if (choice === FROM_NAME) draft.product_code_from_name = true
    else if (choice === NONE) {
      if (declarable.includes(name)) draft.not_supplied.push(name)
    } else if (choice) {
      const earlier = used.get(choice)
      if (earlier) return fieldLabel(name) + ' and ' + fieldLabel(earlier) + ' use the same column.'
      used.set(choice, name)
      draft.columns.push({ column: choice, field: name })
    } else if (need === 'required') return 'Choose the column that holds ' + fieldLabel(name) + '.'
    else if (need !== 'optional')
      return 'Choose a column for ' + fieldLabel(name) + ', or say the file does not have it.'
  }
  const nameMapped = !!choices.product_name && choices.product_name !== NONE
  if (draft.product_code_from_name && !nameMapped)
    return 'Product code can only come from the product name when Product name has a column.'
  if (!draft.columns.some((c) => c.field === 'product_code' || c.field === 'product_name'))
    return 'Map a column to Product code or Product name.'
  return draft
}

function sameDraft(preview: PreviewJob | null, draft: DraftMapping | string) {
  if (!preview || typeof draft === 'string') return false
  const fields = Object.fromEntries(draft.columns.map((c) => [c.field, c.column]))
  const mapping = preview.mapping
  return (
    JSON.stringify(Object.entries(fields).sort()) ===
      JSON.stringify(Object.entries(mapping.fields).sort()) &&
    JSON.stringify([...draft.not_supplied].sort()) ===
      JSON.stringify([...mapping.not_supplied].sort()) &&
    draft.product_code_from_name === mapping.product_code_from_name &&
    JSON.stringify(draft.sheet_names ?? null) === JSON.stringify(preview.sheet_names ?? null)
  )
}

function FieldChoice({
  field,
  columns,
  value,
  disabled,
  onChange,
}: {
  field: (typeof standardFields)[number]
  columns: string[]
  value: string
  disabled: boolean
  onChange: (value: string) => void
}) {
  const id = 'map-' + field.name
  const required = field.need === 'required'
  return (
    <tr>
      <th scope="row">
        <label htmlFor={id}>{field.label}</label>
        <small>
          {required
            ? 'Required'
            : field.need === 'code_or_name'
              ? 'Code or name required'
              : field.need === 'declared'
                ? 'Choose a column or none'
                : 'Optional'}
        </small>
      </th>
      <td>
        <select
          id={id}
          value={value}
          disabled={disabled}
          onChange={(event) => onChange(event.target.value)}
        >
          <option value="">
            {field.need === 'optional' ? 'Not imported' : 'Choose a column…'}
          </option>
          {columns.map((column) => (
            <option key={column} value={column}>
              {column}
            </option>
          ))}
          {field.need !== 'required' && field.need !== 'optional' && (
            <option value={NONE}>The file does not have this</option>
          )}
          {field.name === 'product_code' && (
            <option value={FROM_NAME}>Use the product name as the code</option>
          )}
        </select>
      </td>
    </tr>
  )
}

function PreviewResult({ preview }: { preview: PreviewJob }) {
  const result = preview.result
  if (!result) return null
  // The backend never sends customer IDs, so the preview has no column for them.
  const shown = standardFields.filter(
    (field) => field.name !== 'customer_id' && preview.mapping.fields[field.name] !== undefined,
  )
  return (
    <div className="stack">
      <div className="import-stats">
        <div>
          <small>Rows previewed</small>
          <strong>{number(result.row_count)}</strong>
        </div>
        <div>
          <small>Read cleanly (SAFE)</small>
          <strong>{number(result.safe_rows)}</strong>
        </div>
        <div>
          <small>With issues (UNRESOLVED)</small>
          <strong>{number(result.unresolved_rows)}</strong>
        </div>
      </div>
      {result.interpretation_failed && (
        <Notice error>
          The preview rows could not be read with this mapping. Check the date, quantity and price
          columns.
        </Notice>
      )}
      {result.customer_id_phone_like && (
        <Notice error>
          The Customer ID column holds phone numbers. Choose another column, or say the file does
          not have customer IDs.
        </Notice>
      )}
      {result.order_id_prefix_c_rows > 0 && (
        <div className="soft-note" role="status">
          {number(result.order_id_prefix_c_rows)} order{' '}
          {result.order_id_prefix_c_rows === 1 ? 'number starts' : 'numbers start'} with C. Confirm
          below that a C marks a return, or correct the file.
        </div>
      )}
      {result.rows_removed ? (
        <p className="muted">The sample rows were removed when processing started.</p>
      ) : (
        <div className="import-table mapping-preview">
          <Table
            headers={['Row', 'Result', ...shown.map((field) => field.label), 'Read as', 'Issues']}
            empty="The file has no rows to preview."
            rows={result.rows.map((row) => [
              number(row.position),
              <Badge>{row.status === 'SAFE' ? 'Completed' : 'Review'}</Badge>,
              ...shown.map((field) => row.values[field.name] ?? ''),
              row.interpreted ? (
                <span className="read-as">
                  {row.interpreted.order_datetime ? (
                    <ImportTime value={row.interpreted.order_datetime} />
                  ) : (
                    'No date'
                  )}
                  <small>
                    Qty {row.interpreted.quantity ?? '?'} · Price{' '}
                    {row.interpreted.unit_price ?? '?'}
                  </small>
                </span>
              ) : (
                'Not interpreted'
              ),
              row.issues.length
                ? row.issues.map((issue) => fieldLabel(issue.field) + ': ' + issue.code).join(', ')
                : 'None',
            ])}
          />
        </div>
      )}
    </div>
  )
}

export function ConfirmedMappingCard({
  mapping,
  title = 'Confirmed column mapping',
}: {
  mapping: ConfirmedMapping
  title?: string
}) {
  const convention = returnConventions.find((c) => c.value === mapping.return_convention)
  const rows: [string, string][] = standardFields.flatMap(({ name, label }): [string, string][] => {
    const column = mapping.fields[name]
    if (column !== undefined) return [[label, column]]
    if (name === 'product_code' && mapping.product_code_from_name)
      return [[label, 'Taken from the product name']]
    if (mapping.not_supplied.includes(name)) return [[label, 'Not in this file']]
    return []
  })
  return (
    <Card
      title={title}
      icon={ShieldCheck}
      action={<Reference label="mapping digest" value={mapping.digest} />}
    >
      <div className="padded stack">
        <p>
          {mapping.source.name} · version {number(mapping.version)} · confirmed by{' '}
          {mapping.confirmed_by.username} <ImportTime value={mapping.confirmed_at} />
        </p>
        <div className="import-table">
          <Table headers={['DataXAi field', 'Column in the file']} rows={rows} />
        </div>
        <dl className="details">
          <dt>Sales channel</dt>
          <dd>{channelLabel(mapping.source.sales_channel)}</dd>
          <dt>Returns</dt>
          <dd>{convention?.label ?? mapping.return_convention}</dd>
          <dt>Unit price</dt>
          <dd>The selling price of one unit</dd>
          <dt>Currency, time zone and dates</dt>
          <dd>
            {mapping.currency} · {mapping.timezone} ·{' '}
            {mapping.date_order === 'DMY' ? 'day/month/year' : mapping.date_order}
          </dd>
          {mapping.selected_sheets && (
            <>
              <dt>Worksheets</dt>
              <dd>{mapping.selected_sheets.join(', ')}</dd>
            </>
          )}
          <dt>Columns in the file</dt>
          <dd>{number(mapping.header.length)}, others are not imported</dd>
        </dl>
      </div>
    </Card>
  )
}

export function ImportMapping({
  api,
  submission,
  onConfirmed,
  onCancel,
}: {
  api: SubmissionApi
  submission: SubmissionResponse
  onConfirmed: () => void
  onCancel?: () => void
}) {
  const excel = submission.source_kind === 'EXCEL'
  const facts = profileFacts[submission.profile]
  const [inspection, setInspection] = useState<InspectionJob | null>(null)
  const [preview, setPreview] = useState<PreviewJob | null>(null)
  const [sheets, setSheets] = useState<string[]>([])
  const [choices, setChoices] = useState<Choices>({})
  const [error, setError] = useState('')
  const [loadError, setLoadError] = useState('')
  const [busy, setBusy] = useState(false)
  const [reload, setReload] = useState(0)
  const [previewPoll, setPreviewPoll] = useState(0)
  const [convention, setConvention] = useState<ReturnConvention | ''>('')
  const [priceConfirmed, setPriceConfirmed] = useState(false)
  const [headingConfirmed, setHeadingConfirmed] = useState(false)
  const [factsConfirmed, setFactsConfirmed] = useState(false)
  const sending = useRef(false)

  // Read the header check (polling while the worker runs it) and any earlier preview.
  useEffect(() => {
    let active = true
    let timer: number | undefined
    const started = Date.now()
    setLoadError('')
    async function load() {
      try {
        const job = await api.getInspection(submission.id)
        if (!active) return
        setInspection(job)
        if (job.state === 'QUEUED' || job.state === 'RUNNING') {
          timer = window.setTimeout(() => void load(), pollDelay(started))
          return
        }
        if (job.state !== 'SUCCEEDED' || !job.result) return
        const usable = job.result.sheets.filter((sheet) => sheet.usable)
        let earlier: PreviewJob | null = null
        try {
          earlier = await api.getPreview(submission.id)
        } catch (cause) {
          if (!(cause instanceof ApiError && cause.status === 404)) throw cause
        }
        if (!active) return
        const first = usable[0]
        const chosenSheets = earlier?.sheet_names ?? (excel && first?.name ? [first.name] : [])
        setSheets(chosenSheets)
        setPreview(earlier)
        setChoices(earlier ? fromPreview(earlier) : first ? suggested(first) : {})
        if (earlier && (earlier.state === 'QUEUED' || earlier.state === 'RUNNING'))
          setPreviewPoll((n) => n + 1)
      } catch (cause) {
        if (active) setLoadError(message(cause, 'The file check is unavailable.'))
      }
    }
    void load()
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [api, submission.id, excel, reload])

  // Follow a preview the worker is still producing.
  useEffect(() => {
    if (!previewPoll) return
    let active = true
    let timer: number | undefined
    const started = Date.now()
    async function poll() {
      try {
        const job = await api.getPreview(submission.id)
        if (!active) return
        setPreview(job)
        if (job.state === 'QUEUED' || job.state === 'RUNNING')
          timer = window.setTimeout(() => void poll(), pollDelay(started))
      } catch (cause) {
        if (active) setError(message(cause, 'The preview is unavailable.'))
      }
    }
    timer = window.setTimeout(() => void poll(), 1000)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [api, submission.id, previewPoll])

  const usableSheets = useMemo(
    () => inspection?.result?.sheets.filter((sheet) => sheet.usable) ?? [],
    [inspection],
  )
  const activeSheet = excel
    ? usableSheets.find((sheet) => sheet.name === sheets[0])
    : usableSheets[0]
  const columns = namedColumns(activeSheet)
  const draft = draftOf(choices, excel ? sheets : null)
  const previewCurrent = sameDraft(preview, draft)
  const previewRunning = preview?.state === 'QUEUED' || preview?.state === 'RUNNING'
  const result = previewCurrent && preview?.state === 'SUCCEEDED' ? preview.result : null
  const prefixC = (result?.order_id_prefix_c_rows ?? 0) > 0
  const confirmBlock = !result
    ? 'Preview the file with this mapping first.'
    : result.interpretation_failed
      ? 'The preview could not be read. Change the mapping and preview again.'
      : result.customer_id_phone_like
        ? 'Customer ID cannot be a phone number column.'
        : !headingConfirmed
          ? 'Confirm that the first row holds the column names.'
          : !priceConfirmed
            ? 'Confirm that the unit price is the selling price of one unit.'
            : !convention
              ? 'Choose how the file marks returns.'
              : prefixC && convention !== 'INVOICE_PREFIX_C'
                ? 'Some order numbers start with C. Choose that convention or correct the file.'
                : convention === 'STATUS_COLUMN' && !choices.order_status
                  ? 'Map the Order status column to use it for returns.'
                  : !factsConfirmed
                    ? 'Confirm the currency, time zone and date order.'
                    : ''

  function choose(field: StandardField, value: string) {
    setChoices((current) => ({ ...current, [field]: value }))
    setError('')
  }

  function changeSheets(name: string, on: boolean) {
    const next = on ? [...sheets, name] : sheets.filter((sheet) => sheet !== name)
    // Keep file order so the request matches what the Seller sees.
    const ordered = usableSheets.map((sheet) => sheet.name!).filter((n) => next.includes(n))
    const firstBefore = sheets[0]
    setSheets(ordered)
    setError('')
    if (ordered[0] && ordered[0] !== firstBefore) {
      const sheet = usableSheets.find((s) => s.name === ordered[0])
      if (sheet && namedColumns(sheet).join('\n') !== columns.join('\n'))
        setChoices(suggested(sheet))
    }
  }

  async function requestPreview() {
    if (typeof draft === 'string' || sending.current) return
    sending.current = true
    setBusy(true)
    setError('')
    try {
      const job = await api.requestPreview(submission.id, draft)
      setPreview(job)
      setPreviewPoll((n) => n + 1)
    } catch (cause) {
      setError(message(cause, 'The preview request is unavailable.'))
    } finally {
      sending.current = false
      setBusy(false)
    }
  }

  async function confirm() {
    if (!preview || !facts || confirmBlock || !convention || sending.current) return
    sending.current = true
    setBusy(true)
    setError('')
    try {
      await api.confirmMapping(submission.id, {
        preview_id: preview.id,
        mapping_digest: preview.mapping_digest,
        heading_row: 1,
        unit_price_is_selling_price: true,
        return_convention: convention,
        ...facts,
      })
      onConfirmed()
    } catch (cause) {
      setError(message(cause, 'The confirmation is unavailable.'))
      if (cause instanceof ApiError && cause.code === 'preview_outdated') setReload((n) => n + 1)
    } finally {
      sending.current = false
      setBusy(false)
    }
  }

  if (loadError)
    return (
      <div className="stack">
        <Notice error>{loadError}</Notice>
        <div>
          <button className="btn secondary" onClick={() => setReload((n) => n + 1)}>
            <RefreshCw size={15} />
            Try again
          </button>
        </div>
      </div>
    )
  if (!inspection || inspection.state === 'QUEUED' || inspection.state === 'RUNNING')
    return (
      <Card title="Reading the column names" icon={Columns3}>
        <div className="padded">
          <Busy>The worker is reading the first row of the file</Busy>
        </div>
      </Card>
    )
  if (inspection.state === 'FAILED' || !inspection.result)
    return (
      <Notice error>
        {inspection.failure?.message ?? 'The file could not be read.'} Upload a corrected file.
      </Notice>
    )
  if (!usableSheets.length)
    return (
      <Notice error>The file has no column names to map. Upload a file with a heading row.</Notice>
    )

  const matching = activeSheet?.matching_sources ?? []
  return (
    <div className="stack import-mapping">
      <Card title="Match the columns" icon={Columns3}>
        <div className="padded stack">
          <p>
            Tell DataXAi which column of your file holds each piece of sales data. Suggestions are
            filled in from the column names. Nothing is imported until you confirm.
          </p>
          {activeSheet?.matches_latest_version && (
            <div className="soft-note" role="status">
              The columns match the layout already confirmed for {submission.import_source?.name}.
              Confirming the same choices reuses that version.
            </div>
          )}
          {!!matching.length && !activeSheet?.matches_latest_version && (
            <div className="soft-note" role="status">
              The columns match the layout of {matching.map((s) => s.name).join(', ')}. Check that
              you chose the right import source.
            </div>
          )}
          {excel && (
            <fieldset className="sheet-options" disabled={busy || previewRunning}>
              <legend>Worksheets to import</legend>
              {inspection.result.sheets.map((sheet) => (
                <label key={sheet.name}>
                  <input
                    type="checkbox"
                    disabled={!sheet.usable}
                    checked={sheets.includes(sheet.name!)}
                    onChange={(event) => changeSheets(sheet.name!, event.target.checked)}
                  />
                  {sheet.name} · {number(sheet.column_count)} columns
                  {!sheet.usable && ' · cannot be read'}
                </label>
              ))}
              <small>Selected worksheets must have the same columns in the same order.</small>
            </fieldset>
          )}
          <table className="mapping-fields">
            <thead>
              <tr>
                <th scope="col">DataXAi field</th>
                <th scope="col">Column in your file</th>
              </tr>
            </thead>
            <tbody>
              {standardFields.map((field) => (
                <FieldChoice
                  key={field.name}
                  field={field}
                  columns={columns}
                  value={choices[field.name] ?? ''}
                  disabled={busy || previewRunning}
                  onChange={(value) => choose(field.name, value)}
                />
              ))}
            </tbody>
          </table>
          <p className="muted">
            Columns you do not choose, such as names, phone numbers and addresses, are not imported.
          </p>
          {typeof draft === 'string' && <p className="muted">{draft}</p>}
          <div className="action-row">
            <button
              className="btn primary"
              disabled={
                typeof draft === 'string' || busy || previewRunning || (excel && !sheets.length)
              }
              onClick={requestPreview}
            >
              <Eye size={15} />
              {previewRunning ? 'Preparing preview…' : previewCurrent ? 'Preview again' : 'Preview'}
            </button>
            {onCancel && (
              <button className="btn secondary" disabled={busy} onClick={onCancel}>
                Keep the confirmed mapping
              </button>
            )}
          </div>
        </div>
      </Card>
      {preview && (
        <Card
          title="Preview"
          icon={Eye}
          action={<span className="muted">Mapping {shortReference(preview.mapping_digest)}</span>}
        >
          <div className="padded stack">
            {!previewCurrent && (
              <div className="soft-note" role="status">
                This preview used different choices. Preview again before confirming.
              </div>
            )}
            {previewRunning ? (
              <Busy>The worker is reading the first rows through this mapping</Busy>
            ) : preview.state === 'FAILED' ? (
              <Notice error>{preview.failure?.message ?? 'The preview failed.'}</Notice>
            ) : (
              <PreviewResult preview={preview} />
            )}
          </div>
        </Card>
      )}
      {result && (
        <Card title="Confirm the mapping" icon={FileCheck2}>
          <div className="padded stack form-layout">
            <label className="check">
              <input
                type="checkbox"
                checked={headingConfirmed}
                onChange={(event) => setHeadingConfirmed(event.target.checked)}
              />
              The first row of the file holds the column names.
            </label>
            <label className="check">
              <input
                type="checkbox"
                checked={priceConfirmed}
                onChange={(event) => setPriceConfirmed(event.target.checked)}
              />
              The {choices.unit_price ? '“' + choices.unit_price + '”' : 'unit price'} column is the
              selling price of one unit, not a line total or a cost.
            </label>
            <label className="field">
              <span>How does the file mark returns?</span>
              <select
                value={convention}
                onChange={(event) => setConvention(event.target.value as ReturnConvention | '')}
              >
                <option value="">Choose…</option>
                {returnConventions.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
            {convention === 'STATUS_COLUMN' && (
              <p className="soft-note">
                Validation treats a line as a return when its status is one of:{' '}
                {returnStatusWords.join(', ')}. Capital letters and spaces around the word do not
                matter. Any other status is read as a sale.
              </p>
            )}
            {facts ? (
              <label className="check">
                <input
                  type="checkbox"
                  checked={factsConfirmed}
                  onChange={(event) => setFactsConfirmed(event.target.checked)}
                />
                Prices are in Pakistani rupees ({facts.currency}), times are Pakistan time, and
                dates are written day/month/year.
              </label>
            ) : (
              <Notice error>This import source's profile cannot be confirmed here.</Notice>
            )}
            {confirmBlock && <p className="muted">{confirmBlock}</p>}
            <div className="action-row">
              <button
                className="btn primary"
                disabled={!!confirmBlock || busy || !facts}
                onClick={confirm}
              >
                <ShieldCheck size={15} />
                {busy ? 'Confirming…' : 'Confirm mapping'}
              </button>
            </div>
          </div>
        </Card>
      )}
      {error && <Notice error>{error}</Notice>}
    </div>
  )
}
