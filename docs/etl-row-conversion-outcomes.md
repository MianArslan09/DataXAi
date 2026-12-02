# Gate 4: Row-Level Conversion Outcomes — Requirements and Design

Author: M Arslan Ahmad
Volume 4.9, Gate 4 (plan v2 §7, decision D9). Draft 5, 2026-12-02.
Status: **ACCEPTED by the owner on 2026-12-03.** Draft 5 was approved on 2026-12-02 and implemented as written; the fixes from two Codex reviews are in §11. Status labels: IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED. Linux CI has not run yet. Every design decision is fixed here. If implementation finds a fact that contradicts this document, the work stops and the deviation is reported for a decision; nothing is changed silently. Implementation notes are in §11.

**Revision history:**
- Draft 2 added a second cross-check of every caller and consumer.
- Draft 3 applies the owner's review:
  - protect historical runs before activation (D19);
  - separate a bad source cell from an internal array failure (D20);
  - prove a three-fault row survives persistence and retry (test 12);
  - verify every saved outcome of both full files against the manifest (D21, §8).

  It also corrects wording on the shared execution point, on staging, on retry versus receipt recheck, and on the Gate 3 sequence.
- Draft 4 applies the owner's second review:
  - the unused-version check runs once per database, at first activation; later runs use the activation record (D19);
  - a staging baseline is captured before the first interpretation, so R12 is proven from the start (test 19).
- Draft 5 applies the owner's third review: the shared service itself verifies activation whenever it selects the new behaviour, so a direct caller cannot bypass the owner tools (D19, D23, test 20).

## 1. What Gate 4 is for

### 1.1 The problem today

When the ETL interprets a staged batch, `DateNormalizer.apply` runs the `TypeConverter` over every row (`apps/etl/transforms/date_normalizer.py`). If any single value cannot be converted, for example a price written as `"Rs. 1,250"` or a quantity written as `"two"`, the converter raises `TypeConversionError`. The attempt then fails with `TYPE_CONVERSION_ERROR` (`pipeline_runs.run_staged_batch`), and **that batch produces no row outcomes at all**.

The original rows are not lost: they stay exactly as received in staging (SER-v1). But none of them gets an interpretation result, good rows included. Live sequential ingestion stops at that batch (`ingestion_runs.py`). A bound file ingestion raises "Bound execution did not successfully interpret the staged batch" (`ingestion_completion.py`), so the ingestion can never reach `COMPLETE`.

A single bad cell therefore blocks interpretation of its whole batch of up to 50,000 rows, and blocks completion of the whole upload. Real shop exports are full of cells like that.

### 1.2 What changes

Under a new transformation version, an unreadable value marks **only its own row** as `UNRESOLVED`, with a fixed reason code naming the field and the problem. Every other row in the batch gets its normal outcome, and the ingestion completes. The raw value is still preserved exactly in staging (SER-v1), so Volume 5 can report it to the user later (FR-12).

### 1.3 Value to the project

| Before Gate 4 | After Gate 4 |
| --- | --- |
| The full demo file's first batch gets no outcomes, and the upload cannot complete | The demo file completes: 73,432 rows, of which 569 are unresolved and 72,863 are interpreted (predicted; §8) |
| The user learns only that "the batch failed" | Each bad row carries its field and a reason code, for example `unit_price` / `PRICE_UNPARSEABLE` |
| Volume 5 would have nothing to validate for a dirty file | Volume 5 receives every row, with the bad ones clearly marked, and can produce FR-12 findings |
| The thesis's core promise, handling messy SME data, is not demonstrable | The presentation shows a dirty Pakistani file going through end to end |

Gate 4 is what turns "the pipeline works on clean UCI data" into "the pipeline works on the messy files real shops send". Without it, Volumes 5–7 (validation, healing, anomaly detection) have no dirty data to work on.

## 2. Requirements

Each requirement is testable. "New version" means a transformation version listed in the row-conversion registry (D1). "Legacy version" means every other version.

| ID | Requirement |
| --- | --- |
| R1 | Under a new version, a value the converter cannot convert marks its own row `UNRESOLVED`. Other rows in the batch are unaffected. |
| R2 | Each such problem is recorded as `(field, code)`, with a code from the fixed list in §4. One row can carry several problems, plus a date problem. |
| R3 | The stored evidence never contains the raw value, and row-level conversion never logs it. Raw values exist only in SER-v1 staging. |
| R4 | Problems that are not about one source value keep failing the batch as today: missing or duplicate columns, unsupported sources, a conversion error without a reason code, and an array failure that no single value explains (D20). |
| R5 | Under a legacy version, behaviour is byte-for-byte unchanged: the same exceptions and messages, the same `TYPE_CONVERSION_ERROR` failure, the same stored evidence (`date-outcome-v1`), and the same replay and verification. |
| R6 | Row accounting stays exact: every staged position has exactly one saved outcome, `SAFE` or `UNRESOLVED`; `SAFE + UNRESOLVED = staged rows = stored results`; duplicate index labels are handled by position. |
| R7 | Retrying an attempt reproduces and verifies the identical row ledger and creates nothing new. Tampered stored evidence is rejected. Rechecking a sealed receipt verifies its binding and counts without opening the source (D22). |
| R8 | Bound ingestion under a new version reaches `COMPLETE` for a dirty CSV and a dirty XLSX, and its sealed receipt counts match the stored outcomes. |
| R9 | No validation, repair, business rule, model change or migration is added. ETL records that a value could not be read; it does not judge the value. |
| R10 | A new version changes only **how failures are handled**. A value that converts successfully under a legacy version converts to exactly the same result under a new version (D15). |
| R11 | A version name is activated in a database once, only after a read-only check shows that no stored attempt and no completion proof in that database already uses it. Later runs use the activation record and are not blocked by records the activated version itself created. The shared ETL service refuses the new behaviour in any database without a matching activation record, and for any attempt or binding older than the activation, so no caller, direct or through a tool, can reinterpret a historical run under the new rules (D19, D23). |
| R12 | The original SER-v1 staged records and their fingerprints are unchanged by interpretation and by retry, compared with a baseline captured right after staging and before the first interpretation. |

## 3. Design decisions

Each decision names the choice, the reason, and the alternatives rejected.

**D1. How the new behaviour is switched on: an explicit version registry.**
A constant in `apps/etl/transforms/date_contract.py`:

```python
ROW_CONVERSION_VERSIONS = frozenset({"interpretation-v2"})
```

The behaviour applies when the attempt's `transformation_version` is in this set. The first new version is proposed as `interpretation-v2`.

- *Why:* `transformation_version` already exists to name an interpretation behaviour. It is stored on every attempt and bound into every completion proof, so the choice is recorded and replayable. Exact matching avoids matching by pattern.
- *Rejected:* adding a flag to the attempt configuration (it would change the configuration schema and hash, and every stored attempt's validation); matching by name pattern (too easy to trigger by mistake).
- *Limit of a code search:* no code, test or script in the repository uses `interpretation-v2`. That does not prove the name is unused, because callers supply version names freely and any database could already hold it. D19 adds the real check.

**D2. The converter gets a second method; the existing one is untouched.**
`TypeConverter.convert(batch)` stays exactly as it is (R5). A new method, `TypeConverter.convert_rows(batch)`, returns the typed batch plus a tuple of `ConversionIssue`s. It catches a `TypeConversionError` only when the error carries a reason code; the failed cell becomes a null and the issue is recorded by **position**, not index label. An error without a code still propagates (R4).

- *Why:* the accepted converter keeps its exact contract, and both behaviours share the same per-value functions, so their rules can never drift apart.
- *Rejected:* a mode flag inside `convert` (the risk of changing legacy behaviour); a second copy of the conversion rules (drift).

**D3. Reason codes are attached at the source, not parsed from messages.**
`TypeConversionError` gets an optional keyword argument `issue_code`, stored on the exception. Its message text is unchanged. Each value-level raise site in `type_converter.py` passes its code (§4).

- *Why:* parsing English messages is fragile. The message stays identical, so legacy logs, the profiler and existing tests are unaffected.
- *Naming:* the class already has an attribute `code = "type_conversion_error"`, which `error_handling.py` uses to classify failures. The new attribute is deliberately named `issue_code` so the two can never collide.

**D4. The date step merges both kinds of problem.**
`DateNormalizer(profile, *, row_conversion=False)`. With `row_conversion=True`, it calls `convert_rows` instead of `convert`. A row is `UNRESOLVED` if it has a date issue, a conversion issue, or both. Unresolved rows keep their original alias-mapped values in `unresolved_batch`, exactly as date-unresolved rows do today. Safe rows are typed and enriched as today.

`DateInterpretationResult` gets a new last field, `conversion_issues: tuple[ConversionIssue, ...] = ()`. Existing constructions keep working, because the field has a default. The accounting check becomes:
- `issues` (date issues) are sorted by position, unique, and lie within the unresolved positions;
- `conversion_issues` are sorted by position and then canonical column order, with at most one per `(position, column)`, and lie within the unresolved positions;
- the union of the two position sets equals the unresolved positions exactly.

For a legacy result, `conversion_issues` is empty and the check reduces exactly to today's rule.

**D5. Date evidence stays truthful.**
A row whose date is fine but whose price is unreadable keeps its real date status, `UTC_NORMALIZED` or `TIMEZONE_UNKNOWN`, with no date issue code. Only the outcome becomes `UNRESOLVED`. Readers can therefore tell exactly why a row is unresolved, and the loading holds stack correctly (an unreadable price under an unknown time zone gets both holds).

**D6. New evidence schema, `interpretation-outcome-v2`, used only by new versions.**

```json
{
  "schema": "interpretation-outcome-v2",
  "timezone_status": "UTC_NORMALIZED",
  "timezone_origin": "source_profile",
  "issue_code": null,
  "conversion_issues": [{"field": "unit_price", "code": "PRICE_UNPARSEABLE"}]
}
```

- `conversion_issues` is always present, and empty for a clean row. Entries are ordered by the canonical column order (`TARGET_COLUMNS`), with at most one entry per field. JSON arrays keep their order in PostgreSQL, so exact comparison is reliable.
- `field` uses the canonical column names. In Python the attribute is `ConversionIssue.column`, matching `DateIssue.column`; in stored JSON it is `field`, matching the Gate 3 finding format.
- The outcome is `UNRESOLVED` exactly when `issue_code` is set or `conversion_issues` is non-empty.
- Legacy versions keep writing and verifying `date-outcome-v1` only. Each version accepts only its own schema, so v1 evidence under `interpretation-v2` is rejected, and the reverse too.
- *Rejected:* adding `conversion_issues` to v1 evidence (it would break exact verification of every stored v1 ledger).

**D7. Storage and models are unchanged.**
`interpretation_evidence` is a `JSONField` with no database constraint (`models.py`), so no migration is needed. `result_payload` stays SQL NULL. The completion reconciliation SQL (`ingestion_completion._RECONCILE`) counts `SAFE` and `UNRESOLVED` from the stored outcomes and matches attempts by the bound version and configuration hash; it never reads the evidence. It needs no change.

**D8. One shared execution point chooses the behaviour.**
`pipeline_runs.run_staged_batch` is the function that builds `DateNormalizer` and interprets a staged batch. `stage_and_run_batch` only stages the input and then delegates to it. Live runs, staged-range continuation and bound completion all reach `run_staged_batch`.

It builds `DateNormalizer(profile, row_conversion=attempt.transformation_version in ROW_CONVERSION_VERSIONS)`, so every path follows the attempt's version automatically. The existing `except TypeConversionError` branch stays. Under a legacy version it behaves as today. Under a new version it is reached only by a failure that no single source value explains (R4), and it fails the batch the same way. Before selecting the new behaviour, `run_staged_batch` runs the activation guard (D23).

**D9. The demo file is proven end to end with an owner-run script.**
A new script, `scripts/run_presentation_ingestion.py`, binds a demo CSV or XLSX under the activated version and the `pk-presentation` profile, runs `complete_bound_ingestion` to completion, verifies the saved outcomes row by row (D21), and writes a JSON report outside the repository.

- **Safety guards**, reusing those of the accepted UCI harness (`scripts/verify_bound_completion.py` and `_database_guard`):
  - the target database must be named `dataxai_completion_*` and match the expected host and port;
  - the main, source and template databases are refused;
  - an explicit write flag is required;
  - `ETL_SNAPSHOT_ROOT` must be set;
  - nothing is provisioned, migrated or deleted.
- **Version check:** the shared service enforces activation itself (D23). The script also checks the activation record before any write, only to fail early with a clear message; it never runs the first-activation check, so its own earlier runs cannot block it.
- **Input checks before any write:** the script compares the SHA-256 of the data file and of the answer key with the digests recorded in the dataset's summary, and refuses a mismatch before creating anything. The binding then also declares the expected SHA-256, batch count and row count.
- **Excel:** all sheets are read (`ExcelScope` with no sheet list), giving one batch per sheet.
- **Profile:** the script's date profile must equal the one written in `docs/etl-source-profiles.md`; a test checks this.
- *Why:* the PostgreSQL tests prove the logic on small, controlled batches. Only a full run proves the actual presentation file completes with every outcome where it belongs, and the presentation needs that.

**D10. Out-of-scope items stay unchanged.**
- The profiler and its message-based reason counting stay unchanged (Gate 2 is accepted).
- Urdu-digit quantities are not a fault: the converter already parses them correctly (recorded in the spec). This corrects plan v2 §7.1, which listed them as unparseable.
- No header mapping; no change to existing versions, including `uci-dates-v1` and `bound-uci-v1`.

**D11. Reason codes are checked against their fields.**
Each code may appear only with the fields listed for it in §4, and `invoice_date` may never appear in `conversion_issues`: date problems are always date issues. Both building and verifying the ledger enforce this, so stored evidence such as `quantity` / `PRICE_UNPARSEABLE` is rejected as tampered.

**D12. An activated version keeps its meaning permanently.**
A version, once activated in `ROW_CONVERSION_VERSIONS`, is never removed or renamed. Removing it would make every stored ledger of that version fail verification. A test pins the registry's contents, so a removal fails CI. Any future change to row-level behaviour gets a new version name, never an edit to an existing one.

**D13. Three version labels, three different meanings.**
These are separate and must not be confused:
- **the transformation version** (`interpretation-v2`): chosen per attempt; selects the behaviour;
- **the configuration schema** (`interpretation-config-v1`): unchanged, because the date profile format does not change;
- **the evidence schema** (`interpretation-outcome-v2`): the stored row-evidence format.

The registry and the configuration stay independent, so the attempt configuration hash is unaffected.

**D14. Upgrading already-staged data is not part of Gate 4.**
- **Bound ingestions:** the version is fixed in the completion proof. Re-running a bound ingestion under another version is not supported; a dirty file is ingested fresh under the new version.
- **Unbound ingestions:** the existing staged-range continuation (`resume_staged_range`, Volume 4.5.3a) accepts any version and a new execution key. Attempt identity is `(batch, attempt_key)`, and a key that already exists with a different version is refused (`register_attempt`). Re-interpreting an unbound batch that failed under a legacy version, using the new version and a new key, should therefore already be possible with today's code. It would create a second attempt beside the failed one, overwriting nothing. Test 14 confirms this; if it does not hold, that is reported before anything changes.
- Gate 4 neither blocks nor promotes the unbound path. Volume 5 reads only sealed `COMPLETE` bound ingestions (Gate 3 C1), so mixed attempts on an unbound ingestion cannot reach validation.

**D15. Conversion rules are not tightened.**
The accepted converter is lenient in some ways, because Python's `Decimal` accepts:
- surrounding spaces (`" 1250 "` → 1250);
- underscores (`"1_000"` → 1000);
- exponents (`"1e3"` → 1000);
- Unicode digits (`"۱۲"` → 12).

It also accepts a Python `True` as the quantity 1 but rejects a NumPy boolean as an unsupported type. `interpretation-v2` keeps exactly these rules (R10). Making them stricter would change the meaning of clean values between versions, and it is a data-quality judgement, which belongs to Volume 5. These cases are recorded here as known behaviour for Volume 5.

**D16. The accepted loading rules get a small amendment.**
`docs/etl-loading-policies.md` (accepted with Gate 2) gets a short addition in the implementation step, approved with Gate 4:
- `HELD_TYPE_UNRESOLVED` is identified by a non-empty `conversion_issues` in `interpretation-outcome-v2` evidence;
- a row can carry both a date hold and a type hold;
- legacy ingestions with type faults never complete, so they never produce rows to hold.

The traceability row for FR-12 in `docs/requirements-traceability.md` is updated at acceptance.

**D17. Consumers that assume "every unresolved row has a date issue".**
Three owner scripts assume this:
- `scripts/verify_staging_real_data.py`;
- `scripts/verify_dates_real_data.py`;
- `scripts/profile_staging_components.py`.

All three use legacy mode only, so they stay correct and unchanged. Any future consumer of new-version results must read both `issues` and `conversion_issues`. Gate 3 states this for Volume 5.

**D18. Only one row-level conversion pass per batch.**
`convert_rows` runs once over the bridge frame, the same single pass as today, so speed and memory are unchanged apart from recording issues. The demo file's 569 issues are negligible next to 73,432 rows.

**D19. Historical runs are protected: first activation once, then ordinary use.**
Two separate operations, so that legitimate records created by the activated version never look like collisions.

**First activation, once per database.** The owner runs `scripts/check_version_unused.py` with `--activate` against one database.
- It reads, without writing, both places a version name is stored:
  - `TransformationAttempt.transformation_version`;
  - `IngestionCompletionProof.transformation_version`.
- It reports only, for each, whether the proposed name occurs.
- **If either contains the name:** activation stops for that database. A fresh name is chosen (for example `interpretation-v2b`) and must pass the same check. The registry entry may change only before the version has been activated in any database.
- **If both are clear:** the script writes an **activation record**, a small JSON file in `ETL_ACTIVATION_DIR` (outside the repository; see below), and the owner keeps a copy with the gate evidence. It holds:
  - the database name, host and port;
  - the version name;
  - the activation time, taken from the same application clock Django uses for `registered_at` and `bound_at`;
  - the zero match counts;
  - the tool version.

  It never writes to the database.
- **Which databases:** every database where the new behaviour will run, such as the owner's main application database and the `dataxai_completion_*` database used for the end-to-end runs. CI and test databases are created empty for each run and are activated inside the test itself.

**Ordinary use, every later run.** No tool repeats the unused check. Instead the **activation guard** (D23), inside the shared service, applies two rules every time the new behaviour is selected:
1. The database must have an activation record whose database, host, port and version match it.
2. The attempt being run must have been registered no earlier than the activation time. If the batch belongs to a bound ingestion, its proof must also have been bound no earlier than that.

Records created after activation are the version's own and are accepted, so a CSV run followed by an XLSX run in the same database both proceed. A record older than the activation time can only be historical, for example from a database restored from an older backup, so the run stops.

**Where the activation record lives:**
- in the directory named by a new setting, `ETL_ACTIVATION_DIR`, outside the repository, as one small JSON file per database and version;
- the setting is empty by default, so the new behaviour is refused everywhere until the owner activates it;
- no database table is added.

**Safety net and remaining trust:**
- If the activation guard were ever bypassed, an old attempt that already has v1 results would still fail loudly on replay, because its v1 evidence is rejected under the new schema rule (D6). An old attempt with no results is the case the guard exists for.
- The activation record is a file, so anyone able to edit `ETL_ACTIVATION_DIR` could fake one. It is protected like `.env`: owner-controlled, outside the repository.
- D12 still applies: once a name is activated anywhere, its meaning never changes.

**D20. A bad source cell is not an internal array failure.**
After the per-value conversion, the converter builds a typed array for the quantity and date columns (`_build_array`). Today, when that construction fails, the converter retries each value on its own:
- if one value reproduces the failure, the error names that row;
- if no single value does, the error says the failure has no individual failing row.

Gate 4 keeps that distinction explicit:

- **Attributable to one source value** (the quantity column only): the converter records a controlled issue, `QUANTITY_NOT_REPRESENTABLE`, for the field `quantity` at that row's **staged position**, sets the cell to null, and continues with the other rows. A position is used, not the pandas index label, because labels can repeat.
- **No individual value explains it:** the batch fails, as today (R4).
- **The normalized date bridge:** the date column the date step hands to the converter is already typed by the date step. A failure constructing it is an internal fault and stays fatal.
- **Legacy versions:** unchanged; every `_build_array` failure raises exactly as today.

No known source value triggers the attributable path today. The per-value rules reject everything an Int64 array would reject; a probe of booleans, NumPy integers, Decimals and range limits found none. The path is defensive, and its tests inject the failure deliberately.

**D21. The full files are verified row by row, not only by totals.**
After the end-to-end run, the presentation script (D9) compares what PostgreSQL actually saved with the demo manifest:

- **Expected issues:** each manifest event of a type-fault code (`QTY_UNPARSEABLE`, `QTY_FRACTIONAL`, `PRICE_UNPARSEABLE`) or a date-fault code (`DATE_INVALID`, `DATE_ORDER_CONFLICT`, `DATE_ONLY`, `DATE_UNSUPPORTED`) gives one expected `(staged row, field, code)`:
  - `QTY_UNPARSEABLE` → `quantity` / `QUANTITY_UNPARSEABLE`;
  - `QTY_FRACTIONAL` → `quantity` / `QUANTITY_FRACTIONAL`;
  - `PRICE_UNPARSEABLE` → `unit_price` / `PRICE_UNPARSEABLE`;
  - each date fault → the date issue code the spec lists for it (`INVALID_CALENDAR_DATE`, `DATE_ORDER_CONFLICT`, `DATE_ONLY`, `UNSUPPORTED_DATE_FORMAT`).
- **The staged layout is checked first:** the batches actually staged must be exactly the expected list of (batch number, source name, rows): for CSV one stream split every 50,000 rows; for XLSX, each sheet in workbook order with a new batch at every sheet. The row mapping below relies on this.
- **Locating the staged row, per layout:**
  - **CSV:** batch = `data_row // 50,000`, position = `data_row % 50,000`.
  - **XLSX:** the Excel adapter starts a new batch at each sheet. With *i* = `sheet_row − 2`, batch = the batches of all earlier sheets + `i // 50,000`, and position = `i % 50,000`. The sheets, their order and their row counts come from the dataset summary, and are checked against the batches actually staged.
- **What is compared:** the saved outcome and evidence of every staged row. Evidence must first pass the same strict `interpretation-outcome-v2` check the service applies; malformed evidence can never match an expected outcome. A row expected to carry issues must be `UNRESOLVED` with exactly the expected date issue and conversion issues. Every other row must be `SAFE`, with an empty `conversion_issues` and no date issue.
- **What counts as failure:** a missing, extra or misplaced issue fails the verification, even when the overall totals match. So does a wrong field or code, a wrong outcome, or a row without exactly one saved outcome.
- **The report states two separate verdicts:**
  1. whether the sealed receipt totals matched;
  2. whether row-by-row verification passed.

  It lists the first mismatches, capped at a fixed number. It holds counts and staged positions only, never raw values or customer identifiers.

**D22. Retrying an attempt is not rechecking a receipt.**
These are different operations, and both are tested:
- **Retrying an attempt** (`run_staged_batch` with the same attempt key on a `SUCCEEDED` attempt): the batch is reinterpreted, and the result is compared with the saved row ledger and evidence, row by row. Nothing new is written.
- **Rechecking a sealed receipt** (`complete_bound_ingestion` on a `COMPLETE` ingestion): the binding, coverage and counts are verified, without opening the source or reinterpreting any row.

The presentation script does both. Before and after the attempt retries, it reads each staged batch's stored content hash (its SER-v1 fingerprint) and requires them to be unchanged. That shows the **retry** preserved staging. On the full files, staging and the first interpretation happen together inside `complete_bound_ingestion`, so the script cannot capture a baseline between them. The proof that the **first interpretation** also preserved staging is test 19, which captures a baseline right after staging (R12).

**D23. The shared service enforces activation.**
`run_staged_batch` is the single point that selects the new behaviour (D8), so the guard lives there:

- **Before registration** (no database write yet), and in `stage_and_run_batch` before it stages anything: if the requested version is in `ROW_CONVERSION_VERSIONS`, the service reads the current database's identity from PostgreSQL itself (`current_database()`, `inet_server_port()`, plus the configured host) and requires a matching activation record. If there is none, it raises `AttemptRegistrationError` and **writes nothing**: no attempt, no claim, no run.
- **After registration or lookup, before claiming or interpreting:** it requires the attempt's `registered_at` and, for a bound ingestion, the proof's `bound_at`, to be no earlier than the activation time. Otherwise it raises `AttemptIntegrityError` and stops before any claim, interpretation or result. A previously registered, never-processed historical attempt is therefore left exactly as it was.
- **Retries of a successful new-version attempt** pass through the same guard before reinterpreting.
- **The lower-level file-upload API is guarded too:**
  - `bind_file_ingestion` checks activation before it captures a snapshot or writes a binding;
  - `complete_bound_ingestion`, for an open ingestion, checks activation and that the binding is no older than the activation, before staging any batch.
- **The ledger writer is guarded too.** `complete_attempt` is the one function that writes or re-verifies an outcome ledger. Before it reads or writes any result, it checks activation and the age of the attempt and its binding itself, whoever calls it.
- **Rechecking a sealed receipt** (`complete_bound_ingestion` on a `COMPLETE` ingestion) interprets nothing, so it needs no guard.
- **Legacy versions** never touch the guard, so their behaviour is unchanged (R5).
- Both errors are existing exception types, already classified by `error_handling.py`; no new exception class is needed.
- *Rejected:* a database table for activation (a model change, ruled out by R9); checking only in the owner tools (a direct caller could bypass them).

## 4. Reason codes

`ConversionIssueCode`, a `StrEnum` in `apps/etl/transforms/date_contract.py`. There is one code per raise site that a single value can trigger. Each code except `QUANTITY_NOT_REPRESENTABLE` was checked against the live converter on 2026-12-02 by feeding it the example values.

| Code | Allowed field(s) | Raised when (today's reason text) and checked example |
| --- | --- | --- |
| `QUANTITY_UNPARSEABLE` | quantity | "cannot parse as numeric quantity": `two` |
| `QUANTITY_FRACTIONAL` | quantity | "fractional quantity cannot be represented as integer without rounding": `2.5` |
| `QUANTITY_OUT_OF_RANGE` | quantity | "quantity is outside the nullable Int64 range": `1e400` |
| `QUANTITY_NON_FINITE` | quantity | "non-finite value cannot represent a quantity": `Infinity`, the text `NaN` |
| `QUANTITY_NOT_REPRESENTABLE` | quantity | "cannot construct Int64 array", reproduced on that single value (D20); no known source value triggers it today |
| `PRICE_UNPARSEABLE` | unit_price | "cannot parse as Decimal": `Rs. 1,250`, `1.250,00` |
| `PRICE_NON_FINITE` | unit_price | "non-finite float/Decimal cannot represent a price": `Infinity`, the text `sNaN` |
| `PRICE_TOO_MANY_DECIMALS` | unit_price | "more than 4 decimal places and would require rounding": `1.23456` |
| `PRICE_TOO_LARGE` | unit_price | "exceeds max_digits=12 with decimal_places=4": `123456789` |
| `IDENTIFIER_NON_INTEGRAL` | invoice_no, stock_code, external_customer_id | "non-integral float cannot be unambiguously converted to string ID": `1.5` |
| `IDENTIFIER_NON_FINITE` | invoice_no, stock_code, external_customer_id | "non-finite float cannot be converted to string ID": `inf` |
| `SIGNALING_NAN` | every field except invoice_date | "signaling NaN cannot be converted": `Decimal("sNaN")` objects only |
| `UNSUPPORTED_VALUE_TYPE` | quantity, unit_price | "unsupported type … for quantity / unit_price": `b"x"`, a NumPy boolean |

These stay batch failures, by design:
- The `invoice_date` raise sites, including construction of the date bridge array. The date step hands the converter an already-typed date column, so these mean an internal fault.
- A quantity array failure that no single value reproduces (D20).

Two notes on CSV input:
- A CSV cell containing the text `NaN` is read by pandas as an empty cell before conversion, so it is a null, not a fault. Only Excel text or a database value reaches the converter as the string `NaN`.
- A null quantity or price is `SAFE` today and stays `SAFE`. Whether a missing value is acceptable is a Volume 5 rule.

The plan's single `PRICE_PRECISION_EXCEEDED` is split into `PRICE_TOO_MANY_DECIMALS` and `PRICE_TOO_LARGE`, because Volume 5 needs to tell "too precise" from "too big".

## 5. Files

**Changed:**

| File | Change |
| --- | --- |
| `apps/etl/exceptions.py` | `TypeConversionError` accepts and stores `issue_code` (default `None`); message and `code` unchanged |
| `apps/etl/transforms/type_converter.py` | Each value-level raise passes its code; new `convert_rows` method, including the D20 rule |
| `apps/etl/transforms/date_contract.py` | `ConversionIssueCode`, the code-to-field table, `ConversionIssue`, `ROW_CONVERSION_VERSIONS`; `conversion_issues` field and accounting rule on `DateInterpretationResult` |
| `apps/etl/transforms/date_normalizer.py` | `row_conversion` option; merge of date and conversion issues |
| `apps/etl/transforms/__init__.py` | Export the new names |
| `apps/etl/transformation_attempts.py` | Version-aware ledger building and verification: v1 for legacy versions, v2 with the code-to-field check for new versions; the read-only first-activation query and the activation guard (D19, D23) |
| `apps/etl/pipeline_runs.py` | `run_staged_batch` runs the activation guard and chooses `row_conversion` from the attempt's version (D8, D23) |
| `apps/etl/ingestion_completion.py` | `bind_file_ingestion` and `complete_bound_ingestion` run the activation guard before any write (D23) |
| `config/settings/base.py` | New setting `ETL_ACTIVATION_DIR` (empty by default) |
| `.env.example` | Document `ETL_ACTIVATION_DIR` |
| `docs/etl-loading-policies.md` | The D16 amendment |

**New:**
- `docs/etl-row-conversion-outcomes.md` (this document).
- `scripts/check_version_unused.py`: owner-run D19 first activation; read-only against the database, and it writes only the activation record into `ETL_ACTIVATION_DIR`.
- `scripts/run_presentation_ingestion.py` (D9, D21, D22).
- Tests:
  - `apps/etl/tests/test_row_conversion_outcomes.py`, database-free;
  - `apps/etl/tests/test_row_conversion_postgres.py`, PostgreSQL, run in CI;
  - `apps/etl/tests/test_run_presentation_ingestion.py`, the script's guards, its manifest-to-staged-row mapping, and its profile matching the register.

**Unchanged on purpose:** models and migrations, `staging*.py`, `serialization.py`, `ingestion_runs.py`, `attempt_config.py`, `error_handling.py`, the profiler, the generator, the three owner scripts in D17, and every existing test file.

**Updated at acceptance:** `docs/requirements-traceability.md` (FR-12 row), `docs/PROJECT_STATE.md`, `AGENTS.md`.

## 6. Test plan

These tests are part of the future implementation. None was run for this revision.

### 6.1 Database-free (Claude runs)

1. Every code in §4 is raised by its example value, through `convert_rows`, with the right field and position. Every legacy `convert` call still raises with the identical message, and the error's `code` is still `type_conversion_error`.
2. A mixed batch splits correctly:
   - clean rows are `SAFE`;
   - a bad price alone, a bad quantity alone, a bad date alone, and a bad date plus a bad price are each `UNRESOLVED` with the right issues;
   - unresolved rows keep their original values;
   - safe rows are identical to what legacy mode produces for the same clean rows (R10).
3. Duplicate index labels, a non-default index, an empty batch and an all-bad batch all keep exact positional accounting.
4. A legacy-mode `DateNormalizer` on the same dirty batch raises exactly as today.
5. Tamper checks on the accounting rule are rejected:
   - a conversion issue outside the unresolved set;
   - a row that is unresolved with no issue;
   - a duplicate `(position, column)`;
   - `invoice_date` as a conversion field;
   - a code on a field it does not allow.
6. The registry still contains its activated versions (D12).
7. The demo sample fixture under `pk-presentation` in row mode gives exactly the manifest's unresolved rows. The one unparseable price becomes `unit_price` / `PRICE_UNPARSEABLE`.
8. The lenient parses in D15 give the same results in both modes.
9. **D20 array failures**, with the failure injected deliberately:
   - an injected failure reproducible on one quantity value records `quantity` / `QUANTITY_NOT_REPRESENTABLE` at that row's staged position, and the other rows continue;
   - repeated pandas index labels around the failing row show the issue attaches to the correct **position**, not to the first row sharing its label;
   - an injected failure that no single value reproduces fails the batch;
   - an injected failure building the date bridge fails the batch;
   - legacy mode raises exactly as today in all of these cases.
10. **D19 first activation and D23 activation guard**, against an in-memory model double:
    - first activation: the name in a stored attempt is a collision, the name in a completion proof is a collision, and an unused name passes and produces an activation record;
    - activation guard: a missing activation record, or one for a different database, host, port or version, is refused;
    - activation guard: records created after the activation time are accepted, and a record created before it is refused;
    - neither check performs a database write.
11. **D21 mapping:** a hand-built small manifest maps to the right batch and position for a CSV and for a two-sheet XLSX, including the first row of the second sheet. The comparison reports a missing, an extra and a misplaced issue separately, even when totals match.

### 6.2 PostgreSQL (owner runs; also in CI)

Tests that use the new version run in a disposable test database that a fixture activates first (D19, D23), except where a test checks the unactivated case.

12. **Three faults on one row.** A batch holds a clean row and one row with an invalid date, an unreadable quantity and an unreadable price. Under the new version:
    - the bad row has exactly one `UNRESOLVED` result, whose evidence holds its date issue code and both conversion issues, `quantity` then `unit_price`, in canonical order;
    - the clean row has exactly one `SAFE` result;
    - retrying the same attempt verifies the identical persisted evidence and identical counts, and creates no duplicate record.

    The demo manifest places each fault on a different row, so the full-file runs cannot substitute for this test.
13. A new-version attempt on a dirty batch stores the exact v2 evidence. Each of these is rejected:
    - altered v2 evidence;
    - v1 evidence under the new version;
    - v2 evidence under a legacy version;
    - a code stored on the wrong field.
14. In an activated database, a staged-range continuation over an unbound ingestion whose batch failed under a legacy version, rerun under the new version with a new key and registered after activation, gives a second successful attempt and leaves the failed one untouched (D14).
15. A legacy-version attempt on the same dirty batch fails with `TYPE_CONVERSION_ERROR` exactly as today.
16. Bound ingestion of a dirty CSV and a dirty XLSX under the new version:
    - reaches `COMPLETE`, with receipt counts equal to the stored outcomes;
    - rechecking the sealed receipt is read-only;
    - each staged batch's content hash is unchanged after an attempt retry (R12, D22).
17. **D19 on a real database:**
    - a seeded historical attempt using the proposed name blocks first activation;
    - a seeded historical completion proof using it blocks first activation;
    - in a clean database, first activation passes; then a bound CSV ingestion under the version completes, and a bound XLSX ingestion that follows in the **same** database passes the activation guard and completes too;
    - a record backdated before the activation time makes the activation guard refuse.
18. Existing historical compatibility tests pass, or are skipped only for their known reasons. `makemigrations --check` reports no changes.
19. **Staging baseline (R12).** A focused test stages a dirty batch and immediately captures a baseline: every stored SER-v1 record of the batch, the batch header, and its stored content hash (fingerprint). It then:
    - interprets the batch under the new version, and compares records, header and hash with the baseline;
    - retries the same attempt, and compares them with the baseline again.

    Both checkpoints must equal the original baseline exactly. The same is checked under a legacy version, where the first interpretation fails with `TYPE_CONVERSION_ERROR`, so staging is unchanged by a failed attempt too.
20. **Direct call on an unactivated database (D23).** In a database with no activation record, a staged batch already has an attempt registered earlier under the new version's name and never processed. A **direct** call to `run_staged_batch` for that attempt:
    - stops with an error before any claim, interpretation or result;
    - leaves the attempt's status, claim fields and timestamps exactly as they were, with no results and no pipeline run created.

    A direct call with a new attempt key in the same unactivated database also stops, and writes no attempt at all; so does `stage_and_run_batch`, before it stages anything. First activation itself is refused in this database, because the old attempt already uses the name. If an activation record is present anyway, for example after restoring a backup taken before the attempt was made, a direct call for that old attempt still stops, because it was registered before the activation time.

21. **Binding an unactivated version writes nothing (D23):** `bind_file_ingestion` is refused before any snapshot or binding is written, and first activation stays possible.
22. **Completion refuses before staging:** for an open bound ingestion, a missing activation record, or a binding older than the activation, stops `complete_bound_ingestion` before any batch is staged.
23. **Runner checks (D9, D21):** an altered data file or answer key is refused before any database query; the staged layout must match the expected batches; malformed saved evidence never matches.
24. **The ledger writer refuses a direct call (D23).** Take a running, claimed new-version attempt with a valid result and call `complete_attempt` directly, without the pipeline. It is refused on an unactivated database, and again after a later activation because the attempt is older. Each refusal leaves the attempt unchanged and saves no result. An attempt registered after activation completes through the same direct calls, which shows the refusals come from the guard.
25. **A failed binding can be retried with the same ingestion ID.** The file changes after the script's digest check, so binding refuses it. The empty ingestion left behind is reused only for the same file name and type. With the correct file back, binding and completion succeed. A bound, staged ingestion is never reused.

### 6.3 Adversarial self-review (Claude, before handing over)

- Feed every odd value I can think of: `""`, spaces, `"NaN"`, `"Infinity"`, `"1e400"`, `"-0"`, `"1_000"`, Decimal sNaN, huge integers, `numpy` types, `bool`, bytes.
- Check that a code is never assigned to the wrong field.
- Check that no raw value can reach the stored evidence, a log line or a report.
- Try to make a legacy attempt produce v2 evidence, and the reverse.
- Run the full demo CSV and XLSX through `DateNormalizer` in row mode in memory, and compare every unresolved row and its code against the manifest.

## 7. What stays out of scope

- No findings, repairs, business rules, models or migrations (R9). Turning codes into FR-12 findings is Volume 5's job.
- No change to existing transformation versions or to stored results.
- No tightening of conversion rules (D15).
- No header mapping for unfamiliar shop files (recorded as future work).
- No re-interpretation of the stored UCI rows with `Europe/London`, and no upgrade of already-bound ingestions (D14). That is Gate 3 item C6.

## 8. Acceptance evidence

**Owner prerequisites for the end-to-end runs:**
- the disposable completion database (`dataxai_completion_*`) used for the 4.5.3b UCI runs;
- `ETL_SNAPSHOT_ROOT` set in `.env`;
- the generated demo files and their manifests and summaries in `D:\DataXAi-Data\presentation`;
- `ETL_ACTIVATION_DIR` set in `.env`, and a first-activation record for the completion database, made once with `scripts/check_version_unused.py --activate` before the first run.

The script refuses to run if any of these is missing, and the shared service refuses independently if activation does not match. The CSV, XLSX and no-type-fault runs all use the same activated database, one after another.

**Predicted results of the owner's end-to-end runs.** These are derived from the demo answer key (each faulty row carries exactly one planted event); the runs confirm or refute them.

| File | Rows | Batches | `UNRESOLVED` | `SAFE` |
| --- | --- | --- | --- | --- |
| `pk_presentation_v1.csv` | 73,432 | 2 (50,000 + 23,432) | 569 (341 unreadable values + 228 date faults) | 72,863 |
| `pk_presentation_v1.xlsx` | 73,432 | 2 (24,100 + 49,332, one batch per sheet) | 569 | 72,863 |
| `pk_presentation_v1_no_type_faults.csv` | 73,432 | 2 | 228 | 73,204 |

The 28 `DATE_SLASH_DMY` rows are expected `SAFE` under the `DMY` profile. Blank invoices are expected `SAFE`, with the cancellation marker unknown: that is a loading rule (D3 of the loading policies), not an interpretation problem.

**Acceptance checklist:**
1. Claude's lint and database-free tests pass, and the adversarial review is done and reported.
2. First activation (D19) passes once on every database where the new version will run, before its first use there. The service-level activation guard (D23) passes on every later run, and test 20 shows it stops a direct call on an unactivated database.
3. The owner's Windows full suite passes, including the required PostgreSQL tests and the Gate 1 skip checker, with no migration changes.
4. The PR candidate CI passes, including the required PostgreSQL tests and the Gate 1 skip checker.
5. The three-fault-row test (test 12) passes on both runs.
6. For the full CSV and the full XLSX:
   - every staged row has exactly one saved outcome;
   - 73,432 rows, 569 `UNRESOLVED`, 72,863 `SAFE`;
   - row-by-row verification against the manifest passes, with no missing, extra or misplaced issue (D21);
   - the report states the receipt-total verdict and the row-by-row verdict separately.
7. The no-type-fault CSV gives 73,432 rows, 228 `UNRESOLVED` and 73,204 `SAFE`, with row-by-row verification passing.
8. The original SER-v1 staged records and their fingerprints are unchanged from the post-staging baseline through the first interpretation and the retry (test 19), and the full-file runs show unchanged fingerprints across their retries (D22).
9. Every blocking defect the Codex reviews find is fixed, each with a test that checks it.
10. The owner formally accepts Gate 4.

## 9. Link to Gate 3

Gate 3 starts only after Gate 4 is formally accepted, as approved in plan v2 (order 1 → 2 → 4 → 3). The contract describes the accepted behaviour, not a planned one.

Gate 3 must then record:
- **C3:** re-interpreting a row means re-running `DateNormalizer` with `row_conversion` set from the bound version, not only the profile.
- **C6:** the bound attempt named by the completion proof is the only authoritative one; extra attempts on unbound ingestions (D14) are ignored.
- **C10:**
  - under the activated new version, rows arrive `UNRESOLVED` with `conversion_issues`;
  - the raw value is read from staging;
  - consumers must read both `issues` and `conversion_issues` (D17);
  - legacy ingestions keep their old behaviour.

## 10. Cross-check log

Each complexity found in the cross-checks and the owner's review, and where it is handled:

| # | Complexity found | Handled by |
| --- | --- | --- |
| 1 | `TypeConversionError` already has a `code` attribute used by the error classifier; a new attribute named `code` would break classification | D3: named `issue_code` |
| 2 | `DateInterpretationResult` requires date issues to equal the unresolved rows exactly; conversion-only rows break that rule | D4: new accounting rule, unchanged for legacy results |
| 3 | `transformation_attempts._ledger` pairs date issues one-to-one with unresolved rows | D4, D6: version-aware ledger |
| 4 | `run_staged_batch` is the one function that builds `DateNormalizer`; live runs, staged-range continuation and bound completion all reach it, and `stage_and_run_batch` only stages and delegates | D8: mode chosen in `run_staged_batch` |
| 5 | Staged-range continuation already allows a second attempt under a different version on unbound ingestions | D14: documented, not changed; Volume 5 reads only bound ingestions |
| 6 | Bound proofs fix the version, so existing bound ingestions cannot be upgraded | D14: ingest fresh under the new version |
| 7 | Removing a registry entry would invalidate every stored ledger of that version | D12: an activated version keeps its meaning, pinned by a test |
| 8 | A code could be stored on the wrong field without anyone noticing | D11: code-to-field table enforced on write and verify |
| 9 | Three things are called "version" | D13: named and separated |
| 10 | `Decimal` accepts spaces, underscores, exponents and Unicode digits; Python and NumPy booleans differ | D15: kept identical across versions; recorded for Volume 5 |
| 11 | The accepted loading rules describe type holds only in outline | D16: amendment, approved with Gate 4 |
| 12 | Three owner scripts assume every unresolved row has a date issue | D17: legacy-only, unchanged; future consumers read both |
| 13 | A CSV `NaN` cell is a null before conversion, and a null price is `SAFE` | §4 notes: existing behaviour, Volume 5 rule |
| 14 | The end-to-end script writes to a database | D9: the accepted harness guards, the D19 check, the declared SHA-256 and counts, and a disposable `dataxai_completion_*` database only |
| 15 | The evidence list order must be stable for exact comparison | D6: canonical column order; PostgreSQL keeps JSON array order |
| 16 | Whether a migration is truly unnecessary | D7, test 18: `makemigrations --check` |
| 17 | A repository search cannot prove a version name is unused, because callers choose names and any database may already hold it | D19, R11: read-only check of attempts and proofs per database; tests 10 and 17 |
| 18 | An array-construction failure can come from one bad source cell or only from combining values | D20: one cell → controlled issue at its staged position; otherwise, and for the date bridge, the batch fails; test 9 |
| 19 | No demo row carries more than one fault, so the full-file runs cannot prove a multi-fault row survives persistence and retry | Test 12 |
| 20 | Matching totals can hide missing, extra or misplaced issues | D21: row-by-row comparison with per-layout mapping, reported separately from receipt totals |
| 21 | Retrying an attempt and rechecking a sealed receipt verify different things | D22: both tested; fingerprints compared before and after retry |
| 22 | An unused-version check repeated before every run would see the version's own earlier records (the CSV run's attempts and proof) and block the XLSX run | D19, D23: first activation once per database, then the activation guard checks against the activation time; test 17 |
| 23 | Comparing fingerprints only around a retry cannot show the first interpretation left staging unchanged | Test 19: baseline captured right after staging, compared after the first interpretation and after the retry |
| 24 | The shared service can be called directly, bypassing the owner tools; an old, never-processed attempt under the same name has no v1 results for the replay safeguard to reject | D23: the activation guard inside `run_staged_batch`, before registration and before any claim; test 20 |
| 25 | (Codex B1) `bind_file_ingestion` and `complete_bound_ingestion` could write before the activation guard in `run_staged_batch` refused | D23: both check first; tests 21, 22 |
| 26 | (Codex B2) the script created the ingestion before checking the input digest | D9: digests of the file and answer key checked before any write; test 23 |
| 27 | (Codex N1) the row mapping trusted the summary's sheets without checking the staged batches | D21: staged layout verified; test 23 |
| 28 | (Codex N2) malformed saved evidence could be normalised into a match | D21: strict v2 check before comparison; test 23 |
| 29 | (Codex second review, B1) `complete_attempt`, which writes the ledger, could be called directly without the activation guard | D23: the guard also runs inside `complete_attempt`; test 24 |
| 30 | (Codex second review, B2) a binding that failed after the script's digest check left an ingestion behind, so a retry with the same ID was refused | The script reuses only that exact empty, unbound leftover; test 25 |

## 11. Implementation notes

The implementation follows this document. The points below were settled while building and reviewing it; none changes a decision.

1. **The guard also runs in `stage_and_run_batch`, before staging.** That function stages the raw batch and then calls `run_staged_batch`. Without the extra check, a direct call on an unactivated database would stage the batch before being refused. It now refuses before writing anything (D23, test 20).
2. **Test 20's last case was worded impossibly in Draft 5.** It said first activation could succeed while an old attempt uses the name, but the D19 check refuses exactly that. The test now shows activation is refused, then simulates a record present anyway (a backup restored over an activated database) and shows the old attempt still stops.
3. **PostgreSQL tests use their own version names.** The tests in one module share one disposable database, so each test adds a unique name such as `interpretation-v2-t<random>` to the registry and activates it in its own folder. The real registry is pinned to `interpretation-v2` by a database-free test (D12).
4. **Codex Gate 4 review fixes (2026-12-03).** The review found no regression in old versions and no bypass through `stage_and_run_batch` or `run_staged_batch`. It raised two blocking and two non-blocking points, all fixed:
   - **B1:** the lower-level file-upload API had no activation check. `bind_file_ingestion` could capture a snapshot and write a binding, and `complete_bound_ingestion` could stage a batch, before `run_staged_batch` refused. Both now check first (D23, tests 21 and 22).
   - **B2:** the presentation script created the ingestion record before the input file's digest was checked, contradicting D9. It now checks the data file and answer key against the summary before any write (test 23).
   - **N1:** D21's check of the staged batches against the expected sheets, order and row counts was missing. Added, and part of the VERIFIED verdict.
   - **N2:** the row-by-row comparison tolerated malformed evidence. It now applies the service's strict v2 check first.
5. **Mode selection uses the version argument.** `run_staged_batch` selects row mode from its `transformation_version` argument, which `register_attempt` guarantees equals the stored attempt's version. Legacy versions construct `DateNormalizer(profile)` exactly as before Gate 4.
6. **Codex second review fixes (2026-12-03).** Two more points, both fixed:
   - **B1:** `complete_attempt`, the function that writes the outcome ledger, did not check activation itself, so a direct caller could skip the guard. It now runs the same two checks as `run_staged_batch` before reading or writing any result (D23, test 24). `register_attempt` stays unguarded on purpose: an attempt registered there can never complete without activation, and it blocks first activation of the same name, so it fails safe.
   - **B2:** if the file changed between the script's digest check and binding's own copy, binding refused it, which is correct, but the empty ingestion stayed behind and a retry with the same ID was refused. The script now reuses only that exact leftover: still `OPEN`, the same file name and type, no staged batch and no binding. The binding service re-checks this under its own lock, so the script adds no lock of its own (test 25).
