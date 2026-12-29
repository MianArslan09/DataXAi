# Design: returns in validation (`rules-v1.2`, step S1.5)

**Status (2026-12-26): APPROVED by M Arslan Ahmad on 2026-12-26 with decisions D1 to D4 as recommended ("ok approved"). IMPLEMENTED; TESTED only by Claude's quick checks (§7). The owner's focused and full runs are NOT VERIFIED yet. Not accepted.** Written by Claude.

**Accepted (2026-12-26):** M Arslan Ahmad formally accepted S1.5 ("Accept S1.5 and commit") on Claude's quick checks in §7. The owner chose not to rerun the suite locally; the PostgreSQL tests and the full suite are left to Linux CI on the pull request and are NOT VERIFIED until then.

## 1. The problem

Validation check R06 (`SIGN_CONFLICT_UNEXPLAINED`) flags a row whose quantity sign disagrees with `is_cancellation`. The ETL sets `is_cancellation` when the order number starts with `C`, which is the UCI convention (`apps/etl/transforms/business_rules.py`). R06 has no hold; it only flags.

Since S1.2 the Seller declares one of four return conventions when confirming a mapping. Validation ignores that declaration, so:

| Declared convention | What `rules-v1.1` does today | Correct? |
| --- | --- | --- |
| `INVOICE_PREFIX_C` | A `C` order must have a negative quantity, and the reverse | Yes |
| `NEGATIVE_QUANTITY` | Every return line is flagged R06, because no order number starts with `C` (confirmation refuses one) | **No.** Every genuine return is reported as a fault |
| `NO_RETURNS` | A negative quantity is flagged R06 as a "sign conflict" | Right result, wrong reason |
| `STATUS_COLUMN` | The status column is never read; returns are flagged R06 as with `NEGATIVE_QUANTITY` | **No** |

The live sample from S1.3 declared `NEGATIVE_QUANTITY`. By the code above, its return line INV-1006 would be flagged R06. That was not run live; validation of a mapped file is NOT VERIFIED.

## 2. Proposal

A new rule set, `rules-v1.2`, that changes only the meaning of R06. Which rows count as returns depends on the declared convention, which becomes a pinned input of the validation run.

| Convention | Return marker | R06 flags a row when |
| --- | --- | --- |
| `INVOICE_PREFIX_C` | `is_cancellation` (unchanged) | quantity ≠ 0 and its sign disagrees with the marker. Same as `rules-v1.1` |
| `NEGATIVE_QUANTITY` | The negative quantity itself | never. A negative quantity is a return by declaration |
| `NO_RETURNS` | none | quantity < 0, recorded as "negative quantity where the shop declared no returns" |
| `STATUS_COLUMN` | `order_status` is one of the listed return words (§3) | quantity ≠ 0 and its sign disagrees with the marker, or the quantity is negative and the status is blank |

R06 keeps its code, its fault type and having no hold. A negative quantity stays valid business data, and nothing is repaired or excluded. Volume 6 still owns repair, quarantine and publication.

### Where the convention comes from

- **Mapped file:** `request_validation` in `apps/validation/jobs.py` already locks the submission. It reads the `return_convention` of the submission's confirmed `MappingVersion`.
- **Template file (no mapping):** `INVOICE_PREFIX_C`, which is exactly what is applied today, so these results do not change.
- `start_run` takes `return_convention` as a new input, refuses an unknown value before writing anything, and pins it in `pinned_inputs` next to the rules version. A different convention is a different run, never a reused one.

The engine still reads the ETL only through contract C8. `is_cancellation` stays as the ETL computes it; validation only chooses which marker counts.

### Older results

As with correction C1, `rules-v1.1` becomes historical when `rules-v1.2` lands. Earlier results stay readable, marked as from a retired rule set, and the Manager can validate the import again. The existing `_reusable` rule already allows this.

## 3. Decisions for the owner

| # | Question | Recommendation | Alternative |
| --- | --- | --- | --- |
| D1 | How does validation know which status values mean "returned"? | **A fixed, versioned word list** (`return-status-v1`), matched after trimming and ignoring case: Returned, Return, Refund, Refunded, Cancelled, Canceled. The confirmation screen shows the list. No migration and no change to the S1.2 contract | The Seller types the values at confirmation. More exact, but it changes the accepted S1.2 contract and needs a migration. Or leave `STATUS_COLUMN` out of S1.5 and refuse validation for it |
| D2 | A negative quantity in a `NO_RETURNS` shop | **Flag R06 with no hold**, like today's R06 | Hold the row. That would make a business-data question block the row |
| D3 | Results already made with `rules-v1.1` | **Retire `rules-v1.1`** so mapped imports can be validated again | Keep it active. Wrong R06 results would then be reused for mapped files |
| D4 | Template files | **Pin `INVOICE_PREFIX_C`**, which gives identical results | — |

Before implementation, one thing must be checked: whether the staged `order_status` column reaches the validation reader through `load_source_batch` and the transform re-run. If it does not, `STATUS_COLUMN` needs D1's "leave out" choice, or a separate approved C8 change.

## 4. What does not change

The ETL, SER-v1, `interpretation-v2`, `row-key-v1`, contract C8 and `CANONICAL_COLUMNS` all stay the same. So do checks R01–R05, X01, X02, H01 and R07, the dataset checks, the thresholds and the non-product list. Finding values stay private, and the R-B roles stay as they are. No ETL file changes.

## 5. Files likely to change

`apps/validation/registries.py` (the `rules-v1.2` entry and the word list), `row_checks.py` (R06 by convention), `runs.py` (new pinned input), `jobs.py` (reading the convention), `codes.py` only if a new failure code is needed, the validation API document, and the frontend's convention help text for D1. No migration is expected, because `pinned_inputs` is JSON. This will be confirmed during implementation.

## 6. Tests

- R06 for each convention, including zero quantities, blank statuses and unreadable inputs (the existing blocking rules).
- An unknown convention is refused before anything is written. Runs with different conventions are not reused.
- `rules-v1.1` results stay readable and are treated as retired.
- The invented S1.3 sample under `NEGATIVE_QUANTITY`: INV-1006 is not flagged.
- One PostgreSQL run through the validation job for a mapped submission.
- The three demo receipt checks must match unchanged, because they are template files pinned to `INVOICE_PREFIX_C`.

The owner runs the focused tests and the full suite. A UCI replay is not needed: template runs are unchanged by construction. The owner may still ask for one.

## 7. Implementation notes (2026-12-26)

The status column does reach validation. A mapped file stages `order_status` after the eight canonical columns, and validation reads it from the batch that `load_source_batch` already returns, by position. No new ETL access is needed.

Three details were settled while building it:

- Under any convention other than `INVOICE_PREFIX_C`, R06 is blocked only by an unreadable or missing quantity. A blank order number no longer blocks it, because only the `C` rule reads the order number.
- Under `STATUS_COLUMN`, "negative quantity and blank status" needs no separate rule. A blank status is simply not a return word, so the general sign rule flags it.
- A status cell that holds a number or a date is compared by its text form. It never stops the run.

The flag text for the two new reasons is `NO_RETURNS_DECLARED` and `STATUS_DISAGREES`. Under `INVOICE_PREFIX_C` the finding is exactly as before, with no reason text. The `validate_ingestion` command gains `--return-convention`, which a mapped import needs.

Claude's quick checks on Windows, 2026-12-26: 120 passed for `test_return_conventions`, `test_row_checks`, `test_registries` and `test_runs`; 15 passed for `test_jobs`; 10 passed for the browser specs `import-mapping` and `validation-api`. Ruff, Black, isort, `tsc` and Prettier are clean. The PostgreSQL test in `test_import_mapping_postgres.py` and the full suite were not run.

