# Gate 3: ETL → Validation Hand-off Contract

Author: M Arslan Ahmad
Volume 4.9, Gate 3 (plan v2 §6, decision D7). Contract version **`etl-validation-handoff-v1`**. Drafted 2026-12-03, amended 2026-12-07 and accepted 2026-12-10.

**Owner acceptance — 2026-12-10.** The owner accepted the contract and D15 option (a), together with the separately implemented row-key prerequisite, all eight implementation differences and the A5 Excel precision qualification. The [dated checkpoint](PROJECT_STATE.md#2026-12-10--volume-49-gate-3-and-row-keys) records the scope and outstanding review.

> I approve all four Step D decisions as recommended, including the documented Excel precision limitation. Proceed to Step E.

**Step C, 2026-12-07.** Sections C3, §3, §4 and §6 specify the decimal replay context, version refusal and R07 key path. The owner reproduced all three row-key regressions before correction (3 failed in 7.55 s). The corrected prerequisite is **IMPLEMENTED**. Its 10 database-free Step C regression cases are **TESTED** in the owner's Windows run (10 passed in 3.02 s, zero skips, exit code 0). The owner then ran the focused row-key suite on 2026-12-07. All 100 cases passed in 127.10 s with zero skips and exit code 0, including the 10 regressions. The six PostgreSQL cases are **POSTGRES VERIFIED**. See [the row-key proposal, §13.7](etl-row-key-proposal.md#137-step-c-corrections-2026-12-07).

**LOCALLY VERIFIED** for the owner's 2026-12-09 Windows full-suite run. The console log and JUnit XML agree on 2,040 cases. All 100 row-key cases, 23 hand-off cases and three PostgreSQL source-ingestion cases passed within the 1,997 passes. All 43 skips matched the Windows allow list and reasons. There were zero failures and zero errors. Pytest and the skip checker both exited with code 0. The single warning concerned `record_property` in the passing source-disconnect test (proposal §13.7).

Verification evidence before the Step C corrections:
- Database-free conformance tests (`apps/etl/tests/test_validation_handoff.py`): **TESTED** — 13 passed, run on 2026-12-03 on Windows against this working tree.
- PostgreSQL conformance tests (`apps/etl/tests/test_validation_handoff_postgres.py`): **POSTGRES VERIFIED by the owner's run on 2026-12-04**, with `DATAXAI_REQUIRE_STAGING_POSTGRES=1`. The focused command of §9 gave **23 passed in 17.20 s, 0 skipped**: the 13 database-free and the 10 PostgreSQL tests (owner-supplied console output). The full suite and the skip checker were not reported for this run.
- Full presentation files, in memory: option (a) checked on every row of the demo CSV, XLSX and no-type-fault variant on 2026-12-04 (§3.4). **TESTED** without a database. The comparison with stored PostgreSQL evidence is recorded separately.
- **Owner's Windows results supplied 2026-12-06.** The final `row-key-v1` selection passed all 88 cases in 138.04 s with PostgreSQL required and zero skips (proposal §13.5). In the full suite, all 23 hand-off conformance cases passed (13 database-free and 10 PostgreSQL). Of 2,028 cases, 1,982 passed, zero failed, three errored during setup and 43 skipped in 634.62 s. All 43 skips were allowed. The checker reported `RESULT: FAIL (3 problem(s))` because the source-ingestion fixture received an empty `TEST_SOURCE_DATABASE_URL`. At that point, a clean full-suite rerun was still pending.
- **Focused source retry reported 2026-12-06.** All three ingestion tests errored in fixture setup in 2.88 s. The target passed the fixture's configuration check, then the source probe reported PostgreSQL unavailable. The probe did not identify the underlying database error.
- **Successful focused retry reported 2026-12-06.** The owner explicitly supplied the project's configured source connection to the test process. Both PostgreSQL servers passed preflight and the three source-ingestion cases passed in 7.48 s with zero skips. This focused retry preceded the final full-suite run.
- **Final Windows full-suite run and skip checker, reported 2026-12-06.** The owner's checker reported `RESULT: PASS` for 2,028 cases. The matching JUnit XML records 1,985 passes, 43 skips, zero failures and zero errors in 615.614 s. All 43 skips were allowed. All 23 hand-off conformance cases, all 88 row-key cases and the three previously blocked source-ingestion cases passed within those totals. **LOCALLY VERIFIED** for this Windows run.

**Review after Step C.** Independent review of the corrections is DEFERRED to the complete Volume 5 review. Linux CI for this work is **NOT VERIFIED**.

Every line number below was read from the live code at `HEAD` `583f132` (contained in `main` `1c006e5`) on 2026-12-03.

## 1. What this contract is for

Volume 5 (the Validation Engine) reads what the ETL has staged and interpreted, and reports problems row by row. This contract fixes **what Volume 5 may read, how it reads it, and what it must never do**, so the two volumes cannot drift apart. It covers the plan v2 items C1–C11 (§2) and the Volume 5 SRS obligations P1–P7 and resolved dependencies G3-1 to G3-4 (§3–§6).

**Summary of the result.**

| Question | Answer | Evidence state |
| --- | --- | --- |
| Can Volume 5 get typed values for every readable field, including rows whose date is impossible, with no production change? (G3-1, D15) | **Yes, by option (a): one documented call to the public `TypeConverter.convert_rows`** (§3). | Database-free: TESTED. PostgreSQL against stored evidence: POSTGRES VERIFIED (owner run). |
| Can both stored evidence schemas be read? (G3-2) | Yes. The schema follows from the bound version (§4). | Code reading; PostgreSQL legacy test POSTGRES VERIFIED (owner run). |
| Is the cancellation rule available from one public function? (G3-3) | Yes, `BusinessRules.apply` (§5). | TESTED (database-free). |
| What supplies R07's duplicate keys? (G3-4) | Use the digest and marks returned by `etl.row_keys.iter_row_keys` (§6). | Focused row-key run **LOCALLY VERIFIED** (90 database-free, 6 PostgreSQL and 4 presentation cases passed). |
| What production capability does the hand-off require? | Option (a) uses existing ETL interpretation. R07 uses the new read-only row-key prerequisite. | Owner accepted both on 2026-12-10. |

## 2. Contract items C1–C11

### C1. Finding completed ingestions (P1)

**Rule.** An ingestion is eligible only if all of these hold, checked from the ingestion and proof records before any row is read:
- `StagingIngestion.status = 'COMPLETE'`;
- `source_kind` is `CSV` or `EXCEL`;
- its `IngestionCompletionProof` has `sealed_at` and `receipt_digest` set.

Anything else is refused. PostgreSQL ingestions are **not eligible in v1** (Volume 5 D16): no code path marks them `COMPLETE`.

**Code.**
- The only code that sets `COMPLETE` is the sealing step, `_seal` (`apps/etl/ingestion_completion.py:518`). It sets the proof's `sealed_at` and `receipt_digest` (515–517) and the ingestion's final counts (519) in the same transaction (483).
- A database constraint ties `COMPLETE` to non-null final counts and completion time (`apps/etl/models.py:266–272`).
- Proof fields: `sealed_at`, `receipt_digest` (`apps/etl/models.py:335–336`).

**Evidence.** `test_discovery_finds_only_sealed_complete_file_imports` (PostgreSQL): of a sealed CSV import, a bound-but-open import, an unbound import and a PostgreSQL ingestion, only the sealed CSV is found. POSTGRES VERIFIED (owner run, 2026-12-04).

### C2. Reading staged rows

**Rule.** For batch numbers `0 … final_batch_count − 1`, call `load_source_batch(ingestion_id=…, batch_number=…)`. It returns the raw values exactly as staged, one batch at a time. There is no whole-ingestion load.

**Code.** `apps/etl/staging_reader.py:70`. It requires PostgreSQL, checks that row positions are complete and contiguous and that the row count matches, and recomputes the SER-v1 fingerprint against the stored `content_hash` (`staging_reader.py:30–67`). Its docstring states that no INSERT, UPDATE, DELETE, repair or transformation is performed (73–74), and that one batch is held in memory (8–9).

**Zero-row imports.** A header-only CSV seals with one empty batch; a header-only XLSX selection seals with zero batches. The loop above handles both (`final_batch_count` 1 or 0).

**Evidence.**
- Existing: `apps/etl/tests/test_staging_reader.py`.
- `test_every_position_joins_once_and_traces_to_its_source[CSV|EXCEL]` (PostgreSQL): batch counts and row totals equal the proof's `staged_batches` and `staged_rows`.
- `test_zero_row_imports_have_one_empty_batch_or_none` (PostgreSQL): the CSV gives 1 empty batch, the XLSX selection `("Empty",)` gives 0 batches; both are discovered as sealed.
- Both POSTGRES VERIFIED (owner run, 2026-12-04).

### C3. Reading the interpretation (P2)

**Rule.**
1. The **bound attempt** of batch *n* is the `TransformationAttempt` with that batch and `attempt_key = proof.execution_key`. There is exactly one per batch.
2. Each staged row joins to its `TransformationRecordResult` of that attempt through `staged_record` and its zero-based `row_position`, **never by index label**. The result gives `outcome` and `interpretation_evidence`.
3. If interpreted values are needed, re-apply `AliasMapper` → `DateNormalizer`:
   - the profile is `SourceDateProfile(**proof.configuration["date_profile"])`;
   - `row_conversion = uses_row_conversion(proof.transformation_version)` after confirming version support (§4);
   - apply `DateNormalizer` inside the decimal context specified in §3.2.
   The sealed proof does not record the historical worker's decimal context. Compare replay with stored outcome and evidence as described in §3.3. `result_payload` is SQL NULL.

**Code.**
- One attempt per (batch, key): unique constraint `stg_attempt_key_unique` (`apps/etl/models.py:519`).
- Sealing requires that attempt, for every staged batch, to be `SUCCEEDED` with the proof's version and configuration, with results matching the row count and every `result_payload` NULL (`apps/etl/ingestion_completion.py:313–318, 328, 337`).
- Position: `StagingRecord.row_position` (`apps/etl/models.py:458`). Results: `apps/etl/models.py:593–625`.
- The stored evidence is built position by position from `DateNormalizer`'s result (`apps/etl/transformation_attempts.py:401–419`). The same profile rebuild is used by the ETL itself (`apps/etl/attempt_config.py:87`). Version switch: `uses_row_conversion` (`apps/etl/transforms/date_contract.py:98`).

**Evidence.**
- `test_every_position_joins_once_and_traces_to_its_source` (PostgreSQL): each attempt is `SUCCEEDED` with the proof's version and configuration, and positions `0 … n−1` each join once, to the right staged record.
- `test_reinterpretation_reproduces_stored_evidence[CSV|EXCEL]` (PostgreSQL): the re-interpretation gives each row's stored date fields, conversion issues and outcome, and the reconstructed batch's fingerprint equals the stored `content_hash`.
- Both POSTGRES VERIFIED (owner run, 2026-12-04).

### C4. What Volume 5 validates

Row checks run on the **raw staged values** from C2, so every finding keeps the original input (FR-12). Typed values (§3) are used only to evaluate checks; a finding always cites the raw value. Interpretation evidence is an **input** to validation, not a verdict. `SAFE` means only that the date was interpreted; it is not a claim of validity or warehouse readiness (`apps/etl/models.py:594`).

### C5. Tracing a finding to its source row

Every finding carries:

| Field | Where it comes from |
| --- | --- |
| `staged_record_id` | `StagingRecord.id`, through the result's `staged_record` |
| `ingestion_id` | `StagingBatch.ingestion` |
| `batch_number` | `StagingBatch.batch_number` (`apps/etl/models.py:416`) |
| `position` | `StagingRecord.row_position` (`apps/etl/models.py:458`) |
| `source_name` | `StagingBatch.source_name` (`apps/etl/models.py:417`): the file, or the file and sheet |
| `field` | The canonical field the check is about |
| `input_value` | The raw staged value at that position, from `load_source_batch` (by position, `.iloc`) |
| `check` | The Volume 5 check code |
| `contract_version` | `etl-validation-handoff-v1` |

**Evidence.** `test_every_position_joins_once_and_traces_to_its_source` (PostgreSQL) resolves every result to its staged record, position and source name. POSTGRES VERIFIED (owner run, 2026-12-04).

### C6. Re-interpretation under a new profile or version

**Statement.** In v1, **a new date profile or transformation version for data already sealed needs a fresh bound ingestion** of the retained file. Volume 5 reads only the bound attempt (C3) and ignores any other attempt on the same batches. Staging and earlier results are never edited.

**Why.**
- `register_attempt` does not check the ingestion's status (`apps/etl/transformation_attempts.py:125`), so another attempt with a new key could technically be added to a sealed ingestion.
- But the completion proof covers only the attempt with its own `execution_key` (`apps/etl/ingestion_completion.py:328`). On a `COMPLETE` ingestion, `complete_bound_ingestion` only rechecks the sealed receipt (558–560 and 489–506); it never adds a second receipt.
- So a later attempt would have no proof behind it.

This matches approved Volume 5 decision D9: the UCI file is imported afresh under `interpretation-v2` with the approved Europe/London profile. Re-interpreting an existing sealed import in place would need a separately authorized ETL change.

### C7. Ownership

Per-row type and business-rule findings (FR-12) belong to **Volume 5**. The ETL keeps its accepted behaviour. No validation logic enters `apps/etl/transforms`. Gate 3 changed no production file: it added two test files and this document.

### C8. Public entry points

Volume 5 may use **only** these:

| Kind | Entry points |
| --- | --- |
| Read-only model queries (SELECT only) | `StagingIngestion`, `IngestionCompletionProof`, `StagingBatch`, `StagingRecord`, `TransformationAttempt`, `TransformationRecordResult` (`apps/etl/models.py`) |
| Reading a batch | `etl.staging_reader.load_source_batch` |
| Interpretation (`etl.transforms`, listed in its `__all__`, `apps/etl/transforms/__init__.py:21–42`) | `AliasMapper`, `DateNormalizer`, `TypeConverter.convert_rows` (only as the documented call in §3), `BusinessRules`, `SourceDateProfile`, `TARGET_COLUMNS`, `uses_row_conversion`, `ConversionIssueCode`, `CONVERSION_CODE_FIELDS`, `DateIssueCode`, `TimezoneStatus` |
| Staging serialization and fingerprint inspection (C2) | `etl.serialization.encode_source_batch` (578), `etl.serialization.fingerprint_source_batch` (628) |
| Column names | `etl.sources.contract.CANONICAL_COLUMNS` |
| Row keys for possible duplicates (`row-key-v1`; owner accepted 2026-12-10 with the A5 qualification, `docs/etl-row-key-proposal.md` §13) | `etl.row_keys.iter_row_keys`, `RowKey`, `RowKeyChunk`, `ReadingTracker`, `ReadingNotice`, `PrecisionNotice`, `RowKeyError`, `ROW_KEY_VERSION`, `MAX_KEYS_PER_CHUNK` |
| Errors | `StagingBatchNotFoundError`, `StagingIntegrityError`, `TypeConversionError` (`apps/etl/exceptions.py`) |

**Everything else in `apps/etl` is internal**, including every underscore name and every writer or coordinator: `stage_source_batch`, `register_attempt`, `complete_attempt`, `run_staged_batch`, `stage_and_run_batch`, `bind_file_ingestion`, `complete_bound_ingestion` and `activate_version`.

### C9. Read-only guarantee (P7)

Volume 5 never writes staging, attempt, result or proof tables.

**Evidence.** `test_the_read_path_writes_nothing` (PostgreSQL) runs the whole recipe on a sealed XLSX import: discovery, every batch read, re-interpretation, the §3 call, `BusinessRules` and `encode_source_batch`. It checks that no INSERT, UPDATE or DELETE was issued and that the stored batches, attempts and results are unchanged. POSTGRES VERIFIED (owner run, 2026-12-04).

### C10. Conversion outcomes from Gate 4 (P4)

- **Row-conversion versions** (`ROW_CONVERSION_VERSIONS = {"interpretation-v2"}`, `apps/etl/transforms/date_contract.py:95`): a row with an unreadable value is stored as `UNRESOLVED` with `conversion_issues: [{field, code}]` (`apps/etl/transformation_attempts.py:380–419`); a retry re-verifies it (`_verify_outcome_v2`, 460). Volume 5 turns each conversion issue into an FR-12 finding (SRS R01) that cites the raw staged value.
- **Explicitly supported legacy versions** (§4) keep the old behaviour: evidence schema `date-outcome-v1` with no `conversion_issues` (`_evidence`, 234–288; `_verify_outcomes_v1`, 504). A legacy batch with any unreadable value fails as a whole and never completes (`apps/etl/transforms/date_normalizer.py:291`), so a sealed legacy import has no conversion problems.

### C11. Versioning

This is `etl-validation-handoff-v1`. Any change to C1–C10, to the §3 call or to the §3.3 equality check gives a new contract version and needs owner acceptance. Volume 5 records the contract version on every finding (C5).

## 3. Typed values on date-unresolved rows (G3-1, P3, decision D15)

### 3.1 The gap

With row conversion on, `DateNormalizer.apply` converts every row, but keeps the typed values of SAFE rows only:
- It builds a bridge frame of the eight target columns, with each unresolved date replaced by a null (`apps/etl/transforms/date_normalizer.py:281–282`).
- It calls `TypeConverter().convert_rows` on it (285).
- It copies typed values into `safe_batch` for SAFE rows only (292–295).
- `unresolved_batch` holds the raw alias-mapped values (310).

So for the SRS E6 row, an impossible date with price `-1250`, the price is converted and has no issue, but its typed value is discarded.

### 3.2 The documented call (option a)

Volume 5 builds the same bridge, but with **every** date replaced by a null, and calls the same public converter once per batch:

```python
from dataclasses import replace
from decimal import ROUND_HALF_EVEN, Context, DivisionByZero, InvalidOperation, Overflow, localcontext

import pandas as pd

from etl.transforms import TARGET_COLUMNS, AliasMapper, TypeConverter

mapped = AliasMapper().transform(source_batch)          # source_batch from load_source_batch
frame = mapped.data.loc[:, list(TARGET_COLUMNS)].copy(deep=True)
frame["invoice_date"] = pd.array([pd.NaT] * len(frame), dtype="datetime64[ns]")
replay_context = Context(
    prec=28, rounding=ROUND_HALF_EVEN, Emin=-999999, Emax=999999,
    capitals=1, clamp=0, flags=[], traps=[InvalidOperation, DivisionByZero, Overflow],
)
with localcontext(replay_context):
    typed, conversion_issues = TypeConverter().convert_rows(replace(mapped, data=frame))
```

- `typed.data` holds, for **every** position, the typed value of each of the seven non-date fields: `invoice_no`, `stock_code`, `description`, `quantity`, `unit_price`, `external_customer_id`, `country`. An unconvertible value is a null, never a guess.
- `conversion_issues` lists each unconvertible value by position, field and code.
- The call says **nothing about dates**. Date outcomes come from the stored evidence, and typed dates from `DateNormalizer`'s `date_evidence` (C3).

**Why the dates must be nulled.** `convert_rows` deliberately raises, with no issue code, on any `invoice_date` failure, because the date step always hands it an already-typed date column (`apps/etl/transforms/type_converter.py:557–566, 610–625`). A direct call on raw dates therefore fails as a whole batch. Test `test_the_raw_batch_alone_cannot_be_converted` shows this.

Use the same `localcontext(replay_context)` around the C3 `DateNormalizer.apply` call. Both replay paths use the accepted converters. A malformed price illustrates why the context matters. With `InvalidOperation` trapped, the converter reports `PRICE_UNPARSEABLE`. With that trap disabled, decimal conversion can produce a NaN and the converter reports `PRICE_NON_FINITE`. The sealed receipt cannot establish which context an earlier worker used. Compare against the stored evidence (§3.3). A discrepancy fails the run with `HANDOFF_RECONCILIATION_FAILED`.

### 3.3 The two-part equality check

**Part 1: the seven non-date fields, compared field by field.**
- The call's conversion issues equal the stored `conversion_issues`: the same position, field and code, none extra or missing.
- For every SAFE row, each typed value equals the date step's typed value in `safe_batch`: same type and value, and for `Decimal`, the same scale.
- `invoice_date` is excluded, because the call nulls it.

**Part 2: date outcomes, verified separately.**
- Each row's stored date outcome (`issue_code`, `timezone_status`, `timezone_origin`) equals the re-interpretation's.
- The row's outcome is `UNRESOLVED` exactly when a date issue or a conversion issue exists.

### 3.4 Evidence

| Test | What it shows | Status |
| --- | --- | --- |
| `test_option_a_keeps_the_negative_price_on_an_impossible_date_row` | E6: the date step gives only `INVALID_CALENDAR_DATE`, no conversion issue, and the raw text `"-1250"`. The call gives `Decimal("-1250")`, quantity 2, invoice `PK-2`, customer `PKC-1`. | TESTED |
| `test_the_raw_batch_alone_cannot_be_converted` | A direct call on raw dates raises `TypeConversionError` with no issue code. | TESTED |
| `test_option_a_passes_the_two_part_equality_check` (6 cases) | A mixed batch under a PK profile, a UCI profile and no profile, with ordinal and repeated index labels. Both parts pass. Readable values survive on every unresolved row; unconvertible values are null. A blank customer is null with no issue. A blank invoice `"   "` is kept. | TESTED |
| `test_option_a_on_an_empty_batch` | Zero rows give zero issues. | TESTED |
| `test_option_a_agrees_with_stored_evidence` (CSV and EXCEL) | On sealed CSV and XLSX imports, both parts hold against the **stored** results. E6 is stored `UNRESOLVED` / `INVALID_CALENDAR_DATE` / `[]`, and the call gives `Decimal("-1250")`. The XLSX file includes Excel numbers `123.5` and `12346.5` in the identifier columns. | POSTGRES VERIFIED (owner run, 2026-12-04) |

The database-free run on 2026-12-03 gave **13 passed**; the table's first four rows cover 9 of those 13, and the other 4 are in §5 and §6.

**Small fixtures versus full files.** The evidence comes in three separate layers. Do not read one as another:

| Layer | What was compared | Rows | Status |
| --- | --- | --- | --- |
| 1. Small fixtures, no database | Option (a) against the date step itself, on hand-made batches. This is the **only layer containing the E6 row**: an impossible date **and** a readable negative price on one row. | 7-row batch and others | TESTED (13 passed, 2026-12-03) |
| 2. Small fixtures, PostgreSQL | Option (a) against the **stored** results of sealed imports (6-row CSV, 5-row XLSX, a legacy CSV, zero-row imports) | 6 + 5 + 4 | **POSTGRES VERIFIED (owner run, 2026-12-04)**: focused run 23 passed, 0 skipped |
| 3. Full presentation files, in memory | Option (a) against the date step and the answer key (manifest), every row, both parts of the equality check: `pk_presentation_v1.csv`, `.xlsx` and `_no_type_faults.csv`, batches of 50,000 | 73,432 each | TESTED on 2026-12-04 in a scratch script, without a database |

Layer 3 results, the same for the CSV and the XLSX:
- 0 mismatches; the conversion-issue lists were equal in every batch;
- 569 unresolved rows, as the answer key requires;
- 341 conversion issues, all matching the answer key;
- 228 rows unresolved by their date alone, and on all 228 every non-date value stayed readable (a blank guest customer ID aside).

The no-type-fault variant gave 228 unresolved rows and 0 conversion issues, with 0 mismatches. Run times were 45 s for the CSV, 66 s for the XLSX and 48 s for the variant.

What layer 3 does **not** show:
- No demo row combines a date fault with another fault: each row carries at most one answer-key event. So the E6 combination is covered **only** by layers 1 and 2.
- Layer 3 is not a comparison with stored PostgreSQL results. The link to stored results is indirect: your Gate 4 runs on 2026-12-03 found the stored outcomes of these same files equal to the answer key (569 / 72,863, row by row).
- A direct full-file comparison against stored evidence would be a read-only run against your `dataxai_completion_review` database. It has not been done.

### 3.5 Owner decision on D15

The owner approved option (a) on 2026-12-10 with the §3.2 decimal context and the §3.3 comparison. The Windows full-suite run on 2026-12-09 included all 23 conformance cases. Section 3.4 records the earlier comparison against the presentation files. Volume 5 will verify the consuming code under T11 and T17.

**Volume 5's duty (SRS DS01).** On every run, Volume 5 reruns both parts that it can see without a second interpretation:
- the call's conversion issues against the stored `conversion_issues`;
- each stored date outcome against the row's overall outcome.

A mismatch fails the run with `HANDOFF_RECONCILIATION_FAILED`.

## 4. Both evidence schemas (G3-2, P4)

Before creating a validation run, match the proof's exact transformation version to a supported version and its evidence family. This also applies to a sealed import with zero batches. The documented versions are:

| Bound transformation version | Required evidence schema | Required keys |
| --- | --- | --- |
| `interpretation-v2` | `interpretation-outcome-v2` | `schema`, `timezone_status`, `timezone_origin`, `issue_code`, `conversion_issues` |
| `pipeline-v1` (legacy) | `date-outcome-v1` | `schema`, `timezone_status`, `timezone_origin`, `issue_code` |

An unknown version is refused with `TRANSFORMATION_VERSION_NOT_SUPPORTED`. The ETL function `uses_row_conversion` selects the interpretation algorithm for a known version. A false return by itself does not establish legacy support. For a supported version, validate each row's evidence as the batch is read. A wrong schema or missing or extra key fails the run with `EVIDENCE_SCHEMA_UNEXPECTED` (SRS §8.4). The ETL evidence builders are in `apps/etl/transformation_attempts.py` (C10).

On a legacy import, the §3.2 call gives no conversion issues, because a legacy batch with any unreadable value never completes (C10).

**Evidence.** `test_a_legacy_import_reads_the_same_way` (PostgreSQL): a sealed `pipeline-v1` CSV import stores `date-outcome-v1` with exactly the four keys, and its date fields equal the re-interpretation's. The call gives no issues, and E6's price is `Decimal("-1250")`. POSTGRES VERIFIED (owner run, 2026-12-04).

## 5. The cancellation rule (G3-3, P5)

**Function.** `BusinessRules().apply(typed)` (`apps/etl/transforms/business_rules.py:18`), applied to the typed batch from §3.2. It adds the nullable `is_cancellation` marker:
- `NA` when the invoice is missing, empty or only spaces;
- otherwise, whether the invoice text starts with `C`, untrimmed (line 50).

An unreadable invoice (SRS R01) is null after §3.2, so its marker is `NA` and Volume 5 treats it as not assessed. There is one rule, not a copy.

**Evidence.** `test_cancellation_marker_from_business_rules_on_option_a_values` (database-free, TESTED). The markers are `[False, False, False, False, True, NA, NA]` for a mixed batch: `C9` is a cancellation; the blank and the unreadable invoice are unknown. On SAFE rows they equal the markers the date step itself produced.

## 6. The duplicate-key encoding (G3-4, P6)

**R07 rule.** Volume 5 obtains each staged batch through C2 and calls only `etl.row_keys.iter_row_keys(batch, source_kind=ingestion.source_kind)` for duplicate keys. Compare the returned digest across batches, retain each row and use the marks on both rows for `duplicate_basis`. Consume each chunk before advancing the iterator. Accumulate its readings using one `ReadingTracker` for the ingestion. Report `notices()` and `precision_notices()` with the affected fields and batches. A confirmed link establishes equivalence of the staged forms (§3.3 of the row-key proposal).

**Historical comparison.** The public SER-v1 encoder preserves the type of each staged value. It supports staging integrity, but its per-row representation can vary with batch inference (§6.1).

**Evidence.** `test_encode_source_batch_gives_a_per_row_type_preserving_encoding` (database-free, TESTED): an exact repeat encodes equally; text `"17"` and number `17` do not.

### 6.1 Why SER-v1 alone misses repeats

**Current position, 2026-12-10.** The owner accepted `row-key-v1` with the [eight differences](etl-row-key-proposal.md#132-accepted-implementation-differences) and the A5 qualification. Equivalent staged values can be compared across storage types. Excel can alter a number before staging, which can prevent a match. The tracker identifies observable precision risks by field and batch. The following investigation records the original gap and earlier options. The rule in §6 governs R07.

**Update 2026-12-04 (later):** the owner approved K1. `row-key-v1` is implemented in `apps/etl/row_keys.py`. The owner's first run gave 63 passed / 1 failed (a test-coordinate defect); the PostgreSQL tests passed. The coordinate defect and three review findings were corrected. At that point the owner's rerun, an independent follow-up review and acceptance were pending. Proposal §13.3–§13.7 records the subsequent results and the scope of acceptance.

**Owner evidence supplied 2026-12-06.** The focused rerun after the long-identifier change passed all 88 cases, including all four PostgreSQL cases. The subsequent full suite passed with 1,985 passes and 43 allowed skips (proposal §13.5). Both results precede Step C.

**Update 2026-12-04:** the owner authorized a design proposal for option A. It is in `docs/etl-row-key-proposal.md` (`row-key-v1`, PROPOSED, not implemented). It covers the `13085` / `13085.0` and `0017` / `17` cases, what staged data can and cannot guarantee, and how unconfirmed repeats appear in the report. In the full demo files, no column changed type between batches, and all 341 planted copies sit in the same batch as their original, so those files do not show this gap.

**Finding.** Each batch's column types are inferred from that batch alone, for both file kinds:
- CSV: `pd.read_csv(…, chunksize=…)` with no fixed column types (`apps/etl/sources/csv_source.py:34–35`).
- XLSX: each batch is built as its own `pd.DataFrame(rows, columns=header)` (`apps/etl/sources/excel_source.py:183`).

SER-v1 stages each value as pandas holds it, and its encoding records that form. So **the same source line can encode differently in two batches**:
- A customer ID `13085` is an integer in a batch with no blank customer IDs, but `13085.0` in a batch with one blank.
- An invoice `489434` is a NumPy integer in a batch with no cancellation invoice, but a plain Python integer in a batch that also holds `C489449`.

Within one batch, every repeat matches.

**Evidence** (database-free, TESTED on 2026-12-03):
- `test_csv_column_types_are_inferred_per_batch`: the same CSV line encodes equally inside one batch and differently in the next.
- `test_xlsx_column_types_are_inferred_per_batch`: the same for a UCI-style XLSX line. The batches differ in exactly two columns, `Invoice` and `Customer ID`.

**What this breaks.** R07 says a row is a candidate when its eight raw values equal an earlier row's **across batches** (SRS §5.4). Two acceptance tests rely on that:
- T19 needs a repeat across a batch boundary to be found.
- T9 compares the demo file's planted duplicates exactly.

With the existing encoding, a repeat whose two batches inferred different column types is silently missed. So P6 is only partly met:
- **per-row and type-preserving: yes;**
- **stable across batches: no.**

A related staging property: in one numeric column, the texts `17` and `17.0` are already staged as the same number, so they match. This is accepted SER-v1 behaviour and needs no change.

**The missing capability**, as the SRS requires it to be recorded: *a public ETL function that returns, for one staged row, an encoding of its eight canonical raw values that does not depend on the column types inferred for its batch, so that the same source line encodes identically in every batch, while null, text and number stay distinct as in SER-v1.*

**Options considered before K1 approval:**

| Option | What it means |
| --- | --- |
| **A (recommended): separately authorized ETL prerequisite** | Add that one public, pure function to `etl.serialization`. It changes no stored data, no staging, no fingerprint and no existing function. Its proposal must fix two rules: NumPy and Python scalars of the same value encode the same; and an integral float in a column promoted only by a blank encodes the same as the integer. I would bring the proposal to you for approval before any code. |
| B: accept a limitation | R07 finds repeats only between batches whose column types agree. SRS §5.4 states it, and T9 and T19 are rewritten to avoid type splits. No code change, but R07 then promises less than the SRS approved. |
| C: Volume 5 normalizes values itself | A second encoding rule inside Volume 5, which the SRS forbids. Not recommended. |
| D: fixed text types when reading files | A production change to accepted extraction and staging. It changes every fingerprint and needs its own volume. Not recommended. |

**Recommendation: option A.** It keeps one encoder, owned by the ETL, and keeps R07 as approved. In the real files the split may be rare: at 50,000 rows per batch, most batches hold a cancellation and a blank customer ID. Measured on 2026-12-04 (read-only, in memory): no column changed type between batches in the UCI workbook (22 batches) or the demo files. Still, a guarantee should not depend on a file's content (proposal §10). I have not changed the SRS or any production code for this.

## 7. Limitations

- Reading materializes one batch in memory (`staging_reader.py:8–9`). This is not whole-ingestion streaming.
- The read path assumes committed staging is immutable. The fingerprint detects changed content, but not a changed `extracted_at` alone (`staging_reader.py:78–80`).
- PostgreSQL-source ingestions are not eligible in v1 (C1, D16).
- No in-place re-interpretation of a sealed import (C6).
- Batch inference can lose spelling or digits before staging. Use the key, row marks and field/batch notices together (§6). A snapshot reread is outside K4.
- The §3.2 call gives non-date values only. Dates come from the date evidence.
- `complete_bound_ingestion` can recheck a sealed receipt without writing (Gate 4 test 16), but it takes row locks and is an ETL owner tool. Volume 5 v1 does not call it; it reconciles counts from the proof (SRS §4.2 rule 9).

## 8. SRS mapping

| SRS item | Contract section | Status |
| --- | --- | --- |
| P1 | C1 | Written; PostgreSQL test POSTGRES VERIFIED (owner run, 2026-12-04) |
| P2 | C3 | Written; PostgreSQL tests POSTGRES VERIFIED (owner run, 2026-12-04) |
| P3 / G3-1 | §3 | Small fixtures TESTED; full demo files TESTED in memory; PostgreSQL POSTGRES VERIFIED (owner run, 2026-12-04); D15(a) approved 2026-12-10 |
| P4 / G3-2 | §4, C10 | Written; PostgreSQL test POSTGRES VERIFIED (owner run, 2026-12-04) |
| P5 / G3-3 | §5 | TESTED |
| P6 / G3-4 | §6 | `row-key-v1` IMPLEMENTED. Focused run LOCALLY VERIFIED and POSTGRES VERIFIED on 2026-12-07. Windows full-suite rerun LOCALLY VERIFIED on 2026-12-09. Owner accepted 2026-12-10 (§6.1). |
| P7 | C9 | Written; PostgreSQL test POSTGRES VERIFIED (owner run, 2026-12-04) |
| SRS T21 (zero rows) | C2 | Written; PostgreSQL test POSTGRES VERIFIED (owner run, 2026-12-04) |

## 9. Owner verification commands

Run from PowerShell. The PostgreSQL tests create and drop their own disposable database, like the Gate 4 tests. Use the same setup as your Gate 4 runs:
- Use the existing worktree `.env`. If it is absent, copy `D:\dataxai\.env` to `D:\dataxai-etl-4.9\.env` for the run. Remove only a temporary copy you created.
- For the full suite, explicitly supply `TEST_SOURCE_DATABASE_URL` for the approved seeded source. The three ingestion tests require it even when the other PostgreSQL tests pass. See the [required source configuration](SOURCE_DATABASE_CONFIGURATION.md#required-gate-1-verification).

Focused run, both conformance files, PostgreSQL required:

```powershell
Set-Location D:\dataxai-etl-4.9; $env:DATAXAI_REQUIRE_STAGING_POSTGRES = "1"; D:\dataxai\dataxaienv\Scripts\python.exe -m pytest apps/etl/tests/test_validation_handoff.py apps/etl/tests/test_validation_handoff_postgres.py -q -rs -o addopts=""
```

Expected: 23 passed, 0 skipped.

Full suite, with the skip checker, report written outside the repository:

```powershell
Set-Location D:\dataxai-etl-4.9; $env:DATAXAI_REQUIRE_STAGING_POSTGRES = "1"; D:\dataxai\dataxaienv\Scripts\python.exe -m pytest -rs --junitxml="$env:TEMP\dataxai-gate3-junit.xml"
```

```powershell
Set-Location D:\dataxai-etl-4.9; D:\dataxai\dataxaienv\Scripts\python.exe scripts/check_test_report.py "$env:TEMP\dataxai-gate3-junit.xml" --allowed-skips ci/allowed_skips_windows.txt
```

## 10. Acceptance criteria (plan v2 §6.3)

| Criterion | State on 2026-12-10 |
| --- | --- |
| Every contract statement cites its code location | Code references and conformance evidence are recorded above. |
| Conformance tests pass in the owner's Windows run | All 23 passed in the focused run on 2026-12-04 and the Windows full suites reported on 2026-12-06 and run on 2026-12-09. The latest Windows checker returned `RESULT: PASS` (1,997 passed, 43 allowed skips, zero failures or errors). |
| Conformance tests pass in CI | Pending (needs a branch and PR on your instruction) |
| Review of the hand-off and corrections | Step C corrections are IMPLEMENTED and TESTED. Independent review of those corrections is DEFERRED to the complete Volume 5 review. |
| Owner acceptance of the contract and of option (a) | Owner accepted both on 2026-12-10. |
| Owner decision on G3-4 (§6.1) | K1–K4 approved and K5 authorized on 2026-12-04. Owner accepted the prerequisite with the Excel precision qualification on 2026-12-10. |

## 11. Files

| File | Change |
| --- | --- |
| `docs/etl-validation-handoff.md` | New: this contract |
| `docs/etl-row-key-proposal.md` | Design, implementation differences, evidence and owner acceptance of the separate G3-4 prerequisite |
| `apps/etl/tests/test_validation_handoff.py` | New: 13 database-free tests |
| `apps/etl/tests/test_validation_handoff_postgres.py` | New: 10 PostgreSQL tests |

Gate 3 delivered the contract and conformance tests. The separate G3-4 prerequisite added `apps/etl/row_keys.py` and its three test files. The validation engine will consume the public C8 entry points.
