# Volume 5 — Data Validation Engine: Requirements and Design (SRS)

| Field | Value |
| --- | --- |
| Author | M Arslan Ahmad (project owner) |
| Version | Draft 5 |
| Date | 2026-12-10 |
| Status | **Draft 5 accepted at Gate 5.1 on 2026-12-10. Gate 5.2 accepted on 2026-12-14. [Gate 5.3 accepted on 2026-12-15](PROJECT_STATE.md#2026-12-15--volume-5-gate-53-accepted). [Correction C1 and Gate 5.4 accepted on 2026-12-16](PROJECT_STATE.md#2026-12-16--volume-5-correction-c1-and-gate-54-accepted). [Gates 5.5 and 5.6 and Volume 5 accepted on 2026-12-21](PROJECT_STATE.md#2026-12-21--volume-5-v2-evidence-and-final-independent-review).** D1–D17 and both prerequisites remain approved. See [Gate 5.6 evidence](validation-gate-5.6-plan.md) for the real-file checks and remaining decisions (§16). |
| Code baseline | `main` at `c65c3bb` (PR #24, 2026-12-10), which integrates Gate 3, the row-key prerequisite and this specification; Linux CI passed. Earlier baseline: Volume 4 merge `1c006e5` (PR #23). |
| Depends on | [ETL hand-off](etl-validation-handoff.md) `etl-validation-handoff-v1` and [row keys](etl-row-key-proposal.md#136-owner-decisions) `row-key-v1`, both accepted on 2026-12-10 with the Excel precision qualification (§3.3). |
| Rules it applies | `docs/etl-loading-policies.md` (accepted 2026-12-02, amended with Gate 4 on 2026-12-03); `docs/etl-source-profiles.md`; `docs/etl-row-conversion-outcomes.md` (Gate 4) |

**Revision history:**
- Draft 1 (2026-12-03): first proposal.
- Draft 2 (2026-12-03) applies the owner's first review. It:
  1. counts affected rows separately from field findings;
  2. defines `NOT_ASSESSED` by each check's inputs, including unreadable identifiers and the difference between an unreadable and a blank customer ID;
  3. replaces "eligible" and "usable" with "passes Volume 5 policy checks", which never means warehouse-compatible;
  4. pins every input of a run, reuses an identical completed result, keeps old results when a policy changes, and defines simultaneous and interrupted runs;
  5. corrects the worked example's exclusion totals and test T4;
  6. treats an exact repeat as a possible duplicate, not a fault;

  and tightens what Gate 3 must prove, the row-by-row demo comparison, and the zero-denominator and duplicate-memory rules.
- Draft 3 (2026-12-03) applies the owner's second review. The six Draft 2 fixes are kept. It:
  1. keeps Gate 3 to its approved scope, a written contract with optional conformance tests: Gate 3 establishes with evidence whether existing public code supports each hand-off need, and any missing capability becomes a separately authorized prerequisite (§2, §3, D1, D15, §16);
  2. ties each non-product list to its source profile, with permitted versions, a default and refusal rules (§8.5, T20);
  3. defines validation of a valid import with zero sales (§4.2 rule 9, §4.4 E8, T21);
  4. separates refusals checked before a run from failures found during a run, such as an unexpected evidence schema in batch 2 (§8.4, §9.1, T7a, T7b);
  5. replaces the "50,000 rows per batch" memory claim with a fixed 50,000-key cap on the duplicate step, independent of the configured batch size (§10 N3, T19, §17);
  6. adds a worked example of overlapping counts on a UCI `B` line, and separates "classified as non-product" from "excluded from this analysis, would otherwise pass" (§4.2 rules 3 and 8, §4.5, §9.2, T22).

  Cross-checking also corrected one Draft 2 statement: X01 reads the raw stock code, so it does not depend on G3-1; only R05 and R06 do (§3.3).
- Draft 4 (2026-12-03) records the owner's decisions and two corrections:
  - D1–D14, D16 and D17 are approved, with D8 at 25% blank customer IDs and 5% faulted assessed rows, D9 as a fresh UCI import under `interpretation-v2` with the approved `Europe/London` profile, D13 as a 10-minute renewable lease and D14 as a 50,000-key duplicate limit (§15).
  - D15 remained open in Draft 4. The owner authorized Gate 3 (the written hand-off and its conformance tests) and asked for option (a) to be investigated first (§3.3, §16).
  - Correction 1: the zero-sales case covers both a header-only CSV with one empty batch and a header-only XLSX selection with zero batches (§4.2 rule 9, §4.4 E8, §9.1, T21).
  - Correction 2: the G3-1 equality check compares the seven non-date fields, and date outcomes are verified separately (§3.3, §5.5 DS01, T17).
- Draft 5 (2026-12-10) records the owner's Step D decisions. It establishes the public calls and evidence for G3-1 through G3-4, defines how R07 compares staged rows, and carries the basis of each match and the limits of the evidence into storage, reporting and acceptance tests.
- On 2026-12-16 the owner approved `rules-v1.1` for C1. Its typed X01 input supersedes the Draft 3 raw-input note above. The earlier digest remains available for historical records.

## 1. Goal

> For each completed import, DataXAi can show which sales have a problem, why they were flagged, which checks could not be performed, which rows are possible duplicates, and which rows pass the Volume 5 policy checks for each analysis. Every finding can be traced to its original row.

Volume 4 stores the values its readers produced and records their interpretation. Volume 5 reads those staged values, applies versioned checks and records findings, holds and analysis exclusions. The source and its ETL records stay read-only. Volume 6 owns repair, quarantine, warehouse compatibility checks and publication.

## 2. Scope

**In scope:**
- Row-level checks with Pydantic models, and dataset-level checks with Great Expectations (the architecture's fixed tools).
- The checks in §5, under the active versioned rule set, `rules-v1.1`.
- Per-row Volume 5 policy status: publication holds and per-analysis exclusions (§6), as defined by the accepted loading policies.
- Separate counts for faults, holds, exclusions, checks that could not be performed and possible duplicates (§4).
- Validation records in `apps/validation`, a run service, a management command and a JSON report written outside the repository.
- Pinned, repeatable runs: the same inputs reuse the same result; changed inputs give a new result beside the old one (§8).
- Source-specific non-product lists: an import can be validated only with a list its source profile permits (§8.5).
- Verification on the demo files (row by row against the answer key) and on UCI (against recorded counts).

**Out of scope:**

| Item | Where it belongs |
| --- | --- |
| Repairing values, quarantine records, Manager review | Volume 6 |
| **Warehouse compatibility checks** before publication: field lengths (for example `invoice_no`, `stock_code` and `external_customer_id` are limited to 32 characters in `apps/warehouse/models.py`), numeric limits, a non-null `is_cancellation` | Volume 6 |
| Loading the warehouse, enforcing holds, one ingestion per snapshot | Volume 6 |
| Deciding whether a possible duplicate is an error; overlapping or cumulative exports (policies §10) | Owner decision before Volume 6 publication |
| Price outliers, z-scores, Isolation Forest (`PRICE_OUTLIER`) | Volume 7 |
| Building the forecasting and customer-value datasets | Volumes 8 and 9 |
| API endpoints, upload flow, column mapping | Volume 10 |
| Data-quality screens | Volume 11 |
| PostgreSQL-source ingestions | Not accepted until authoritative completion exists (policies §3, D16) |
| Changes to ETL, staging, attempts, results or proofs | Volume 5 reads the public entry points in contract C8. The read-only row-key module was a separately authorized ETL prerequisite. |

## 3. Prerequisite: Volume 4.9 Gate 3

### 3.1 The contract items

The owner accepted [the Volume 4.9 Gate 3 contract](etl-validation-handoff.md) on 2026-12-10. Its C1–C11 items define how Volume 5 reads an import. The [dated owner record](PROJECT_STATE.md#2026-12-10--volume-49-gate-3-and-row-keys) also covers the separately accepted row-key prerequisite.

| Item | What Volume 5 relies on |
| --- | --- |
| C1 | Only `COMPLETE` CSV/XLSX ingestions with a sealed completion proof (`sealed_at` and `receipt_digest` set) are accepted. |
| C2 | Rows are read one batch at a time with `load_source_batch`. |
| C3, C10 | Each row joins by position to its `TransformationRecordResult` for the bound attempt: outcome, date evidence and, under `interpretation-v2`, `conversion_issues`. |
| C4 | Checks run on raw staged values, so the original input is kept. SAFE means date interpretation only. |
| C5 | The trace fields every finding carries (§7). |
| C6 | How a new profile version gives a new interpretation without editing anything. |
| C7, C9 | Volume 5 owns the findings and never writes ETL tables. |
| C8 | The exact public functions Volume 5 may call, including reading the bound attempt's date profile (§8.5). |
| C11 | Any change to the contract gives a new contract version. |

### 3.2 What the hand-off must establish for Volume 5

The contract links each obligation to a public entry point and evidence. T11 checks that the conformance and row-key tests still pass with Volume 5.

| # | Obligation |
| --- | --- |
| P1 | Only sealed `COMPLETE` CSV/XLSX ingestions are offered; anything else can be refused from the ingestion and proof records alone, before any row is read (C1). |
| P2 | Every staged position joins to exactly one interpretation result of the bound attempt, and the join is by position, not index label (C3). |
| P3 | **Typed values for every readable field of every row, including rows whose date is unresolved**, produced by the accepted converter rules (no second parser), together with conversion issues that equal the stored `conversion_issues` exactly (G3-1). |
| P4 | Both evidence schemas can be read: `date-outcome-v1` (no `conversion_issues`) and `interpretation-outcome-v2`; readers use both `issues` and `conversion_issues` (Gate 4 D17). The expected schema follows from the bound transformation version, so it is known before the run; a row whose stored evidence does not match it is found only when that row's batch is read (§8.4). |
| P5 | The cancellation rule, "the invoice text starts with `C`" (not trimmed; `NA` for blank), comes from one public function, not a copy (G3-3). |
| P6 | Preserve raw staged types for findings (C2, C5). Compare rows for R07 using only the public `row-key-v1` digest, marks and notices (G3-4). |
| P7 | Nothing Volume 5 calls writes to staging, attempts, results or proofs (C9). |

**The P3 acceptance example.** One row with an impossible date and a readable negative price:

| Field | Raw value |
| --- | --- |
| `invoice_date` | `2025-02-30 10:00:00` |
| `unit_price` | `-1250` |

The hand-off must give: date issue `INVALID_CALENDAR_DATE`; no conversion issue for `unit_price`; typed price `Decimal("-1250")`. Volume 5 then reports both problems: R02 `DATE_UNRESOLVED` and R05 `UNIT_PRICE_NEGATIVE` (§4.4 E6).

### 3.3 Gate 3 decisions and evidence

The owner settled G3-1 through G3-4 on 2026-12-10. The Windows run on 2026-12-09 included all 23 hand-off cases and all 100 row-key cases. These runs establish the prerequisites. The Volume 5 tests in §11 cover the engine that consumes them.

**G3-1 — Typed values on date-unresolved rows (P3, D15).** Use option (a) in [contract §3](etl-validation-handoff.md#32-the-documented-call-option-a). Map the staged batch with `AliasMapper`, copy the target columns and replace every `invoice_date` in the copy with a typed null. Call `TypeConverter.convert_rows` once on that copy inside the explicit local decimal context in §3.2 of the contract. Use the same context for any C3 date replay. Retain the raw staged input for findings. In E6 the impossible date and the readable price of −1,250 both reach their checks.

The [two-part comparison](etl-validation-handoff.md#33-the-two-part-equality-check) has two purposes.

1. **Non-date values.** For every position, match conversion issues to stored evidence exactly by position, field and code, including multiplicity. Legacy evidence implies an empty list. In conformance replay, compare all seven non-date typed values on each SAFE row with `safe_batch`, including type and decimal scale.
2. **Date evidence.** In conformance replay, compare the issue code, timezone status and timezone origin with the stored date evidence. For every row, require `UNRESOLVED` exactly when a date issue or a conversion issue exists. Otherwise require `SAFE`.

Every validation run checks the conversion issues and overall outcome as part of DS01. A discrepancy fails the run with `HANDOFF_RECONCILIATION_FAILED`. An earlier worker's decimal settings cannot be inferred from the sealed proof. The [database-free cases](../apps/etl/tests/test_validation_handoff.py) and [PostgreSQL comparisons](../apps/etl/tests/test_validation_handoff_postgres.py) cover the documented call and the two-part comparison.

**G3-2 — Evidence schemas (P4).** [Contract §4](etl-validation-handoff.md#4-both-evidence-schemas-g3-2-p4) maps `pipeline-v1` to `date-outcome-v1` and `interpretation-v2` to `interpretation-outcome-v2`. Check the version before starting a run, including an import with zero batches. A false result from `uses_row_conversion` alone cannot establish legacy support. Refuse an unknown version with `TRANSFORMATION_VERSION_NOT_SUPPORTED`. For a supported version, a row with unexpected evidence fails the run at that position with `EVIDENCE_SCHEMA_UNEXPECTED` (§8.4). The [legacy and current PostgreSQL cases](../apps/etl/tests/test_validation_handoff_postgres.py) exercise both schemas.

**G3-3 — Cancellation (P5).** Apply `BusinessRules().apply(typed)` to the G3-1 result and read its nullable `is_cancellation` marker. If the invoice is missing or unreadable, mark R06 `NOT_ASSESSED` and point `blocked_by` to the R03 or R01 invoice finding respectively. R06 adds no finding in either case. The [cancellation case](../apps/etl/tests/test_validation_handoff.py) verifies the untrimmed uppercase-C convention and missing markers against [contract §5](etl-validation-handoff.md#5-the-cancellation-rule-g3-3-p5).

**G3-4 — Possible duplicates (P6).** Use [contract §6](etl-validation-handoff.md#6-the-duplicate-key-encoding-g3-4-p6) and the [accepted key rule and evidence](etl-row-key-proposal.md#137-step-c-corrections-2026-12-07). Only `etl.row_keys.iter_row_keys` supplies R07 digests. The eight staged forms define equality. Excel can round a numeric identifier before staging, so equal source cells can produce different digests. The tracker reports observable precision risks by field and batch. Both rows stay in the import. Volume 5 uses the public ETL calls in C8 throughout and never reparses the snapshot.

## 4. Definitions and counting model

### 4.1 Terms

| Term | Meaning |
| --- | --- |
| **Check** | One rule applied to one row, for example "unit price is not negative". |
| **Check inputs** | The fields a check reads. Each check in §5 lists them. |
| **Trustworthy input** | A field with no R01 (unreadable) and no R04 (missing) finding on that row; for the invoice, also no R03 finding. |
| **Row check result** | For each (row, check), exactly one of: `PASSED`, `FLAGGED`, `NOT_ASSESSED`; for R07 only, `PASSED` or `POSSIBLE_DUPLICATE`. |
| **Field finding** | One problem on one field of one row, for a `FLAGGED` row check result. A `FLAGGED` result has one or more field findings. |
| **Affected row** | A row whose result for a check is `FLAGGED`. A row is counted once per check, however many of its fields are flagged. |
| **Assessed** | `PASSED` or `FLAGGED`. |
| **Not assessed** | At least one input of the check is not trustworthy. The result names each blocking finding (check and field). A not-assessed result is never a finding and never a second count of the blocking problem. |
| **Fault** | A field finding. Every field finding is a fault: the source value is wrong, missing or contradictory. |
| **Possible duplicate** | A later row whose `row-key-v1` digest matches an earlier row in this import (§5.4). R07 records the first occurrence and the basis of the match. |
| **Publication hold** | A row code that stops the row being published (`HELD_…`). It blocks publication; it never deletes or edits the row. |
| **Classification result** | For each (row, classification X01/X02): `EXCLUDED`, `NOT_EXCLUDED` or `NOT_ASSESSED` (an input is not trustworthy). |
| **Classified as non-product** (or as unidentified customer) | The row's X01 (or X02) result is `EXCLUDED`. This is a fact about the row, counted for every row, held or not. |
| **Analysis exclusion** | A classification code for a legitimate transaction that is left out of named analyses (`EXCLUDED_…`). It is not a fault. |
| **Excluded from an analysis (would otherwise pass)** | The row has no hold, but one of that analysis's exclusion codes applies. A held row is never in this count (§4.2 rule 8). |
| **Passes Volume 5 policy checks** | For publication: the row has no Volume 5 hold. For an analysis: no hold and none of that analysis's exclusions (§6). It is **not** a statement of warehouse compatibility. |

### 4.2 Counting rules

1. **Affected rows and field findings are counted separately.** For each check the report gives both: affected rows and field findings. A sale with an unreadable quantity and an unreadable price is 1 affected row for R01, 2 field findings and 1 `HELD_TYPE_UNRESOLVED` hold. A sale missing its stock code, quantity and price is 1 affected row for R04, 3 field findings and 1 `HELD_VALUE_MISSING` hold.
2. **One problem, one finding.** An unreadable field is one R01 finding. Checks that need that field are `NOT_ASSESSED`, citing it, never a second finding. The same applies to a missing value (R04) and a blank invoice (R03).
3. **Five separate counts, never added together:**
   - **faults**: field findings per check and field, and affected rows per check; overall, rows with at least one finding;
   - **holds**: rows per hold code, and rows with at least one hold (a row is held once, however many codes it carries);
   - **exclusions**, in two distinct forms: **classified** rows per code (every row whose classification is `EXCLUDED`, held or not), and, per analysis, rows **excluded, would otherwise pass** (not held, and excluded by at least one of that analysis's codes);
   - **not assessed**: rows per check and per classification that could not be performed;
   - **possible duplicates**: candidate rows, and the earlier rows they link to.

   One row can appear in several counts. A blank invoice is one fault and one hold. A delivery line is one classification and no fault. A row with an unknown timezone is one hold and no fault. R07 adds no fault, hold or exclusion. A repeated sale still contributes to any of those counts established by its other checks.
4. **A pass rate uses only assessed rows:** passed ÷ (passed + flagged), counted in rows. The not-assessed count is always shown next to it, so a check that could not run on many rows never looks clean. **When no row was assessed, the report shows "No rows assessed"** and stores no rate (`null`), never 0% or 100%. The same applies to every dataset rate (§5.5).
5. **Every check accounts for every row:** passed + flagged + not assessed = rows in the import (for R07: passed + possible duplicate = rows). Every classification does the same with its three results. Every staged row has exactly one policy-status record.
6. **Holds stack:** a row records every hold that applies (policies §3).
7. **A classification is not assessed only on a held row.** Its inputs (stock code, customer ID) can only be untrustworthy through R01 or R04, which both hold the row. So a per-analysis result is never computed from an undecided classification. A test enforces this invariant.
8. **Each row is counted once per analysis.** For publication and for each analysis, every row is in exactly one of three buckets: **passes**, **held** (one or more holds, whatever its classifications), or **excluded, would otherwise pass**. Passes + held + excluded = rows in the import. A row with both a hold and an exclusion is counted once, as held, and its stored record keeps both reasons (§4.5).
9. **An import with zero rows completes**, whether Volume 4 sealed it with one empty batch (a header-only CSV) or with zero batches (a header-only XLSX selection). All row, finding, hold, exclusion, not-assessed and possible-duplicate counts are 0; every pass rate and dataset rate is `null` and shown "No rows assessed"; each dataset rate check is `NOT_ASSESSED`. Reconciliation passes when the sealed receipt and the staged count both equal 0, and the batches read equal the receipt's staged batches (1 or 0) (§4.4 E8).

### 4.3 Worked example

Profile `pk-presentation` v1. Six rows of one import:

| Row | Data | Check results | Field findings | Holds | Classification |
| --- | --- | --- | --- | --- | --- |
| A | Normal sale, customer `PKC-000123` | All `PASSED` | 0 | — | — |
| B | Walk-in shirt sale, blank customer ID | All `PASSED` | 0 | — | `EXCLUDED_UNIDENTIFIED_CUSTOMER` |
| C | `DELIVERY` fee line, customer `PKC-000123` | All `PASSED` | 0 | — | `EXCLUDED_NON_PRODUCT` |
| D | Price `Rs. 1,250` | R01 `FLAGGED` (`unit_price` / `PRICE_UNPARSEABLE`); R05 `NOT_ASSESSED`, blocked by R01 `unit_price` | 1 | `HELD_TYPE_UNRESOLVED` | — |
| E | Price `-1250` | R05 `UNIT_PRICE_NEGATIVE` `FLAGGED` | 1 | `HELD_PRICE_NEGATIVE` | — |
| F | Invoice `"   "`, quantity −1 | R03 `INVOICE_NUMBER_REQUIRED` `FLAGGED`; R06 `NOT_ASSESSED`, blocked by R03 `invoice_no` | 1 | `HELD_INVOICE_MISSING` | — |

**Counts:**
- Faults: 3 field findings on 3 affected rows (R01: 1 row, 1 finding; R03: 1 row, 1 finding; R05: 1 row, 1 finding).
- Holds: 3 rows held (D, E, F), one per code.
- Classified, per code: `EXCLUDED_NON_PRODUCT` 1 row (C); `EXCLUDED_UNIDENTIFIED_CUSTOMER` 1 row (B).
- Excluded, would otherwise pass, per analysis: **product demand excludes 1 row** (C, the delivery fee); **customer value excludes 2 rows** (B, the walk-in shirt sale, and C, the delivery fee).
- `UNIT_PRICE_NEGATIVE`: 4 passed (A, B, C, F), 1 flagged (E), 1 not assessed (D), so the pass rate is 4 ÷ 5 = 80%, shown as "80% of 5 assessed, 1 not assessed". It is never 4 ÷ 6, and row D is never counted twice.

**Buckets (§4.2 rule 8):**

| Use | Passes | Held | Excluded, would otherwise pass | Total |
| --- | --- | --- | --- | --- |
| Publication | 3 (A, B, C) | 3 (D, E, F) | 0 | 6 |
| Product demand | 2 (A, B) | 3 (D, E, F) | 1 (C) | 6 |
| Customer value | 1 (A) | 3 (D, E, F) | 2 (B, C) | 6 |

None of this says the rows fit the warehouse; Volume 6 checks that before publication.

### 4.4 Further examples

Each example is a separate small import, so the §4.3 figures are unchanged.

| # | Data | Expected result |
| --- | --- | --- |
| E1 | Quantity `two`, price `Rs. 1,250` | R01 `FLAGGED`: **1 affected row, 2 field findings** (`quantity` / `QUANTITY_UNPARSEABLE`, `unit_price` / `PRICE_UNPARSEABLE`). **1 hold**, `HELD_TYPE_UNRESOLVED`. R05 not assessed (blocked by R01 `unit_price`); R06 not assessed (blocked by R01 `quantity`). |
| E2 | Stock code `"  "`, quantity empty, price empty (columns present) | R04 `FLAGGED`: **1 affected row, 3 field findings**. **1 hold**, `HELD_VALUE_MISSING`. R05, R06 and X01 not assessed, each citing the R04 finding on its input. |
| E3 | Excel invoice stored as the number `123.5`, quantity −1 | R01 `FLAGGED` (`invoice_no` / `IDENTIFIER_NON_INTEGRAL`); hold `HELD_TYPE_UNRESOLVED`. R03 `PASSED`: the raw invoice is present, not blank. **R06 `NOT_ASSESSED`**, blocked by R01 `invoice_no`: without a readable invoice the cancellation rule cannot run, so the negative quantity is neither a sign conflict nor a valid return. No sign-conflict finding. |
| E4a | Excel customer ID stored as the number `12346.5` | R01 `FLAGGED` (`external_customer_id` / `IDENTIFIER_NON_INTEGRAL`); hold `HELD_TYPE_UNRESOLVED`. **X02 `NOT_ASSESSED`**: the customer is unreadable, not absent, so the row is not classified as an unidentified customer. |
| E4b | Walk-in sale, customer ID cell genuinely blank (empty, null or only spaces) | No finding, no hold. **X02 `EXCLUDED`** (`EXCLUDED_UNIDENTIFIED_CUSTOMER`). Passes the Volume 5 policy checks for publication and product demand; for customer value it is excluded, would otherwise pass. |
| E5 | Invoice of 33 characters, everything else normal | No finding, no hold. **Passes the Volume 5 policy checks** for publication and both analyses. The warehouse's `invoice_no` holds at most 32 characters, so this row is not publishable as it stands. **Volume 6 must check warehouse compatibility before publication**; the report says so (§9.2). |
| E6 | Date `2025-02-30 10:00:00`, price `-1250` (the §3.2 P3 example) | R02 `FLAGGED` (`invoice_date` / `INVALID_CALENDAR_DATE`) and R05 `FLAGGED` (`unit_price`): **1 affected row for each check, 2 field findings in total.** Holds `HELD_DATE_UNRESOLVED` and `HELD_PRICE_NEGATIVE`. Depends on G3-1. |
| E7 | Two identical rows P and Q: same invoice, date and minute, stock code, quantity, price, customer and country (a customer may genuinely buy the same item twice) | Both rows stay staged and both are validated. Q is `POSSIBLE_DUPLICATE`, linked to P; P is `PASSED`. **0 faults, 0 holds, no exclusion.** Both pass the Volume 5 policy checks, and product demand counts both. The report lists Q as a possible duplicate for review (§9.2). |
| E8 | A valid import with the correct headers and **zero data rows**, in either form Volume 4 completes (`apps/etl/tests/test_ingestion_completion.py`): **(a)** a header-only CSV, sealed with **one empty batch** (`test_header_only_csv`: 1 source batch, 0 staged, 0 SAFE, 0 UNRESOLVED); **(b)** an XLSX selection whose only sheet has a header and no rows, sealed with **zero batches** (`test_excel_coverage` with the selection `("Empty",)`: the sheet is verified with 0 rows and 0 batches). | In both forms the run reaches `COMPLETE`. DS01 passes: receipt rows 0 = staged rows 0, and the batches read (1 for the CSV, 0 for the XLSX) equal the receipt's staged batches. Every row, finding, hold, classification, not-assessed and possible-duplicate count is 0; every bucket is 0. Every per-check pass rate is `null`, shown "No rows assessed". DS02 (blank-customer share) and DS03 (each fault rate) are `NOT_ASSESSED` with a `null` measured value, shown "No rows assessed". |

### 4.5 Worked example: overlapping counts on a UCI `B` line

Profile `uci-online-retail-ii` v2, non-product list v2. Stock code `B` ("Adjust bad debt") is on lists v1 and v2. All five negative prices in the UCI file are on this code (Volume 4.1 inspection; `docs/etl-source-profiles.md` §3). One such row, as an illustration:

| Field | Value |
| --- | --- |
| Stock code | `B` |
| Unit price | −53,594.36 (the file's lowest price, Volume 4.1 inspection) |
| Quantity | 1 |
| Invoice | Does not start with `C` (illustrative) |
| Date | Readable, `UTC_NORMALIZED` under profile v2 |
| Customer ID | Present (illustrative: the recorded documents do not give the `B` rows' customer IDs) |

**Results on the row:**
- R05 `FLAGGED`: one field finding (`unit_price`). R06 `PASSED` (positive quantity on a non-`C` invoice). Every other check `PASSED`.
- Hold: `HELD_PRICE_NEGATIVE`.
- X01: `EXCLUDED` (classified as non-product). X02: `NOT_EXCLUDED`.
- Stored policy status: holds `[HELD_PRICE_NEGATIVE]`; exclusions `[EXCLUDED_NON_PRODUCT]`; all three `passes_v5_…` flags false. **Both reasons are kept.**

**Its contribution to each count:**

| Count | Contribution |
| --- | --- |
| R05: affected rows / field findings | +1 / +1 |
| Rows held with `HELD_PRICE_NEGATIVE`; rows with at least one hold | +1; +1 |
| Classified as non-product (`EXCLUDED_NON_PRODUCT`, per code) | +1: it is one of the 6,014 rows under list v2 |
| Publication: passes / held / excluded, would otherwise pass | 0 / **+1** / 0 |
| Product demand: passes / held / excluded, would otherwise pass | 0 / **+1** / 0 |
| Customer value: passes / held / excluded, would otherwise pass | 0 / **+1** / 0 |

Within each analysis the row is counted once, as held, not also as excluded. It still counts once in the non-product classification. That is why the accepted UCI reference counts (6,000 under list v1, 6,014 under list v2) are classification counts, which include held rows, and are unchanged by this model (§13).

**How the report tells the two apart:** "Classified as non-product: 6,014 (includes held rows)" is a classification count. "Product demand — excluded, would otherwise pass" counts only rows with no hold, so on UCI it is lower than 6,014 by every non-product row that is also held, including the five `B` rows. If Volume 6 later repaired this row's price and its hold cleared, it would move from "held" to "passes" for publication, and to "excluded, would otherwise pass" for both analyses.

If the customer ID were blank, X02 would also be `EXCLUDED`. The row would still be counted once per bucket, as held.

## 5. Check catalogue, `rules-v1.1`

C1 introduced `rules-v1.1` on 2026-12-16 because X01 now matches the trimmed, typed stock code, keeping the earlier raw-input definition intact for historical runs.

### 5.1 Row checks (Pydantic)

"Not assessed when" is always "an input is not trustworthy" (§4.1); the column names the inputs.

| ID | Check code | Inputs | Flagged when | Not assessed when | Hold | Fault type (`core.FaultType`) | Serves |
| --- | --- | --- | --- | --- | --- | --- | --- |
| R01 | `VALUE_UNREADABLE` | The row's conversion evidence | The row's Gate 4 evidence lists one or more fields in `conversion_issues`. One field finding per listed field; the detail is the ETL reason code, for example `PRICE_UNPARSEABLE` or `IDENTIFIER_NON_INTEGRAL`. Under `date-outcome-v1` it is always `PASSED`, because such ingestions cannot complete with an unreadable value. | Never | `HELD_TYPE_UNRESOLVED` (once per row) | `TYPE_ERROR` | FR-12 |
| R02 | `DATE_UNRESOLVED` | Date evidence | The date evidence has an `issue_code`. The detail is that code, for example `DATE_ONLY`. | Never | `HELD_DATE_UNRESOLVED` | `FORMAT_INCONSISTENCY` | FR-12 |
| R03 | `INVOICE_NUMBER_REQUIRED` | Raw `invoice_no` | The raw invoice is null, empty or only whitespace (policies §5). A present but unreadable invoice (E3) is R01, not R03. | Never | `HELD_INVOICE_MISSING` | `MISSING_VALUE` | FR-12, FR-18 |
| R04 | `REQUIRED_VALUE_MISSING` | Raw `stock_code`, `quantity`, `unit_price` | The column is present but the cell is empty: null for quantity and price; null, empty or only whitespace for stock code (FR-06 passes this to record-level validation). One field finding per empty field. | Never | `HELD_VALUE_MISSING` (new, decision D3; once per row) | `MISSING_VALUE` | FR-06, FR-12 |
| R05 | `UNIT_PRICE_NEGATIVE` | Typed `unit_price` (G3-1) | The typed price is below 0. Zero is allowed. | `unit_price` has an R01 or R04 finding | `HELD_PRICE_NEGATIVE` (new, D3) | `RANGE_VIOLATION` | Business rule; FR-12 |
| R06 | `SIGN_CONFLICT_UNEXPLAINED` | Typed `quantity`, typed `invoice_no` (G3-1), cancellation rule (G3-3) | Negative quantity on a non-`C` invoice, or positive quantity on a `C` invoice (policies §5) | `quantity` has an R01 or R04 finding, or `invoice_no` has an R01 or R03 finding | None: a sign conflict does not by itself hold the row | `RANGE_VIOLATION` (D6) | FR-14 |

**Negative quantity alone is never a fault.** Returns are legitimate (AGENTS.md business rules). **Being on a non-product list exempts a row from no check** (policies §7.1): the UCI `B` row of §4.5 is both a price finding and a non-product line.

### 5.2 Classifications (no findings)

| ID | Code | Inputs | Excluded when | Not assessed when | Effect |
| --- | --- | --- | --- | --- | --- |
| X01 | `EXCLUDED_NON_PRODUCT` | Typed `stock_code`, trimmed (G3-1 converter output), and the pinned non-product list for the import's source profile (§8.5). Using the converted code keeps the classification consistent when different batches read the same code as a number or as text. | The trimmed stock code exactly matches a code on the list (case-sensitive). UCI v1: 23 codes; UCI v2: 28 codes; presentation v1: `DELIVERY`, `COD-FEE`. | `stock_code` has an R01 or R04 finding | Left out of product demand and customer value (policies §7.1) |
| X02 | `EXCLUDED_UNIDENTIFIED_CUSTOMER` | Raw `external_customer_id` | The raw customer ID is genuinely blank: null, empty or only whitespace (E4b) | `external_customer_id` has an R01 finding: unreadable is not blank (E4a) | Left out of customer value only. Still counts in product demand (FR-20). Never pooled into one "guest" customer (policies §7.2). |

### 5.3 Hold without a fault

| ID | Code | Condition | Effect |
| --- | --- | --- | --- |
| H01 | `HELD_TIMEZONE_UNKNOWN` | Date evidence `timezone_status = TIMEZONE_UNKNOWN` | A hold without a fault: the source profile documents no timezone (policies §4) |

### 5.4 Possible duplicates, R07 (not a fault)

| Item | Rule |
| --- | --- |
| Check code | `POSSIBLE_DUPLICATE` |
| Inputs | Pass the reconstructed batch and the ingestion's `source_kind` to `etl.row_keys.iter_row_keys`. Use each `RowKey.position`, 32-byte `digest` and `unconfirmed` marks. SER-v1 and `content_hash` serve staging integrity. |
| Candidate when | An earlier row in the same run has the same digest. Process in ascending batch number, then zero-based position. |
| Link | Link every candidate to the first occurrence, including across chunks and batches. For three matches the second and third both link to the first. |
| Basis | Combine the first row's marks with the candidate's marks. Store each distinct `(field, reason)` once. An empty set means `CONFIRMED`. Otherwise use `NOT_CONFIRMED` and list the affected fields with `spelling` or `precision` reasons. |
| Rows kept | Both rows stay staged and both are validated normally by every other check. Nothing is removed or merged. |
| Effect on counts | **None.** A candidate adds no fault, no hold and no exclusion. It never changes whether a row passes the Volume 5 policy checks. |
| Fault type | None. Whether a candidate is an error is decided in Volume 6, with the owner's overlapping-exports decision (policies §10). |
| Report | A separate "Possible duplicates — for review, not faults" section (§9.2). |

A confirmed match means that staged forms agree at the resolution of `row-key-v1`. Even a confirmed match can represent a genuine second purchase (E7). If two digests differ, a reading or precision notice alone cannot create a link. The report describes the uncertainty without counting an extra candidate.

### 5.5 Dataset checks (Great Expectations)

| ID | Check | Result |
| --- | --- | --- |
| DS01 | **Reconciliation.** Rows read equal the sealed receipt's row count (0 = 0 passes for an empty import); every batch's positions appear exactly once; every row has exactly one interpretation result; for every row, the non-date conversion issues from the G3-1 path equal the stored `conversion_issues`, and, checked separately, the stored date outcome agrees with the row's overall outcome (§3.3); every candidate links to an earlier row. | A failure means a broken hand-off, not bad data. The run fails (`HANDOFF_RECONCILIATION_FAILED`, §8.4), and no counts are published. |
| DS02 | **Blank-customer share**: X02 `EXCLUDED` rows ÷ rows is at or below the threshold (D8). With zero rows: `NOT_ASSESSED`, `null`, "No rows assessed". | A dataset warning; changes no row |
| DS03 | **Fault rate per check**: affected rows ÷ assessed rows, for R01–R06, is at or below the threshold (D8). With no assessed rows: `NOT_ASSESSED`, `null`, "No rows assessed". | A dataset warning; changes no row |

Dataset warnings are reported with the run. They never hold rows. `NOT_ASSESSED` is not a warning.

## 6. Volume 5 policy status per row

| Use | A row passes the Volume 5 policy checks when |
| --- | --- |
| Publication | It has no Volume 5 hold |
| Product demand (FR-21) | No hold, and not `EXCLUDED_NON_PRODUCT` |
| Customer value (FR-22) | No hold, not `EXCLUDED_NON_PRODUCT`, and not `EXCLUDED_UNIDENTIFIED_CUSTOMER` |

A row that does not pass is reported, per use, as **held** or as **excluded, would otherwise pass**, never both (§4.2 rule 8). Its stored record keeps every hold and every classification.

This matches the policies' `ELIGIBLE` code (policies §3): no hold applies, and the row can be published **once the Volume 5 and Volume 6 conditions are met**.

**What it does not mean.** Passing the Volume 5 policy checks says nothing about warehouse compatibility. A 33-character invoice passes every Volume 5 check and still exceeds the warehouse's 32-character limit (E5). **Volume 6 must verify warehouse compatibility before publication**, and must refuse or repair a row that fails it. Volume 5 reports; Volume 6 enforces and publishes.

The stored flags (§8.1), the report (§9.2) and the examples all use this wording. The words "eligible" and "usable" are not used for Volume 5 results.

Revenue reporting is not decided (policies §10); Volume 11 decides.

## 7. Tracing a finding to its original row

Every field finding, not-assessed result and possible duplicate records:

| Field | Meaning |
| --- | --- |
| `staged_record_id` | The `StagingRecord` holding the raw row |
| `ingestion_id`, `batch_number`, `position` | The positional identity (Volume 4 lineage) |
| `source_name` | The file name or worksheet, as staged |
| `field` | The canonical field checked (field findings only) |
| `input_value` | The raw staged value, exactly as `load_source_batch` returns it, in a type-preserving form (null stays null; `"   "` stays three spaces) |
| `check`, `detail` | The check code and, where relevant, the ETL reason code |
| `blocked_by` | For not assessed: each blocking (check, field) |
| `first_staged_record_id` | For an R07 candidate, the earliest staged record with the same digest in this run |
| `duplicate_basis`, `unconfirmed_fields` | For R07, the basis of the match and the combined field and reason pairs from §5.4 |
| `run_id` | The run, which records every pinned input (§8.2) |

The original file location follows from these: for CSV, data row = `batch_number × batch_size + position`; for XLSX, the sheet and row (presentation spec §7). The sealed proof's snapshot digest identifies the exact original file.

## 8. Data model and run lifecycle (`apps/validation`)

### 8.1 Records

| Record | Purpose | Key fields |
| --- | --- | --- |
| `ValidationRun` | One validation of one import under one set of pinned inputs | ingestion (protected link); `input_digest` and the pinned inputs of §8.2; status (`RUNNING`, `COMPLETE`, `FAILED`); failure reason code and location (§8.4); claim token and lease expiry; start and finish times; row count; summary JSON with all §4.2 counts (written only on completion); summary digest |
| `RowCheckResult` | One per (run, row, check) that is not `PASSED`. `PASSED` is not stored; it follows from the counts. | run, staged record, batch, position, source name, check, status (`FLAGGED`, `NOT_ASSESSED`, `POSSIBLE_DUPLICATE`), `blocked_by`, `first_staged_record_id`, `duplicate_basis` (`CONFIRMED` or `NOT_CONFIRMED` for R07 candidates, otherwise null) and `unconfirmed_fields` (a list of field and reason pairs, empty for a confirmed match or other checks). Unique on (run, staged record, check). |
| `FieldFinding` | One per field of a `FLAGGED` result | the row check result, field, `input_value`, detail, fault type. Unique on (run, staged record, check, field). |
| `RowPolicyStatus` | Exactly one per staged row | run, staged record, batch, position; holds (list); classifications `EXCLUDED` (list); classifications not assessed (list); the three flags `passes_v5_publication_checks`, `passes_v5_product_demand_checks`, `passes_v5_customer_value_checks`; `duplicate_key` (the 32-byte R07 digest); `duplicate_of` (the first staged record for a repeat, null for a first occurrence) and the row’s own key marks for comparison with later chunks. Unique on (run, staged record). |
| `DatasetCheckResult` | One per dataset check | run, check, status (`PASSED`, `WARNING`, `FAILED`, `NOT_ASSESSED`), measured value (`null` when not assessed), threshold |

For R07 the policy link and the check result identify the same first record. A first occurrence can carry key marks even though it has no R07 check result. Retain its marks for future matches, including those in later batches. The completed summary stores both notice lists so a reused run returns the original warnings.

The unique constraints make a finding saved twice impossible in the database; T9 also checks for it independently (§12). A run that never starts (a refusal, §8.4) leaves no record of any kind.

### 8.2 Pinned inputs and reuse

Every input that can change a run's answer is resolved and pinned **before the first row is read**:

| Input | Pinned as |
| --- | --- |
| The import | ingestion id, proof binding digest and sealed `receipt_digest` |
| Rules | `rules-v1.1` and the digest of its definitions. The historical `rules-v1` keeps its original digest and is refused for new runs with `UNKNOWN_VERSION`. |
| Hand-off and duplicate keys | Contract version `etl-validation-handoff-v1` (C11) and key version `row-key-v1` from `etl.row_keys.ROW_KEY_VERSION` |
| Source profile | profile name and version, identified from the import (§8.5) |
| Non-product list | owning profile, list version, and the digest of its codes; it must be permitted for the import's profile (§8.5) |
| Dataset thresholds | thresholds version (D8 values) and their digest |

- **Registries.** Source profiles, rules, non-product lists and thresholds are code-defined, append-only registries in `apps/validation`, each entry with a digest of its content, like `ROW_CONVERSION_VERSIONS` in Gate 4. Once used, a version keeps its meaning permanently. The profile and list entries copy the owner-approved forms and lists in `docs/etl-source-profiles.md`; a test pins them. Lists have no runtime form today (source profiles §1.2), so Volume 5 adds one.
- **Resolution.** A request may name each version or leave it to its default. Defaults are resolved once, at request time, and stored. The run uses only its stored inputs; it never re-reads a default during the run. At completion it re-checks each registry digest and fails if any differs (`REGISTRY_DIGEST_CHANGED`).
- **`input_digest`** is a SHA-256 of all pinned inputs in a fixed order. Two requests with the same resolved inputs have the same digest.

**Reuse and new results:**
1. **An identical request reuses the completed result.** If a `COMPLETE` run exists for (ingestion, `input_digest`), the request returns it and writes nothing.
2. **A changed input gives a new result.** A different permitted list, rules version or threshold version gives a different `input_digest`, so a new run is created. The earlier run is kept, unchanged and readable by its id.
3. **Results are written once and never changed.** A failed run is kept as `FAILED`; it is never edited, deleted or resumed.

**Acceptance case (UCI):** validating one fresh UCI ingestion with non-product list v1 gives 6,000 rows classified `EXCLUDED_NON_PRODUCT`. Validating it again with list v2 creates a second run with 6,014. The first run still reads 6,000, with its summary digest unchanged. Repeating the list v2 request returns the second run's id and creates no records (T15a).

### 8.3 Simultaneous requests

- A partial unique constraint allows at most one run in `RUNNING` or `COMPLETE` per (ingestion, `input_digest`). Creating the run is the only way to start one.
- **Two simultaneous identical requests:** exactly one creates the run. The other hits the constraint, reads the existing run and returns its status: the result if `COMPLETE`, or "in progress" with the run id if `RUNNING`. It starts nothing, writes nothing and never waits on the other's transaction to read partial rows.
- **Two simultaneous requests with different inputs** run independently, as separate runs.
- **Readers see only `COMPLETE` runs.** Every read goes through one read service that filters on status. Rows written by a `RUNNING` or `FAILED` run are never returned, counted or reported.

### 8.4 Run lifecycle: refusals, failures and retry

**Refused before a run (nothing is written).** These prerequisites can be checked from the request, the registries, and the ingestion and proof records, without reading any row:

| Refusal code | Cause |
| --- | --- |
| `INGESTION_NOT_COMPLETE` | The ingestion is not `COMPLETE`, or its proof is not sealed (for example an `OPEN` ingestion) |
| `SOURCE_NOT_SUPPORTED` | A PostgreSQL-source ingestion, or any source other than CSV/XLSX |
| `TRANSFORMATION_VERSION_NOT_SUPPORTED` | The bound transformation version's evidence schema is not one Volume 5 reads (P4) |
| `PROFILE_NOT_REGISTERED` | The bound date profile matches no registered source profile, or more than one (§8.5) |
| `LIST_NOT_FOR_PROFILE` | The requested non-product list belongs to another source profile (§8.5) |
| `LIST_VERSION_NOT_PERMITTED` | The requested list version is not permitted for the import's profile (§8.5) |
| `UNKNOWN_VERSION` | A requested rules, threshold or contract version is unknown, or the rules version is retired |

The caller gets the refusal code. No `ValidationRun` and no other record is created.

**Failed during a run.** Some problems can only be found when the rows are read. The service does **not** pre-scan later batches: a problem in batch 2 is found when batch 2 is read, after batch 1's results are already written to the `RUNNING` run. When that happens:
- the run is set `FAILED` with a controlled failure code and its location (batch number and position), never a raw value;
- the rows already written stay attached to the failed run, invisible to every reader (§8.3), and are never reused;
- no summary is written and no final counts are published; the report for a failed run states only the run, its pinned inputs, its status and the failure (§9.2).

| Failure code | Cause |
| --- | --- |
| `EVIDENCE_SCHEMA_UNEXPECTED` | A row's stored evidence does not match the schema the bound version requires (P4) |
| `HANDOFF_RECONCILIATION_FAILED` | Reconciliation fails because a position or result is missing or repeated, counts or evidence disagree, or a duplicate link is inconsistent. The row stage also uses this code when it cannot compute a row key from staged input (`RowKeyError`). No final counts are published. |
| `REGISTRY_DIGEST_CHANGED` | A pinned registry entry's digest changed during the run |
| `LEASE_EXPIRED` | The run's lease expired and another request took over (below) |
| `INTERNAL_ERROR` | Any other error; the exception class is recorded, never a raw value |

**Claims and leases.**
- Each run holds a **claim token** and a **lease**, renewed after every write chunk (§10 N3). Every write and the final completion are conditional on the run still being `RUNNING` with that token.
- Writes commit one chunk at a time, so memory and transactions stay bounded. Partial rows stay invisible because the run is not `COMPLETE`.
- **Completion is one transaction:** reconcile every §4.2 total, write the summary and its digest, and set `COMPLETE`, conditional on the token. Any error before it sets `FAILED`.
- **Retry after an interruption** (a crash, a lost connection): a new identical request finds the `RUNNING` run. If its lease has expired, it sets that run `FAILED` (`LEASE_EXPIRED`) with a conditional update, then starts a new run with a new token. If the lease has not expired, it returns "in progress".
- A worker from the abandoned run that wakes up later fails its next conditional write, so it can never complete or add to a run it no longer owns.
- **Retry after a failure:** an identical request after a `FAILED` run starts a new run. A failure caused by the stored data, such as `EVIDENCE_SCHEMA_UNEXPECTED`, will repeat while the data and inputs are unchanged; each failed run is kept.
- The lease lasts 10 minutes and is renewed after every committed write chunk (D13).

### 8.5 Source profiles and their non-product lists

**The import's source profile is read from the import, never chosen by the request.** The bound attempt's configuration records its date profile: name, date order, timezone and provenance (`apps/etl/attempt_config.py`), read through a C8 function. Volume 5's profile registry holds each owner-approved runtime form from `docs/etl-source-profiles.md`. The import's profile is the single registry entry whose four fields equal the bound ones. No match, or more than one, is refused (`PROFILE_NOT_REGISTERED`).

| Registered profile | Bound date profile (all four fields must match) | Permitted non-product lists | Default list |
| --- | --- | --- | --- |
| `uci-online-retail-ii` v2 | name `uci-online-retail-ii`, date order none, `Europe/London`, the recorded provenance (source profiles §3) | UCI v1 (23 codes, 6,000 rows) and UCI v2 (28 codes, 6,014 rows) | UCI v2 |
| `pk-presentation` v1 | name `pk-presentation`, `DMY`, `Asia/Karachi`, the recorded provenance (source profiles §4; the same form `scripts/run_presentation_ingestion.py` binds) | presentation v1 (`DELIVERY`, `COD-FEE`) | presentation v1 |

**Rules:**
1. Every non-product list belongs to exactly one profile name. Its registry key is (profile name, list version).
2. A request that names no list gets its profile's default, resolved and pinned at request time (§8.2).
3. A request that names a list owned by another profile is refused (`LIST_NOT_FOR_PROFILE`), and one that names a version its profile does not permit is refused (`LIST_VERSION_NOT_PERMITTED`). Both happen **before a run is created**, so nothing is written.
4. A new list version is a new registry entry, added to its profile's permitted versions with owner approval. Existing entries never change.
5. The recorded legacy UCI run bound the default `unconfigured` profile, so it matches no entry and is refused. Validating UCI needs the fresh ingestion of D9, bound with the `uci-online-retail-ii` v2 form above.

**Acceptance cases:**
- **UCI:** the same fresh UCI import may be validated with list v1 or list v2. The classified totals are 6,000 and 6,014, and both runs are kept (§8.2; T15a).
- **Pakistani presentation import:** a request for `uci-online-retail-ii` list v2 is refused with `LIST_NOT_FOR_PROFILE` before any `ValidationRun` exists. The same import validated with its default list, presentation v1, classifies a `COD-FEE` row as `EXCLUDED_NON_PRODUCT` (T20).

## 9. Processing and report

### 9.1 Processing

1. **Pre-run checks, no writes** (§8.4 refusals): the ingestion and proof (C1); the source type; the bound transformation version and its expected evidence schema (P4); the source profile (§8.5); the list and the other requested versions.
2. Resolve and pin the inputs (§8.2). Return an existing `COMPLETE` run if one matches. Otherwise create the `RUNNING` run (§8.3).
3. For each batch in staged order, as it is read:
   1. load the raw rows (C2) and join the interpretation results by position (C3);
   2. check every row's evidence against the expected schema; on a mismatch, fail the run with `EVIDENCE_SCHEMA_UNEXPECTED` and stop (§8.4);
   3. use the documented D15(a) call and reconcile conversion issues and date outcomes as specified in §3.3 (DS01).
   4. apply R01–R06, X01, X02 and H01, with not-assessed handling;
   5. process R07 in position order through `iter_row_keys` (§10 N3). Add each chunk to one `ReadingTracker` shared by the entire run. Commit the chunk’s results, one `RowPolicyStatus` per row and the lease renewal before requesting another chunk.

   A zero-row import has either one batch with no rows (a header-only CSV) or no batches at all (a header-only XLSX selection); in both cases the loop writes nothing.
4. Run DS01–DS03.
5. Complete in one transaction (§8.4). On any error, mark the run `FAILED` with its failure code.

### 9.2 Report (JSON, outside the repository)

The report never contains raw values or customer identifiers; those are only in the database findings (N5).

**For a `COMPLETE` run** it contains:
- the run id, status and every pinned input with its digest, including the source profile and the non-product list;
- **per check:** affected rows, field findings (per field), passed, not assessed, and the pass rate as "P% of N assessed, M not assessed", or "No rows assessed";
- **per classification:** excluded, not excluded, not assessed, under the heading "Classified as non-product (includes held rows)" or "Classified as unidentified customer (includes held rows)";
- **holds:** rows per code, and rows with at least one hold;
- **per use** (publication, product demand, customer value): the three buckets **passes**, **held** and **excluded, would otherwise pass**, with their total equal to the row count, under the heading "Passes Volume 5 policy checks — warehouse compatibility not yet checked (Volume 6)";
- **possible duplicates** with the candidate count, distinct first-row count and the three parts below,
- dataset check results, with "No rows assessed" for any `NOT_ASSESSED` rate.

The possible-duplicate section explains that R07 keeps both sales, adds no fault or hold, and leaves the decision about repeated purchases to Volume 6. Counts cover all candidates. A fixed sample limit applies only to displayed pairs, in staged order. Each position includes its batch number.

1. **Confirmed repeats.** Count `CONFIRMED` candidates and show candidate positions paired with their first occurrences.
2. **Repeats that could not be confirmed.** Count `NOT_CONFIRMED` candidates and show the corresponding pairs with `unconfirmed_fields` from both rows.
3. **Repeats that staging cannot establish.** Report `ReadingTracker.notices()` with the CSV field and its text, number and boolean batches. Report `precision_notices()` with each field and its affected batches, including CSV amounts read as floats even when conversion fails, and precision-marked floats such as long identifiers in CSV or XLSX. Include notices even when no candidate was found. They identify a risk without naming a row pair.

The first two counts sum to the R07 candidate total. Notices contribute to neither count. The section contains positions, field names and reasons only, with no customer identifiers, raw values or digests of individual rows.

**For a `FAILED` run** it contains only the run id, its pinned inputs, the status, the failure code and location, and the statement "No results: the run failed. No counts are published." It contains no counts, findings or buckets.

A refused request produces no run and no report; the caller receives the refusal code.

## 10. Non-functional requirements

| ID | Requirement |
| --- | --- |
| N1 | **Read-only on ETL.** No write to staging, attempts, results or proofs (C9). Tests compare row counts and fingerprints before and after. |
| N2 | **Deterministic.** The same import with the same pinned inputs gives identical results and summary digest. The digest excludes run ids and times. |
| N3 | **R07 uses at most 50,000 keys at a time.** Use `iter_row_keys` with `DUPLICATE_KEY_CHUNK` bounded by `MAX_KEYS_PER_CHUNK`. For each chunk, look up earlier first occurrences and their marks for the current run in one query. Resolve additional matches within the chunk in position order. A partial unique index on (run, `duplicate_key`) where `duplicate_of` is null enforces one first occurrence. Persist results before advancing. Drop all caller-held key references and lookup structures at the boundary. Advancing, exhausting or closing the iterator releases the chunk’s keys. Reading released keys raises `RowKeyError`. Only the chunk’s positions and readings remain accessible. The cap applies to duplicate keys. C2 still materializes one source batch. Record peak traced memory for R07 and process peak memory in the UCI run. |
| N4 | **Speed is measured, not assumed.** On 2026-12-20 the owner set a provisional local ceiling of 2,700 seconds for one fresh, untraced list v2 service call on the same sealed UCI workbook under comparable conditions. Exclude ingestion, tracing, comparisons and reuse. |
| N5 | **Privacy.** Customer identifiers are counted, never printed in logs or reports. Raw values are stored only in the database findings. |
| N6 | **No validation logic in `apps/etl`** (AGENTS.md). Any ETL change the hand-off needs is a separately authorized prerequisite (§3.3), not Volume 5 or Gate 3 work. |

## 11. Acceptance tests

These cases define how the owner will verify Volume 5. The earlier ETL and row-key results establish the baseline for T11.

| ID | Test |
| --- | --- |
| T1 | A unit test for every check and classification: flagged (or excluded), passed and not-assessed paths. |
| T2 | No double counting: an unreadable price gives exactly one finding, and `UNIT_PRICE_NEGATIVE` is not assessed. A blank invoice gives one finding, and the sign check is not assessed. |
| T3 | Reconciliation: for every check, passed + flagged + not assessed = rows; for R07, passed + possible duplicate = rows; for each use, passes + held + excluded = rows; one policy-status record per row; a classification is not assessed only on a held row. |
| T4 | The §4.3 worked example gives exactly: 3 field findings on 3 affected rows; 3 rows held; classified per code, `EXCLUDED_NON_PRODUCT` 1 and `EXCLUDED_UNIDENTIFIED_CUSTOMER` 1; excluded, would otherwise pass, **product demand 1 row (C) and customer value 2 rows (B, C)**; the bucket table of §4.3; and `UNIT_PRICE_NEGATIVE` at "80% of 5 assessed, 1 not assessed". |
| T5 | PostgreSQL: a run on a real bound ingestion leaves every ETL table and fingerprint unchanged. |
| T6 | Re-running with the same pinned inputs creates no new records and returns the same run and summary digest. |
| T7a | **Refused before a run:** an `OPEN` ingestion, a PostgreSQL-source ingestion, an unsupported transformation version (including a zero-batch import), an unregistered bound profile, and an incompatible profile/list request are each refused with their §8.4 code; afterwards no `ValidationRun` or other Volume 5 record exists. |
| T7b | **Failed during a run:** a supported, sealed two-batch import whose batch 1 is valid and whose batch 2 holds a row with an unexpected evidence schema (planted in the test database). The run is `FAILED` with `EVIDENCE_SCHEMA_UNEXPECTED` at batch 2 and that row's position; batch 1's written rows stay attached to the failed run and are invisible to the read service; no summary or final counts exist; the failed-run report has only the §9.2 failure content. The test does not expect the problem to be found before batch 2 is read. |
| T8 | A legacy `date-outcome-v1` ingestion under a registered profile (for example the no-type-fault presentation variant bound with the `pk-presentation` form under a legacy transformation version) validates correctly, and R01 never flags. |
| T9 | **Demo files, row by row** (§12), for the CSV, the XLSX and the no-type-fault variant, including a planted duplicate finding that the comparison must report. |
| T10 | **UCI** (§13). |
| T11 | Recheck P1–P7 with the hand-off suites and the row-key unit, PostgreSQL and presentation cases. Verify that the Volume 5 read path uses the C8 calls. |
| T12 | **Affected rows versus field findings:** example E1 gives R01 1 affected row, 2 field findings, 1 `HELD_TYPE_UNRESOLVED`; example E2 gives R04 1 affected row, 3 field findings, 1 `HELD_VALUE_MISSING`. |
| T13 | **Untrustworthy inputs:** E3 gives the R01 `invoice_no` finding, R03 passed and R06 not assessed, with no sign-conflict finding. E4a gives an R01 customer finding and X02 not assessed; E4b gives X02 excluded with no finding and no hold. |
| T14 | **Policy-check wording:** E5 passes all three Volume 5 policy checks, the stored flags are named `passes_v5_…`, and the report carries the warehouse-compatibility statement. |
| T15 | **Repeatable runs:** (a) the UCI list v1 → v2 case of §8.2 (6,000, then 6,014, the first run unchanged, the repeat reusing the second); (b) two simultaneous identical requests create one run, and the other caller gets the result or "in progress", never partial rows; (c) a run killed mid-import leaves a `RUNNING` run that readers cannot see; after the lease expires, a retry marks it `FAILED` (`LEASE_EXPIRED`) and produces a complete new run with the same summary digest as an uninterrupted run; a late write from the old worker is refused. Part (a) needs the owner's fresh UCI ingestion (D9); (b) and (c) run on PostgreSQL with small imports. |
| T16 | **Genuine repeat purchases:** E7 keeps both rows, links Q to P as a possible duplicate, and gives 0 faults, 0 holds, both rows passing the policy checks, and product demand counting both. |
| T17 | **Impossible date and readable negative price.** Under D15(a), E6 yields R02 and R05 on the same row with both holds. Check the seven non-date fields and the date evidence separately (§3.3). A discrepancy must fail reconciliation and suppress the summary. |
| T18 | **Zero denominator on one check:** an import where every row's price is unreadable shows R05 as "No rows assessed", stores a `null` rate, and DS03 for R05 is `NOT_ASSESSED`. |
| T19 | **Duplicate step cap and first-row links.** With 130,000 rows and a source batch size of 120,000, use `iter_row_keys` and expect chunks of 50,000, 50,000, 20,000 and 10,000. Include a repeat inside the first chunk, batch 0 positions 49,999 and 50,000, positions 10 and 100,010, and batch 0 position 5 repeated at batch 1 position 3. Check one first occurrence per digest, every link and a peak of at most 50,000 live keys including caller-held keys. Verify that advancing, exhaustion and closing release the current keys, access then raises `RowKeyError` and readings remain available. **Basis and notices.** Mark only the first occurrence in one pair and only the candidate in another. Check the stored basis and union of marks across chunks, including both reasons on one field. Check a confirmed pair, a third occurrence, and unequal digests with notices but zero links. Reconcile both candidate counts and verify that reading and precision notices survive result reuse without exposing source values. |
| T20 | **Lists belong to their profile:** a `pk-presentation` import requesting `uci-online-retail-ii` list v2 is refused with `LIST_NOT_FOR_PROFILE`, with no `ValidationRun` created; the same import with its default list, presentation v1, classifies a `COD-FEE` row as `EXCLUDED_NON_PRODUCT`. A UCI import requesting a list version its profile does not permit is refused with `LIST_VERSION_NOT_PERMITTED`. |
| T21 | **Zero sales, both forms:** (a) E8a, a header-only CSV sealed with one empty batch, and (b) E8b, a header-only XLSX selection sealed with zero batches. Each gives a `COMPLETE` run; DS01 passes with 0 = 0 rows and with batches read equal to the receipt's staged batches (1 and 0); every count and bucket is 0; every pass rate is `null` and shown "No rows assessed"; DS02 and each DS03 rate are `NOT_ASSESSED` with a `null` value. |
| T22 | **Overlapping counts:** the §4.5 `B` row gives one R05 finding, `HELD_PRICE_NEGATIVE`, X01 `EXCLUDED`, both reasons in its stored record, +1 to the non-product classification count, and exactly +1 to "held" (and 0 to the other buckets) for publication, product demand and customer value. |

## 12. Demo-file verification, row by row

A matching total is not enough: 100 found against 100 expected can still hide one missed fault and one false alarm, and a comparison of sets alone hides a finding saved twice. For each check, the test builds the expected **multiset** of `(staged row, field, check code, detail)` from the answer key (presentation spec §7). It counts the actual findings the same way, each entry with how many times it was saved, and compares them. It reports separately:
- **missing**: expected but not found;
- **extra**: found but not expected;
- **misplaced**: right check and detail on the wrong row or field;
- **duplicated**: found more than once.

Apply the same comparison to not-assessed results, classifications and possible duplicates, including the first-row link, basis and marks. Any discrepancy fails verification. Plant an extra copy of an actual finding in the comparison input and verify that the comparison reports it even when the set of distinct entries is identical.

The manifest lists planted events and copies. Its `reference_row` points to the original data row, which often has no manifest entry. Use the [presentation layout rules](presentation-dataset-spec.md) for both rows. For CSV use zero-based `data_row // batch_size` and `data_row % batch_size`. For XLSX map every data row to its clean sale year sheet in file order, below one header. Verify this mapping against the workbook and all supplied sheet coordinates before resolving the per-sheet batch and position.

| Manifest code | Expected Volume 5 result |
| --- | --- |
| `QTY_UNPARSEABLE` | R01 `VALUE_UNREADABLE`, `quantity`, detail `QUANTITY_UNPARSEABLE`; R06 not assessed |
| `QTY_FRACTIONAL` | R01, `quantity`, detail `QUANTITY_FRACTIONAL`; R06 not assessed |
| `PRICE_UNPARSEABLE` | R01, `unit_price`, detail `PRICE_UNPARSEABLE`; R05 not assessed |
| `INVOICE_BLANK` | R03 `INVOICE_NUMBER_REQUIRED`, `invoice_no`; R06 not assessed |
| `PRICE_NEGATIVE` | R05 `UNIT_PRICE_NEGATIVE`, `unit_price` |
| `SIGN_CONFLICT_SALE`, `SIGN_CONFLICT_RETURN` | R06 `SIGN_CONFLICT_UNEXPLAINED`, `quantity` |
| `DUPLICATE_ROW` | All 341 copies must be `CONFIRMED` R07 candidates linked to the correct `reference_row`, with empty marks. Report missing, extra, misplaced and repeated links. R07 adds no field finding or hold. |
| `DATE_INVALID`, `DATE_ORDER_CONFLICT`, `DATE_ONLY`, `DATE_UNSUPPORTED` | R02 `DATE_UNRESOLVED`, `invoice_date`, detail `INVALID_CALENDAR_DATE`, `DATE_ORDER_CONFLICT`, `DATE_ONLY` or `UNSUPPORTED_DATE_FORMAT` respectively (spec §6) |
| `NON_PRODUCT` | X01 `EXCLUDED_NON_PRODUCT` under presentation list v1; no finding |
| `PRICE_OUTLIER` | **No Volume 5 finding** (Volume 7) |
| `URDU_DIGITS`, `DATE_SLASH_DMY` | **No finding**: recorded conditions, not faults |
| Guest checkout (not in the manifest) | X02 `EXCLUDED_UNIDENTIFIED_CUSTOMER` on exactly the rows whose `Customer ID` is blank in the file, duplicate copies included (2,210 rows in the full file; policies §7.2) |
| Every row not in the manifest | No finding, no possible duplicate |

The manifest's `DUPLICATE_ROW` events are injected faults in the demo's answer key, but Volume 5 reports them only as possible duplicates. The demo's fault count therefore excludes them, and the report shows them in their own section.

The no-type-fault variant expects no R01 findings. Its other expected multisets are those of the full file, without the removed type-fault events.

## 13. UCI verification

Expected figures recorded in the accepted 4.9 documents:

| Measure | Expected |
| --- | --- |
| `SIGN_CONFLICT_UNEXPLAINED` | 3,458 rows (policies §5) |
| `INVOICE_NUMBER_REQUIRED` | 0 |
| `EXCLUDED_UNIDENTIFIED_CUSTOMER`, classified | 243,007 rows (22.77%) |
| `EXCLUDED_NON_PRODUCT`, classified | List v1: 6,000 rows; list v2: 6,014 rows (two runs, T15a) |
| `HELD_TIMEZONE_UNKNOWN` | All 1,067,371 rows on the recorded legacy run. With a new ingestion under profile v2 (`Europe/London`), it is expected to be 0 (D9). |
| `UNIT_PRICE_NEGATIVE`, possible duplicates, per-analysis buckets | Reported and recorded. No figure is accepted yet. |

The classification counts include held rows (§4.2 rule 3), so they are compared directly with the recorded figures. The legacy run itself cannot be validated (§8.5 rule 5); its row is kept for history.

## 14. Thesis requirements served

| ID | How |
| --- | --- |
| FR-08 | Every run records its pinned inputs, including the rules version. Volume 10a records submission execution. A direct submission-to-validation link still needs integration evidence. |
| FR-11 | `rules-v1.1`, the source profiles, the non-product lists and the thresholds are versioned and digested. Manager editing of rules comes later (Volumes 6, 7 and 10). |
| FR-12 | Every failed rule is recorded with its original input value, against its row and field. |
| FR-13, rules part | Affected, assessed and not-assessed rows per check, and field findings per field |
| FR-14 | Sign conflicts are flagged; returns stay valid. |
| FR-18, input | Field, reason and affected analyses for every held row. Volume 6 quarantines them. |
| FR-20 | A walk-in sale is excluded only from customer value, and the exclusion is stated per analysis. |

## 15. Owner decisions

The owner approved D1–D14, D16 and D17 on 2026-12-03. The owner approved D15(a) on 2026-12-10 and accepted the contract and row-key prerequisite. The [Step D record](PROJECT_STATE.md#2026-12-10--volume-49-gate-3-and-row-keys) preserves the owner's exact words.

| # | Decision | Recommendation | Owner decision |
| --- | --- | --- | --- |
| D1 | Before any Volume 5 code: complete Gate 3 as plan v2 §6 defines it (a written contract, with optional conformance tests, establishing P1–P7 and G3-1 to G3-4 with evidence), and complete any prerequisite change it identifies under its own authorization | **Yes.** Volume 4 then closes when Gate 3 is accepted. | **Approved 2026-12-03** |
| D2 | Adopt the counting model of §4: affected rows and field findings counted separately; one problem gives one finding; five separate counts; three buckets per use; not assessed beside every pass rate; "No rows assessed" for a zero denominator, including a zero-row import | **Yes** | **Approved 2026-12-03** |
| D3 | Add two hold codes the 4.9 vocabulary lacks: `HELD_PRICE_NEGATIVE` (the warehouse forbids negative prices) and `HELD_VALUE_MISSING` (an empty stock code, quantity or price cannot be published). They are recorded here; the accepted policies document is not edited. | **Yes** | **Approved 2026-12-03** |
| D4 | Exact duplicate rows: report the later row as a possible duplicate linked to the first, with no fault, no hold and no removal, and let Volume 6 decide; or skip the check in v1 | **Report as possible duplicate.** UCI contains legitimate repeats, so a fault or hold would misstate real sales. | **Approved 2026-12-03:** report as possible duplicate |
| D5 | Store one policy-status record for every row (about 1.07 million for UCI), or only rows with a code | **Every row.** Bucket counts, reconciliation and the database-backed duplicate check (N3) become exact. | **Approved 2026-12-03:** every row |
| D6 | Fault types: the mapping in §5.1, using the existing eight `FaultType` values. Sign conflict maps to `RANGE_VIOLATION`. Possible duplicates get no fault type. | **Yes**, with no new fault types | **Approved 2026-12-03** |
| D7 | Before 5.4, run a dry-run check that Great Expectations 1.x installs alongside the project's pandas and numpy. If it does not, the owner decides how to proceed. | **Yes** | **Approved 2026-12-03** |
| D8 | Dataset warning thresholds: blank-customer share and fault rate per check | Blank customers **25%** (UCI's 22.77% passes, and an export that suddenly drops IDs is caught); fault rate per check **5%** of assessed rows. Warnings only. Versioned as thresholds v1. | **Approved 2026-12-03** as initial warning thresholds: **25%** blank customer IDs and **5%** faulted assessed rows (thresholds v1) |
| D9 | Which UCI import Volume 5 verifies: the recorded legacy run (every row timezone-held, profile `unconfigured`) or a fresh bound ingestion under `interpretation-v2` with the UCI profile v2 form | **A fresh ingestion**, which the owner runs | **Approved 2026-12-03:** a fresh UCI import under `interpretation-v2` with the approved `Europe/London` profile (the `uci-online-retail-ii` v2 form, §8.5) |
| D10 | Lenient numbers the converter accepts (`" 1250 "`, `1_000`, `1e3`; Gate 4 D15): flag them in v1 or later | **Later**, unchanged in `rules-v1.1` | **Approved 2026-12-03:** later |
| D11 | How results are reached in Volume 5: the Python service, a management command and a JSON report only; the API waits for Volume 10 | **Yes** | **Approved 2026-12-03** |
| D12 | Run identity: pin every input of §8.2, reuse a `COMPLETE` run with the same `input_digest`, and create a new run for changed inputs | **Yes** | **Approved 2026-12-03** |
| D13 | Simultaneous and interrupted runs: one active run per (ingestion, `input_digest`), a claim token and a lease, and retry only after the lease expires | **Yes, with a 10-minute lease** renewed per write chunk | **Approved 2026-12-03:** 10-minute renewable lease |
| D14 | Duplicate detection: database-backed through `RowPolicyStatus`, with the working set capped at 50,000 keys whatever the batch size | **Yes** | **Approved 2026-12-03:** 50,000-key limit |
| D15 | How to recover typed non-date fields for every row, including those with impossible dates | **Option (a).** Apply `TypeConverter.convert_rows` to the alias-mapped copy with typed null dates in the documented decimal context. Reconcile non-date conversion issues and date outcomes separately (§3.3). | **Approved 2026-12-10** with `etl-validation-handoff-v1` §§3.2–3.5. |
| D16 | Source profile and list rules of §8.5: the profile is read from the import; each list belongs to one profile; UCI v2 permits lists v1 and v2 with default v2; presentation v1 permits list v1 only; incompatible requests are refused before a run | **Yes** | **Approved 2026-12-03** |
| D17 | Refusal and failure handling of §8.4: prerequisite problems refused before a run, with nothing written; problems found while reading rows fail the run with a controlled code, keep partial rows invisible and publish no counts | **Yes** | **Approved 2026-12-03** |

## 16. Gates

The owner accepted the Volume 4 prerequisites on 2026-12-10. PR #24 integrated them at `c65c3bb` and its Linux CI passed. The owner closed [row-key review A9](etl-row-key-proposal.md#138-a9-closure-2026-12-12) on 2026-12-12. See the [integration record](PROJECT_STATE.md#2026-12-12--pr-24-merged-and-volume-5-gate-52-authorized). The 2026-12-15 update recorded gate progress only. On 2026-12-16 the owner approved D7, the C1 version change and the GX 1.25.0 pin. The owner runs all tests locally and authorizes each gate and Git action separately.

| Gate | Content | State (2026-12-20) |
| --- | --- | --- |
| 4.9 Gate 3 | Written contract `etl-validation-handoff-v1`, C1–C11, P1–P7 and D15(a) | Owner accepted 2026-12-10. All 23 conformance cases passed in the Windows run. |
| G3-4 prerequisite | Read-only `row-key-v1` with the eight differences in §13.2 of its proposal | Owner accepted 2026-12-10 with the A5 Excel precision qualification. Linux CI passed with PR #24. The owner closed A9 on 2026-12-12 after two reviews, one independent of the corrections (proposal §13.8). |
| 5.1 | Formal acceptance of this SRS | The owner accepted Draft 5 and all 17 design decisions on 2026-12-10. See the [acceptance record](PROJECT_STATE.md#2026-12-10--volume-5-gate-51-accepted). |
| 5.2 | Validation records, reversible migrations, registries, input pinning, pre-run refusals, claim and lease handling, failure codes and reuse | [Owner accepted 2026-12-14](PROJECT_STATE.md#2026-12-14--volume-5-gate-52-accepted). All 91 focused cases passed. The Windows regression and skip checker passed. |
| 5.3 | Row checks R01–R06, classifications, not-assessed handling, possible duplicates (R07), policy status and buckets | [Owner accepted 2026-12-15](PROJECT_STATE.md#2026-12-15--volume-5-gate-53-accepted) after review of [all five steps](validation-gate-5.3-plan.md). All 174 validation cases passed, including T19. That evidence covers the row stage only. |
| 5.4 | Dataset checks, completion and external reporting with Great Expectations 1.25.0 | [Owner accepted 2026-12-16](PROJECT_STATE.md#2026-12-16--volume-5-correction-c1-and-gate-54-accepted) together with correction C1 (`rules-v1.1`), after an independent review of the [plan's](validation-gate-5.4-plan.md) implementation. The Windows run in the D7 environment passed 207 focused cases and 2,205 full-suite cases, with 43 allowed skips. Linux CI was not verified at acceptance. |
| 5.5 | Owner-run demo and UCI verification | [Original evidence and corrections](validation-gate-5.5-plan.md). The Windows results predate the corrections. See the [evidence index](validation-gate-5.6-plan.md) for remaining checks and decisions. [Owner accepted 2026-12-21](PROJECT_STATE.md#2026-12-21--volume-5-v2-evidence-and-final-independent-review) on the corrected V2 evidence: 2,641 full-suite passes with 43 allowed skips, and the R07 replay. |
| 5.6 | Documentation, traceability update and acceptance | [Operating guide](validation-operating-guide.md), [handoff](validation-volume-6-handoff.md) and [traceability](requirements-traceability.md) prepared. Owner accepted 2026-12-21 with Volume 5 as a whole. Git integration and Linux CI require separate owner decisions. |

## 17. Risks

| Risk | Mitigation |
| --- | --- |
| Great Expectations does not fit the project's pandas or numpy | D7 and subsequent owner-run Windows evidence cover GX 1.25.0. The command checks the installed version. Worker execution inside Docker remains NOT VERIFIED. |
| Over a million policy-status rows slow down UCI runs | The original untraced service took 2,228.222 seconds on 1,067,371 rows. Use N4 for comparable local runs. One observation cannot establish a production guarantee. |
| The duplicate key index grows with the import (about 1.07 million keys for UCI) | The full index is in PostgreSQL. The current chunk and lookup results occupy memory. Keep the N3 cap and account for one source batch separately. |
| A configured source batch much larger than 50,000 rows raises Volume 5's memory | The duplicate step stays capped at 50,000 keys (N3, T19). The rest of the process holds one whole source batch, as Volume 4 loads it (C2); the UCI run records the process's peak memory. |
| Possible duplicates swamp UCI's report | They are not faults, hold nothing and have their own section (D4). |
| Batch inference changes an identifier before staging, or two source spellings become indistinguishable | Confirm only equality under the staged key rule. Record the marks from both rows, surface reading and precision notices, and keep both sales (§5.4, §9.2). |
| The fresh UCI ingestion is bound with a date profile that differs from the registered v2 form | It is refused with `PROFILE_NOT_REGISTERED` before a run (§8.5); the owner rebinds with the recorded form. |
| The demo's clean rows may contain natural exact repeats, which R07 would report beyond the manifest's `DUPLICATE_ROW` events | Checked on 2026-12-03 with a database-free scan of `pk_presentation_v1.csv`: 341 later copies, exactly the manifest's 341 `DUPLICATE_ROW` rows, and no natural repeats; 2,210 blank customer IDs. T9 still reports any extra entry. |
| The hand-off contract changes after Volume 5 starts | Every run pins the contract version; a change is a new version (C11) and a new `input_digest`. |
| A lease that is too short marks a slow but live run as failed | The lease is renewed per write chunk; the old worker's writes are refused, so the worst case is a wasted run, never a mixed result. |

### 17.1 Review decisions still needed · 2026-12-20

| Risk | Action and owner |
| --- | --- |
| The original trace includes broad writes. A completed-index replay cannot reconstruct the fresh write path. | The owner decides whether to accept separately scoped measurements for E3 or authorize a fresh isolated profile. Never combine independent process peaks. See [the measurement limits](validation-gate-5.6-plan.md#measurement-limits). |
| A caller supplies invalid completion totals (m4). | The engine rejects them. A still-running claim may need lease expiry and takeover. Operators retry through the service. |
| A missing typed code could stringify to a marker (m6). | The existing raw R04 check blocks X01 for blank stock. Preserve the blocker and spelling tests when changing converters or lists. |
| A list-grant regression failed once and then passed. | Record recurrence and timing in the owner run. The original cause remains unknown. Do not change timeouts without a diagnosis. |
| Operational warnings or local-only results could be mistaken for deployment evidence. | Record the static-files warning separately. Review Linux CI for the actual integration revision. Verify the deployed worker separately if that scope is requested. |
