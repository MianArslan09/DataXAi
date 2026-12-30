# Import mapping contract

**Status (2026-12-25): Stage 1, step S1.1 is IMPLEMENTED, TESTED, LOCALLY VERIFIED and POSTGRES VERIFIED on Windows. At the owner's request, Claude ran the focused run (171 passed, 1 allowed skip), the full suite (2,775 passed, 43 allowed skips, 0 failures, 0 errors), the skip checker and the Django checks on 2026-12-25. Linux CI is NOT VERIFIED. FORMALLY OWNER ACCEPTED on 2026-12-25.** This document grows with each step.

**Status of step S1.2 (2026-12-25): IMPLEMENTED, TESTED, LOCALLY VERIFIED and POSTGRES VERIFIED on Windows; the owner's full suite gave 2,878 passed, 43 allowed skips, 0 failures. FORMALLY OWNER ACCEPTED on 2026-12-25. Not live in the Docker worker (that needs the migration and the worker rebuild in S1.3). Linux CI is NOT VERIFIED.** See §10. Step S1.3 (screens) is not built yet.

**Status of step S1.3 (2026-12-26): IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED and DOCKER VERIFIED on Windows. The owner's full suite gave 2,925 passed, 43 allowed skips, 0 failures; the browser suite 88 passed; a live run in the Docker worker sealed a mapped file. FORMALLY OWNER ACCEPTED on 2026-12-26.** See §11. Linux CI is NOT VERIFIED.

**Status of step S1.5 (2026-12-26): IMPLEMENTED and TESTED by Claude's quick checks; POSTGRES NOT VERIFIED; FORMALLY OWNER ACCEPTED on 2026-12-26.** Validation now follows the declared return convention under `rules-v1.2`. See [`validation-rules-v1.2-design.md`](validation-rules-v1.2-design.md).

**Status of step S1.6 (2026-12-27): IMPLEMENTED and TESTED by Claude's quick checks (§12); POSTGRES NOT VERIFIED; not live. FORMALLY OWNER ACCEPTED on 2026-12-29.** It adds the sales channel, removes customer IDs from previews and makes the layout an explicit choice.

**Status on 2026-12-30: S1.1, S1.2, S1.3, S1.5 and S1.6 are merged through PR #35, passed Linux CI with PostgreSQL, and are live on the owner's computer.** The three UCI layouts were imported live with the same result (§12.7). S1.4 is DEFERRED until a real shop file needs it. This replaces the "not live" and "POSTGRES NOT VERIFIED" notes above.

## 1. Why this exists

Every shop names its columns differently. A Pakistani POS export may say `Bill No`, `Qty` and `Rate`, where DataXAi expects `Invoice`, `Quantity` and `Price`. Before this work, DataXAi refused any file without its eight exact column names.

With a **column mapping**, the shop tells DataXAi once what each column means. A person confirms it. DataXAi saves it, locks it to the import and reuses it for the next file with the same layout. Only the column names change on the way in. The values stay exactly as the shop wrote them.

## 2. DataXAi Standard Sales Format, version 1

One row is one line of an order. The same product may appear twice in one order.

| Field | Need | Staged column | Why we have it |
| --- | --- | --- | --- |
| `order_id` | Required | `Invoice` | Groups an order; helps find repeats |
| `order_datetime` | Required | `InvoiceDate` | Weekly sales; customer history |
| `product_code` | Code or name | `StockCode` | Product demand |
| `product_name` | Code or name | `Description` | Readable name; product matching |
| `quantity` | Required | `Quantity` | Demand and spend; negative is a return |
| `unit_price` | Required | `Price` | Spend; the selling price for one unit |
| `customer_id` | Optional, must be declared | `Customer ID` | Customer value; blank means guest |
| `unit` | Optional | `unit` | Piece, suit or metre |
| `order_status` | Optional | `order_status` | Completed, returned or cancelled |
| `discount` | Optional | `discount` | Kept as received; not used in calculations yet |
| `city` | Optional | `city` | Demand by area |
| `payment_method` | Optional | `payment_method` | COD or prepaid |

Staging keeps the eight internal column names (`Invoice` … `Country`) so that every later step works unchanged. The Standard Format names are what people see. `Country` is not a Standard Format field: a mapped file always stages it blank. City never goes into `Country`.

A blank cell never stops an import. Validation reports it later.

## 3. The mapping

The mapping is a small, frozen object, `ColumnMapping` in `apps/etl/column_mapping.py` (contract `column-mapping-v1`). It holds:

| Part | Meaning |
| --- | --- |
| `header` | The file's exact column names, in order, as confirmed. |
| `fields` | Which shop column supplies each mapped Standard Format field. |
| `not_supplied` | Fields the shop declares it does not have: `customer_id`, `product_code` or `product_name`. |
| `product_code_from_name` | "Use the name as the code", for a shop with product names only. |
| `version` | The mapping record's version number. A confirmed version is never edited; a change makes a new version (S1.2). |
| `digest` | SHA-256 of the canonical JSON of everything above except `version`. Equal content always gives an equal digest. |

### 3.1 Rules checked when a mapping is built

| Rule | Refusal `reason` |
| --- | --- |
| `order_id`, `order_datetime`, `quantity` and `unit_price` must each be mapped. | `field_required` |
| At least one of `product_code` and `product_name` must be mapped. | `field_required` |
| `customer_id`, `product_code` and `product_name` must each be mapped, declared not supplied, or (product code only) taken from the name. | `declaration_missing` |
| Only those three fields can be declared not supplied, and a field cannot be both mapped and declared. | `declaration_invalid` |
| "Use the name as the code" needs the name mapped and the code neither mapped nor declared. | `declaration_invalid` |
| Two shop columns cannot supply one field. | `field_repeated` |
| One shop column cannot supply two fields. (Copying the name into the code uses the declaration above, not a second mapping.) | `column_reused` |
| A mapped column must be in the confirmed header. | `column_not_in_header` |
| Only Standard Format fields can be named. | `field_unknown` |
| The header has 1 to 512 columns, each with a non-blank name of at most 255 characters and no NUL character. | `header_invalid` |
| No two columns share a name. | `header_repeated` |
| The mapping's JSON is at most 12,000 characters, so the whole parser recipe fits the 16,384-character database limit. | `too_large` |
| The version is a whole number from 1 to 2,147,483,647. | `version_invalid` |

There is no rule that computes a unit price from a line total. If a shop has only a line total, `unit_price` cannot be mapped and the import is refused. DataXAi never divides.

### 3.2 What applying a mapping does

Applying a mapping only renames, selects and rearranges columns:

- Each staged column is taken **by position** from the shop column the mapping names. An unmapped shop column can never reach a staged column, even one called `Price`.
- Unmapped shop columns are not staged. They stay only in the retained original file, and their names stay in the mapping's `header`.
- Declared fields and `Country` are staged blank, using the reader's own blank value.
- With "use the name as the code", `StockCode` is a copy of `Description`.
- Columns come in this order: the eight internal columns, then the mapped optional fields in the table order above.
- No value is changed, trimmed, rounded, guessed or dropped, and no row is added or removed.

## 4. How mapped files are read

The original file is captured once as an unchanged snapshot (Volume 4.5.3b). Renaming happens **while reading that snapshot**, so the proof runs straight from the shop's own file to the staged rows. No converted copy of the file is made.

**Header.** The file's header must equal the confirmed `header` exactly: the same names, spelling, spaces and order. An added, removed, renamed or moved column is refused with reason `header_changed`, naming the first differing column position. The layout must then be confirmed again. For CSV the check uses the raw header bytes, before pandas renames repeated names. For XLSX every selected worksheet must have the confirmed header.

**CSV cells are read as text.** Mapped CSV files use `dtype=str, keep_default_na=False, na_values=[""]`. Only an empty cell is blank. `00123` stays `00123`, `NA` stays `NA`, `Rs. 1,250` stays `Rs. 1,250` and spaces are kept. A mapped CSV can only be read through `open_snapshot_csv`, the path with the raw header check. Unmapped CSV files keep pandas' default reading, unchanged.

**XLSX cells keep their native types**, exactly as for unmapped files. Each batch is built as before and then mapped.

Because values are untouched, today's interpretation limits still apply after mapping. For example, a CSV price `Rs. 1,250` cannot be read as a price, and `04/03/2025 14:05` is not a supported date format. Mapping does not fix values. Those rows are reported, not repaired.

## 5. The parser recipe and locking

Every file import stores a **parser recipe** in its binding (`IngestionCompletionProof.parser_recipe`). The binding digest covers it, and the database refuses any later change.

- **Unmapped files** keep `file-parser-v1` byte for byte. Existing receipts, row keys and validation results stay valid.
- **Mapped files** use `file-parser-v2`: the v1 members, the text-cell options for CSV, and `mapping`, `mapping_digest` and `mapping_version`.

Example for an invented POS export with no customer codes:

```json
{
  "contract": "file-parser-v2",
  "delimiter": ",",
  "dtype": "str",
  "encoding": "utf-8",
  "engine": "pandas-c-text",
  "header": "infer",
  "keep_default_na": false,
  "mapping": {
    "contract": "column-mapping-v1",
    "fields": {
      "order_datetime": "Bill Date",
      "order_id": "Bill No",
      "product_code": "Item Code",
      "product_name": "Item",
      "quantity": "Qty",
      "unit_price": "Rate"
    },
    "header": ["Bill No", "Bill Date", "Item Code", "Item", "Qty", "Rate", "Amount", "Mobile"],
    "not_supplied": ["customer_id"],
    "product_code_from_name": false
  },
  "mapping_digest": "fa6f2af3ab77bcee5fd033d3a6b2586fcd29b46e57ab2bf6f8767a512a467daf",
  "mapping_version": 1,
  "na_values": [""],
  "numpy": "2.5.3",
  "pandas": "2.3.3",
  "python": "3.12.10"
}
```

Here `Amount` (a line total) and `Mobile` (a phone number) are not imported.

**A retry uses the mapping it was bound with.** Completion, sealing and receipt checks rebuild the mapping from the stored recipe, never from the newest version, and refuse any recipe that does not rebuild to the same bytes. Binding the same import again with a different mapping, or with none, is refused as a conflicting binding.

`CsvScope` and `ExcelScope` in `apps/etl/ingestion_completion.py` take the mapping as an optional last field, `mapping=None`.

## 6. Privacy

- Error messages and ETL logs name DataXAi fields, counts and column positions only. They never contain a cell value or a shop column name. In a file without a heading row the "column names" would be a real sale.
- A mapping's printed form shows only its version, column count and the start of its digest.
- Unmapped columns such as phone numbers, names and addresses are never staged.
- The shop's column names are stored in the parser recipe, because the recipe is the proof of what was confirmed.

## 7. What does not change

`CANONICAL_COLUMNS`, the `SourceBatch` contract, SER-v1, the 4.3.1 `AliasMapper`, `row-key-v1`, `interpretation-v2`, the validation hand-off contract C8, `rules-v1.1`, `proof_version` 1 and the database schema. No migration is added. Row keys still use only the eight internal columns, so optional fields never change a row key. Later volumes can read the optional columns by row position through `load_source_batch`, as C8 already allows. PostgreSQL sources keep the requirement that the table already uses the internal names.

## 8. Not covered yet

| Item | Step |
| --- | --- |
| Saving mappings, preview, suggestions, confirmation and the API | S1.2, built (§10) |
| The `pk-retail` profile for uploads and validation | S1.2, built (§10.6) |
| Refusing an order number that starts with `C` for a shop that does not use the `C` convention | S1.2 worker check built (§10.5); S1.5 for validation |
| Screens, order-sheet template and live run | S1.3, built (§11) |
| Title rows above the header, and separate date and time columns | S1.4 (only if needed) |
| The shop's declared return convention in validation (`rules-v1.2`) | S1.5, built ([design](validation-rules-v1.2-design.md)) |

## 9. Tests

| File | Covers | Status |
| --- | --- | --- |
| `apps/etl/tests/test_column_mapping.py` | Three invented layouts give the same rows, row keys and totals in CSV and in XLSX; unmapped files equal values recorded before the change; values staged exactly; no leaking; every refusal; several sheets; changed headers; the locked recipe; extra fields; privacy | TESTED on Windows, 2026-12-24 and again in the full suite on 2026-12-25 |
| `apps/etl/tests/test_column_mapping_postgres.py` | Mapped CSV and XLSX bind, complete, seal and are recognised again; the binding locks the mapping; an interrupted import resumes with its own mapping; nothing personal is stored or logged | POSTGRES VERIFIED on Windows, 2026-12-25 (5 of 5 passed, run by Claude at the owner's request) |

The values recorded before the change were taken with the code at `main` `a7413cc`. The record is kept outside the repository in `D:\DataXAi-Archive\import-mapping-s1.1\`.

## 10. Saving, preview and confirmation (step S1.2)

Added on 2026-12-25. The ETL contracts in §1 to §7 are unchanged. S1.2 adds one migration, `submissions/0002_import_mapping`, in the submissions app; no ETL model or migration changes.

### 10.1 The flow

1. The **Seller** creates an import source once per shop layout: a name, CSV or Excel, and the `pk-retail` profile.
2. The Seller uploads a file for that source. The upload queues an **inspection** job. The worker reads only the header (or each worksheet's header) and stores it. The web process never opens the file.
3. The Seller sees the header with suggestions, picks a column for each field, and asks for a **preview**. The worker reads the first 20 rows through that draft mapping and interprets them with the profile, exactly as an import would.
4. The Seller **confirms** the latest preview and states the facts below. This creates a mapping version, or reuses an equal one.
5. The **Manager** approves by starting processing. The start request must carry the confirmed mapping's digest. The worker then reads the file through that version (`file-parser-v2`).

The Admin reads everything and changes nothing. A Seller sees only their own submissions, as in Volume 10a.

### 10.2 Records

| Record | Holds |
| --- | --- |
| `ImportSource` | Name (unique, ignoring case), file type, profile, who created it |
| `SubmissionJob` | One inspection per sourced submission, and any number of previews. State QUEUED, RUNNING, SUCCEEDED or FAILED, with the worker's token, like an execution. A preview job stores its draft mapping and digest |
| `MappingVersion` | The confirmed mapping content and digest, the version number, the stated facts, the preview it was confirmed from and who confirmed it. It can never be changed; the database refuses a heading row other than 1 or an unconfirmed unit price |
| `Submission` | Now also its import source, its confirmed mapping version and the chosen worksheets |
| `Execution` | Now also the mapping version the Manager approved |

### 10.3 What the Seller must confirm

| Fact | Rule |
| --- | --- |
| Preview | The latest preview of this submission, finished successfully, with the same digest |
| Heading row | Must be row 1. Title rows above the header are S1.4 |
| Unit price | `unit_price_is_selling_price` must be true. A line total is never divided |
| Return convention | `NEGATIVE_QUANTITY`, `INVOICE_PREFIX_C`, `NO_RETURNS`, or `STATUS_COLUMN` with `order_status` mapped. Recorded now; validation uses it from S1.5 |
| Currency, time zone, date order | Must equal the profile: `PKR`, `Asia/Karachi`, `DMY` for `pk-retail` |
| Customer ID | Refused if its column name looks like a phone column, or if any preview value looks like a Pakistani mobile number |

A version is reused when the source already has one with the same digest and the same facts. Otherwise a new version gets the next number. Confirming again before processing starts replaces the submission's mapping. Once processing has started, the mapping cannot change.

### 10.4 Suggestions

Suggestions come from a short list of common labels (for example `Bill No`, `Qty`, `Rate`, `SKU`). They only fill in the form. `Amount`, `Total`, `Value` and `Cost` are never suggested as the unit price. A phone-like label is never suggested as the customer ID. When two columns suggest the same field, neither is suggested. The inspection also says whether the header equals the source's latest confirmed version, and which other sources have exactly this header.

### 10.5 Order numbers starting with `C`

The interpretation marks an order number that starts with `C` as a cancellation. For a shop that has not declared `INVOICE_PREFIX_C`, that would be wrong. The preview counts such rows and confirmation refuses them. Before the first binding, the worker counts them in the whole file and stops with `order_id_prefix_c` if there are any. Only a count is logged, never a value.

### 10.6 The `pk-retail` profile

`pk-retail` version 1: `DMY`, `Asia/Karachi`, `PKR`, with the non-product list `DELIVERY` and `COD-FEE`. It is added to the processing profiles and to the validation registries; no existing entry changed. Only `pk-retail` takes a mapping. `pk-presentation` stays the canonical demo profile.

### 10.7 Privacy

- Inspection results hold the file's column names. Preview results hold at most 20 rows of mapped columns only. Unmapped columns, such as phone numbers, are never read into a preview.
- A preview's sample rows are removed when the Manager starts processing. Counts, flags and the digest stay. Previews of submissions that are never processed keep their rows (limit below).
- Errors and logs name only Standard Format fields, positions and counts.

### 10.8 Endpoints

The endpoints, permissions and error codes are listed in [`backend-api-integration.md`](backend-api-integration.md#import-mapping-endpoints--s12-2026-12-25).

### 10.9 Limits of S1.2

- Not live yet: the Docker worker image does not have this code. The migration is not applied to the owner's database. Both are S1.3 steps that need the owner's approval.
- The 20 preview rows are a sample. A problem in later rows shows only when the file is processed. The `C` check is the only whole-file check before binding.
- A Seller can still choose a column holding names as `customer_id`; only phone numbers are caught.
- Preview rows of a submission that is never started stay until the submission is removed.
- A worksheet title row, or a separate date and time column, is not supported yet (S1.4).

### 10.10 Tests

| File | Covers | Status |
| --- | --- | --- |
| `apps/etl/tests/test_import_preview.py` | Header inspection for CSV and XLSX, including empty and unusable sheets; preview values, interpretation and issues; nothing unmapped read; the whole-file `C` count | TESTED on Windows, 2026-12-25 |
| `apps/submissions/tests/test_import_mapping.py` | Import sources, upload with a source, inspection, preview, every confirmation refusal, version reuse, R-B permissions, the Manager's digest, preview row removal, worker scope, failure codes, sweep, Celery and polling dispatch, the `C` check | TESTED on Windows (SQLite), 2026-12-25 |
| `apps/submissions/tests/test_import_mapping_postgres.py` | A confirmed mapping processed end to end by the real worker with `file-parser-v2`; a canonical file still `file-parser-v1`; database rules | POSTGRES VERIFIED on Windows, 2026-12-25 |

## 11. Screens, order sheet and live run (step S1.3)

Built on 2026-12-25 and 2026-12-26; FORMALLY OWNER ACCEPTED on 2026-12-26.

### 11.1 Screens

- **Upload.** A "File layout" choice: the DataXAi presentation template (no mapping, as before) or one of the shop's import sources of the same file type. The Seller can add a layout there. A mapped upload sends `import_source` and no `profile`.
- **Mapping (Seller).** The page waits for the header check, then lists the twelve Standard Format fields with a column choice each, filled in from the suggestions. Product code may come from the product name; product code, product name and customer ID may be declared not in the file; optional fields default to not imported. Excel files choose worksheets. The preview shows counts, up to 20 rows of mapped fields, how each value was read and each row's issues; an UNRESOLVED row shows "Not interpreted". Customer IDs are never shown. Confirmation needs the heading row, the unit price as the selling price of one unit, the return convention and the profile's currency, time zone and date order. Any change after a preview blocks confirmation until a new preview.
- **Manager.** While the mapping is missing the page says so and offers no start. Once confirmed, it shows the mapping (fields, facts, version, digest), and Start sends that digest.
- After confirmation the Seller can reopen the mapping or keep it.

### 11.2 Order sheet

`frontend/public/templates/dataxai-order-sheet.csv` and `.xlsx` hold only a heading row: Order No, Date Time, Item Code, Item Name, Qty, Rate, Customer ID, Unit, Status, Discount, City, Payment Method. Every column is a known suggestion, so all twelve fields are matched for a shop that uses it. It still needs an import source; it is not the presentation template. No cell below the heading is formatted, because the Excel reader would read formatted empty rows as rows. `scripts/make_order_sheet_template.py` writes both files.

### 11.3 Live run (2026-12-26)

An invented CSV with columns Bill No, Bill Date, Item, Qty, Rate, Amount and Mobile, 10 rows, was uploaded with an import source, matched, previewed and confirmed by the Seller and started by the Manager in the Docker worker. The receipt: 10 received, 10 staged, 9 SAFE, 1 UNRESOLVED (a date without a time). Amount and Mobile were not imported. An upload made without choosing the layout failed with `missing_columns`, as a template upload should.

### 11.4 Limits of S1.3

- The preview API still sends customer ID values; only the screen hides them. A backend change needs the owner's decision. (Changed by S1.6, §12.2.)
- The template is the default layout, which is easy to miss once a shop has layouts. (Changed by S1.6, §12.3.)
- A second file of the same layout is filled in from the suggestions, not from the earlier confirmed mapping. Confirming the same choices reuses the version.
- Linux CI and an independent review are NOT VERIFIED.

### 11.5 Tests

| File | Covers | Status |
| --- | --- | --- |
| `frontend/tests/import-mapping.spec.ts` | Layout choice and upload, matching, preview, confirmation, stale preview, `C` order numbers, Manager start with the digest, hidden customer IDs, reopening a mapping | TESTED (Playwright, fixture responses), 2026-12-26 |
| `apps/submissions/tests/test_order_sheet_template.py` | Every Standard Format field suggested from the order sheet; the workbook holds only the heading row | TESTED on Windows, 2026-12-25 |

## 12. Closing the format (step S1.6)

Built on 2026-12-27 to close Stage 1; FORMALLY OWNER ACCEPTED on 2026-12-29. It changes no ETL contract, reader, mapping digest or validation rule.

### 12.1 Sales channel

Each import source records where its sales were made: `POS`, `WHATSAPP`, `INSTAGRAM` or `OTHER`. The Seller must choose it when adding a layout; it is never guessed from the file. It belongs to the source, not to a row, so no value is added to the shop's data. The submission, the import source and the confirmed mapping all show it, so a later step can compare channels. It cannot be changed; a shop that chose wrongly adds a new layout.

A source created before this step has no channel. The API returns `null` and the screens say "Not stated". Migration `submissions/0003_sales_channel` adds the column and a database rule for the allowed values.

### 12.2 Customer IDs in previews

The worker still checks the preview's customer IDs for phone numbers, then drops them before saving the preview. The API also drops them from previews saved earlier. The mapping still names the column that holds the customer. The imported rows are unchanged.

### 12.3 Layout choice

The upload screen no longer preselects the presentation template. The upload button stays off until the Seller chooses the template or a shop layout. Choosing a file of the other type clears a layout that cannot take it.

### 12.4 Three layouts from UCI sales

`scripts/make_uci_shop_layouts.py` writes the first 316 rows (27 orders) of the public UCI Online Retail II workbook as three files: a POS export (Excel), WhatsApp orders (CSV) and Instagram orders (CSV). The sales are real public data. **The layouts are simulated:** the column names, statuses, handles and phone number are invented. On 2026-12-27 each file gave 316 rows, 316 SAFE, with the same orders, dates, products, quantities, prices and customers in all three, and the same units and value as the workbook. The invented phone number, handle and list price were not imported.

UCI prices are pounds, but `pk-retail` reads every price as PKR. Use these files to test importing only, never for forecasting. Keep them outside the repository. The full UCI ingestion keeps its own profile.

UCI marks a return with an order number starting with `C`, so confirm `INVOICE_PREFIX_C` for these files. The returns start after the first 20 rows, so the preview does not show them.

### 12.5 Limits that stay open

No real shop file has been tested. None of these is built:

| Limit | Today | Proposed |
| --- | --- | --- |
| Title rows above the header; separate date and time columns (S1.4) | Not supported | When a real shop file needs them |
| Reusing the last confirmed mapping for the next file | The form starts from the suggestions again | A small later improvement; the inspection already reports when the header matches |
| A returned status with a positive quantity | R06 flags the row without a hold; the quantity stays positive | Volume 6 must repair or hold it, or the return would count as a sale |
| Quantities such as 2.5 metres | UNRESOLVED; quantities are whole numbers from reading to the warehouse | Its own design, when a shop sells by the metre |
| Prices such as `Rs. 1,250`, times such as `10:00 AM`, text dates without a time | UNRESOLVED | Consider as Volume 6 repairs; never invent a time |
| Direct Instagram or WhatsApp connection | The order sheet | Future work |

### 12.6 Tests

| File | Covers | Status |
| --- | --- | --- |
| `apps/submissions/tests/test_import_mapping.py` | The channel is required, checked and shown; an older source reads as not stated; customer IDs are neither stored in a preview nor sent, including from an older preview | TESTED on Windows (SQLite), 2026-12-27 |
| `frontend/tests/import-mapping.spec.ts` | A layout needs a channel; no upload before a layout is chosen; a file of the other type clears the choice | TESTED (Playwright, fixture responses), 2026-12-27 |

### 12.7 Live run, 2026-12-30

The three files from §12.4 were imported through the website and the Docker worker. The Seller added a layout for each file, matched the columns, previewed and confirmed with `INVOICE_PREFIX_C`. The Manager started each one.

| | POS (Excel) | WhatsApp (CSV) | Instagram (CSV) |
| --- | --- | --- | --- |
| Fields suggested correctly | 7 of 7 | 4 of 8 | 4 of 8 |
| Preview | 20 of 20 SAFE | 20 of 20 SAFE | 20 of 20 SAFE |
| Rows received, staged and SAFE | 316 | 316 | 316 |
| UNRESOLVED | 0 | 0 | 0 |

The stored rows of the three imports match line by line: order, product code and name, quantity, price, customer and date. Prices were compared as numbers; one price of 130 is held as `1.3E+2` in the Excel import. No phone number, handle, note, list price or other unselected column was stored. The previews held no customer IDs, and their sample rows were removed when processing started. Validation was not run on these three imports.
