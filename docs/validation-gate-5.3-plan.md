# Volume 5 · Gate 5.3 implementation plan

Gate 5.3 explains which sales need attention, which checks could not run and which analyses a sale can contribute to. A sale can have several problems and still count as one sale. Two identical purchases both remain in the import. The owner can trace every finding to the original staged cell without exposing that cell in the report.

| Item | Decision boundary |
| --- | --- |
| Owner | M Arslan Ahmad |
| Prepared | 2026-12-14, after [Gate 5.2 acceptance](PROJECT_STATE.md#2026-12-14--volume-5-gate-52-accepted) |
| Authority | [SRS Draft 5](validation-engine-srs.md), [ETL hand-off v1](etl-validation-handoff.md), [row-key-v1 §13](etl-row-key-proposal.md#13-implementation-after-k1) |
| Scope | The owner approved 5.3.1–5.3.5 together on 2026-12-14 and [formally accepted all five steps on 2026-12-15](PROJECT_STATE.md#2026-12-15--volume-5-gate-53-accepted). **IMPLEMENTED · TESTED · LOCALLY VERIFIED · POSTGRES VERIFIED** for row validation. D1–D17 remain unchanged. |

**Verified example.** In E6, an impossible date and a readable negative price produced two findings and two holds on one affected sale.

## Delivery order

Each step has tests in `apps/validation/tests/`. Module paths below are relative to `apps/validation/`. The owner ran the focused cases and the full Windows suite. The [acceptance record](PROJECT_STATE.md#2026-12-15--volume-5-gate-53-accepted) preserves the original failure, correction, measurements and scope limits.

**Implementation notes.** [reconciliation.py](../apps/validation/reconciliation.py) compares the stored rows and counters under the existing completion lock. [handoff.py](../apps/validation/handoff.py) stores the unchanged SER-v1 cell in the finding. Only a string containing an actual NUL uses a one-key object named `ser_v1_json`. Decode that string once as JSON to recover the tagged cell. A literal backslash followed by `u0000` retains its ordinary string tag. [row_stage.py](../apps/validation/row_stage.py) limits completed duplicate examples to the first 20 pairs per basis in staged order. That display limit never affects totals. The production service cannot mark a row-only run complete.

| Step | Implementation and tests | Acceptance criteria |
| --- | --- | --- |
| 5.3.1 · Read and reconcile one batch | `handoff.py`, `tests/test_handoff.py`, `tests/test_handoff_postgres.py` | The correct staged cell, evidence and typed value agree by position for both supported versions. Detect mismatches at the right location. |
| 5.3.2 · Evaluate one row | `row_checks.py`, `tests/test_row_checks.py` | Exact findings, blocking fields, classifications and holds for the examples in SRS §4.4. No database writes. |
| 5.3.3 · Apply policy and count outcomes | `policy.py`, `tests/test_policy.py` | Reproduce all three six-sale bucket totals, overlapping reasons and zero denominators from §§4–6. |
| 5.3.4 · Link repeats and persist chunks | `duplicates.py`, `writer.py`, `tests/test_duplicates.py`, `tests/test_writer_postgres.py` | First-row links, atomic chunk writes, recovery and the measured 50,000-key limit, including the caller. |
| 5.3.5 · Integrate and reconcile the row stage | `row_stage.py`, `runs.py`, `integrity.py`, `reconciliation.py`, `tests/conftest.py`, `tests/test_row_stage.py`, `tests/test_row_stage_postgres.py`, `tests/test_runs_postgres.py` | One policy record per row, consistent counts, deterministic summaries, private failure results, read-only ETL and owner regression evidence. |

Use the accepted [models](../apps/validation/models.py), [registries](../apps/validation/registries.py), [run lifecycle](../apps/validation/runs.py) and [integrity checks](../apps/validation/integrity.py). Gate 5.3 required no new app, migration, dependency or ETL change. If the existing storage cannot meet an accepted requirement, show the failing case and seek a separate decision before changing the schema. Preserve both accepted migrations.

## 5.3.1 · Establish the inputs

**Deliverable.** A read-only adapter takes a claimed run's pinned inputs and a batch number. It supplies aligned raw cells, typed non-date values, date evidence, conversion issues, cancellation marker and positional identity. This step produces no validation findings or policy records.

1. Use only [C8](etl-validation-handoff.md#c8-public-entry-points). Reuse the Gate 5.2 checks and pinned profile, transformation version, evidence schema, binding and receipt. Never select a newer default during processing. Read batches in ascending order up to `final_batch_count`, one at a time, with `load_source_batch`. Preserve its fingerprint checks.
2. Select the successful attempt for the same batch and `proof.execution_key`. Check its version and configuration against the proof. Join the attempt's results through the staged record and zero-based `row_position`. Require exactly the positions `0 … n−1` once each. Ignore other attempts and index labels. Keep `staged_record_id`, batch, position and source name. SQL NULL `result_payload` is expected.
3. Validate each row's exact schema and required keys as its batch arrives. `pipeline-v1` requires `date-outcome-v1` without conversion issues. `interpretation-v2` requires `interpretation-outcome-v2` with them. Check issue structure and field/code compatibility using the public enums and `CONVERSION_CODE_FIELDS`. Preserve multiplicity. A wrong schema, missing or extra key or malformed evidence gives `EVIDENCE_SCHEMA_UNEXPECTED` at that batch and position.
4. Follow [D15(a)](etl-validation-handoff.md#32-the-documented-call-option-a) exactly. Map with `AliasMapper`, deep-copy the target columns, replace dates only on that copy with typed `datetime64[ns]` nulls and call `TypeConverter.convert_rows` once per batch. Use the contract's complete local decimal context for this call and date replay. Apply `BusinessRules().apply(typed)` for its nullable marker. Preserve the original frame.
5. Match conversion issues as a multiset of position, field and code. Legacy expects none. Require `UNRESOLVED` exactly when a date or conversion issue exists. In [conformance replay](etl-validation-handoff.md#33-the-two-part-equality-check), reconstruct the bound `SourceDateProfile` and use `DateNormalizer` with the supported version's `uses_row_conversion` setting. Map compact SAFE rows through `safe_positions`. Compare all seven non-date fields by type, value and decimal scale. Compare date issue, timezone status and origin separately. Missing positions, mismatched outcomes or disagreement between valid evidence and replay give `HANDOFF_RECONCILIATION_FAILED`. Keep the comparison usable by Gate 5.4's DS01.
6. Use column-first positional access for raw cells. For finding storage, take the existing tagged scalar from `encode_source_batch` by position and canonical column name. Pair public `CANONICAL_COLUMNS` with `TARGET_COLUMNS` and respect the actual encoded column order. Encode at most once per batch and release the payload before loading the next batch. Never parse the file again or construct a new scalar codec.

**Storage risk.** The accepted `FieldFinding.input_value` uses JSONB on PostgreSQL. The [staging model](../apps/etl/models.py) documents why a NUL character needs escaped storage. In disposable fixtures, prove that nulls, whitespace, numeric and text identifiers, decimal scale, Unicode, an actual NUL and the literal text `\u0000` survive distinctly. Try storing the unchanged SER-v1 scalar as escaped JSON text within the existing validation field where required. Keep the distinction reversible and document the representation before the writer uses it. Do not import internal ETL fields. Escalate any need for a schema change separately.

**First checkpoint.** Use small sealed CSV and Excel fixtures, duplicate index labels, an unrelated attempt, both evidence versions and a changed caller decimal context. For E6, `2025-02-30 10:00:00` must retain `INVALID_CALENDAR_DATE` while the price remains `Decimal("-1250")` with no price conversion issue. The row is unresolved and both inputs must reach 5.3.2. Deliberately corrupt only test fixtures to distinguish a malformed schema from a valid-looking discrepancy. Compare ETL row counts and fingerprints before and after the read. Run the existing hand-off conformance cases alongside these tests.

## 5.3.2 · Evaluate every applicable check

Use strict Pydantic models for the row inputs and structured outcomes. Consume ETL's typed values and evidence without implicit coercion. Evaluate independent checks even when another check flags. A type or date finding must not terminate evaluation of the sale. Keep Pydantic input values and exception text out of logs, failure metadata and reports.

| Rule | Decision and stored result |
| --- | --- |
| R01 | One `VALUE_UNREADABLE` result per affected row and a `TYPE_ERROR` finding per affected field with the ETL reason. Add `HELD_TYPE_UNRESOLVED` once. Legacy R01 passes. |
| R02 | A date issue gives `DATE_UNRESOLVED` on `invoice_date` with its issue code, `FORMAT_INCONSISTENCY` and `HELD_DATE_UNRESOLVED`. |
| R03 | Null, empty or whitespace-only raw invoice gives `INVOICE_NUMBER_REQUIRED`, `MISSING_VALUE` and `HELD_INVOICE_MISSING`. An unreadable but present invoice belongs to R01. |
| R04 | Blank raw stock code or null raw quantity or price gives `REQUIRED_VALUE_MISSING`, one `MISSING_VALUE` finding per field and one `HELD_VALUE_MISSING`. |
| R05 | Block on R01 or R04 for `unit_price`. A readable price below zero gives `UNIT_PRICE_NEGATIVE`, `RANGE_VIOLATION` and `HELD_PRICE_NEGATIVE`. Zero passes. |
| R06 | Block on R01/R04 for `quantity` or R01/R03 for `invoice_no`. Use the ETL cancellation marker. Negative quantity on a non-cancellation or positive quantity on a cancellation gives `SIGN_CONFLICT_UNEXPLAINED` on `quantity` with `RANGE_VIOLATION` and no hold. Zero creates no sign conflict. |
| X01 | Block on R01/R04 for `stock_code`. Otherwise trim the typed stock code from G3-1 and compare case-sensitively with the pinned list (C1, 2026-12-16). A match gives `EXCLUDED_NON_PRODUCT`. |
| X02 | Block on R01 for `external_customer_id`. Only a genuinely blank raw customer ID gives `EXCLUDED_UNIDENTIFIED_CUSTOMER`. |
| H01 | `TIMEZONE_UNKNOWN` adds `HELD_TIMEZONE_UNKNOWN` even on a SAFE row. This adds no fault. |

Use existing `CheckCode`, `HoldCode`, `ClassificationCode` and `core.choices.FaultType` values. A blocked check records `NOT_ASSESSED` and every distinct blocking check and field. Store blocked classifications and their reasons on the policy row. Neither classifications nor blocked checks produce field findings. Preserve accepted lenient numbers. Do not trim invoices or reimplement the cancellation rule.

## 5.3.3 · Account for every sale

Retain every distinct hold and exclusion, including overlaps. Set `passes_v5_publication_checks` when no hold applies. Product demand additionally requires no X01 exclusion. Customer value additionally requires no X02 exclusion. Set the corresponding `passes_v5_product_demand_checks` and `passes_v5_customer_value_checks` flags. A blocked classification must have a hold. For each use count a held row once, otherwise count it as excluded if that use excludes it, otherwise as passing.

**Six-sale acceptance example, SRS §4.3**

| Use | Passes | Held | Excluded, would otherwise pass |
| --- | ---: | ---: | ---: |
| Publication | 3 | 3 | 0 |
| Product demand | 2 | 3 | 1 |
| Customer value | 1 | 3 | 2 |

Expect three field findings on three affected rows. R05 has four passes, one flagged row and one unassessed row, giving 80% of five assessed. For a zero denominator, retain `null` and display “No rows assessed”. The §4.5 non-product line with a negative price keeps its X01 classification and its R05 hold. It counts as held for all three uses. Passing these checks says nothing about warehouse compatibility. Use E5 to prove that a 33-character invoice still passes.

## 5.3.4 · Persist a chunk and link possible repeats

R07 applies to every staged row, including held and excluded rows. Equal digests create a review link to the earliest matching row in this run. Both sales remain and receive all their other checks. R07 changes no fault, hold, exclusion or pass flag.

1. Use only `etl.row_keys.iter_row_keys(batch, source_kind=…, chunk_size=…)` with `1 ≤ DUPLICATE_KEY_CHUNK ≤ MAX_KEYS_PER_CHUNK = 50,000`. Keep one `ReadingTracker` for the run. Call `add(batch_number, chunk)` once per chunk. No secondary hash, snapshot access or ingestion-wide Python dictionary.
2. Process the chunk in a short-lived helper. Under `run_write(run_id, claim_token)`, fetch prior first occurrences and marks in **one query per chunk**, restricted to this run and `duplicate_of IS NULL`. For PostgreSQL, the proposed query will bind the current digests as one array with ordinality, join to the indexed policy rows and return only the ordinal, first staged ID and marks. Map ordinals back to the chunk positions. Confirm the query count and measure memory on PostgreSQL. Do not materialize a second set of row keys from the database.
3. Walk in ascending position order. Prefer a persisted first occurrence, otherwise use the earliest occurrence already seen in this chunk. A third occurrence links to the first. Persist the row's own `key_marks` even for first occurrences. For repeats set both `duplicate_of` and `first_staged_record` to the same earlier staged record. Deduplicate and deterministically order the union of both rows' field and reason pairs. Empty gives `CONFIRMED`. Otherwise use `NOT_CONFIRMED` with `unconfirmed_fields`. Allow both spelling and precision on one field.
4. Bulk insert exactly one `RowPolicyStatus` per staged row. Insert only non-passing `RowCheckResult` records. Resolve their actual parent IDs before inserting `FieldFinding` rows, using only flagged parents with matching run, staged record and check. Never ignore conflicts. Bound SQL insert sizes inside the same transaction. The writes and lease renewal commit together. On failure, roll back the chunk.
5. Return from the helper before advancing. Drop loop variables, lookup maps, pending model objects and references to keys, including on exceptions. Close the iterator in `finally`. The public iterator releases its own keys. The caller must release its references too. Track counts only after commit.
6. Retain `notices()` and `precision_notices()` even when no digests match. Store only field names and ordered batch numbers. A reading notice can be conservative, as with `1_7`. Excel may have rounded identifiers before staging. Confirmation means agreement of staged forms. Notices never establish a repeat or create a finding. See [A5 and A9](etl-row-key-proposal.md#138-a9-closure-2026-12-12).

**T19 acceptance case.** Use 130,000 rows and a source batch size of 120,000. Expect chunks of 50,000, 50,000, 20,000 and 10,000. Check a repeat inside the first chunk, positions 49,999 and 50,000, positions 10 and 100,010, and batch 0 position 5 repeated at batch 1 position 3. Include a third match, one-sided marks in each direction, both reasons on one field, confirmed matches and unequal keys with notices. Instrument live key objects including caller references, without holding strong references in the measurement. Record the peak and fail above 50,000. Advancing, exhaustion and closing must make released keys raise `RowKeyError` while readings remain available. The key cap does not limit the source frame to 50,000 rows.

## 5.3.5 · Integrate with the accepted lifecycle

**Entry and ownership.** Use `start_run` outside any surrounding transaction. A refusal writes nothing. Return a reused completed result unchanged. Return only the ID and outcome to an observer. Only the claimant processes batches. Keep the ten-minute renewable lease. If a long read needs a renewal, use `renew_lease` with the current claim. Stop immediately on `RunOwnershipLost`. A late worker cannot write, fail or complete the replacement run.

**Failure.** Detect problems when reading each batch. Do not scan future batches. Roll back the current chunk before calling `fail_run` with the controlled code and known location. For an internal error pass the exception so only its class is recorded. If `complete_run` already recorded a terminal failure, preserve that code. After a lost connection, leave recovery to the existing conditional takeover. A failed run retains earlier committed rows invisibly. It has no counts or summary. A retry starts afresh.

**Privacy.** Keep the completed-only readers. For a failed run expose only run ID, pins, status, failure code, location and the SRS §9.2 failure message. A refusal creates no report. Never include raw values, customer identifiers, tokens, validation error bodies or per-row digests in logs or reports. Use a distinctive synthetic value to check all of these paths, including an exception midway through a chunk.

**Completion.** Extend the restricted `summary_counts` contract explicitly. Use named nested counters, controlled codes and the two typed notice lists. Exclude timestamps, run IDs, raw inputs and arbitrary JSON from the digest. Keep run metadata separate. Inside the existing locked completion transaction, compare the stored records, receipt and accumulated totals, recheck registry digests and retain `links_consistent`. A discrepancy must prevent publication and leave a controlled failure. Verify all of the following.

- Every expected staged position has exactly one policy, with no extra positions. For each R01–R06 check, passed + flagged + not assessed equals rows. Count affected rows separately from findings per field. Each flagged result has at least one matching finding.
- Each classification accounts for every row across excluded, not excluded and not assessed. For each use, passes + held + excluded equals rows. Preserve overall distinct counts for affected and held rows.
- R07 passed + candidates equals rows. Confirmed + unconfirmed equals candidates. Count distinct first rows separately. Verify matching marks and earlier links. A repeated request must return the original summary digest and notices.
- A header-only CSV has one empty batch. A header-only Excel selection has none. Both have zero sales, no row writes, zero counters and null rates. Batch totals must match their respective receipts.

**Boundary with Gate 5.4.** A row-only result must never satisfy a later request for a fully checked import with the same `input_digest`. Exercise finalization and reuse on disposable fixtures in 5.3. Keep the production row stage internal until DS01–DS03 can run before completion. Do not fabricate dataset results, publish a partial `COMPLETE` run or add a second completion path. Reserve Great Expectations and the D7 compatibility decision for the separate Gate 5.4 authorization. Integrate the owner-facing command and JSON output with the full service, under D11. No API, healing, quarantine, warehouse load or new ETL behavior is included.

## Conditions before Gate 5.4 production completion

The 2026-12-16 review identified two requirements for Gate 5.4 and a measurement for Gate 5.5. All three are **DEFERRED** beyond correction C1.

- **E1 (I2) · Gate 5.4.** Production `complete_run` must accept only reconciled `Totals`. Keep the flat `{"rows", "classified"}` dictionary form of `integrity.summary_counts` confined to test fixtures. Add a test proving that a production caller passing a dictionary cannot complete a run or publish counts.
- **E2 (M1) · Gate 5.4.** Remove `_row_only_test_connection` and its fixture once the dataset checks precede the single locked completion path. Until then, keep `stage_rows` internal. A row-only run stays in `RUNNING` and a later takeover after lease expiry marks it `FAILED` with `LEASE_EXPIRED`.
- **E3 (M2) · Gate 5.5.** Measure process peak memory, peak traced memory for R07 and elapsed time on the fresh UCI import (N3, N4). Check the cost of whole-batch SER-v1 encoding on the first finding and of recounting stored rows under the completion lock.

## Verification and hand-back

| SRS cases | Required evidence |
| --- | --- |
| T1–T4, T12–T14, T22 | Pydantic rule outcomes and exact blocking pairs. E1 gives one affected row, two findings and one hold. E2 gives one affected row, three findings and one hold. E3 and E4 distinguish unreadable from blank. Check E5, the six-sale table and the overlapping non-product case. |
| T5, T7a, T8, T11, T17, T20 | PostgreSQL sealed file fixtures, read-only ETL queries and unchanged fingerprints. Exercise both evidence schemas, E6, profile restrictions and `COD-FEE`. Retain the hand-off and row-key regression suites. |
| T6, T7b, T15b–c | Fail the second batch after a committed first batch. Prove invisibility, exact failure location, retry, late-write rejection and no writes on reuse. Compare the retry digest with an uninterrupted run on identical inputs in isolated fixtures. |
| T16, T19 | PostgreSQL first-occurrence links, release and memory evidence, both purchases retained in E7, both notice lists preserved on reuse. |
| T18, T21 | Prove row rates, zero denominators and both empty-import shapes in 5.3. Verify DS01–DS03 outcomes in 5.4. |
| T9, T10, T15a | **DEFERRED** to 5.5 for owner-run demo comparisons and the fresh UCI ingestion with its approved profile. No real-file verification claim at 5.3. |

**Review decision, 2026-12-15.** The lead developer reviewed the implementation and reconciled the owner's Windows evidence against all five steps. All 17 previously failing cases passed in the corrected full suite. The owner accepted this gate with lead-developer self-review and did not require a separate reviewer. This decision supersedes the original independent-review step for Gate 5.3. Keep the logs outside the worktree. Gate 5.4 and Git actions require separate approval.

**In plain language:** The owner accepted the checks on individual sales. Checking the quality of the entire import is the next gate.
