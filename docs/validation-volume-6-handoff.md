# Volume 5 to Volume 6 · Validation results contract

A later workflow can use one completed validation to explain a sale’s holds, exclusions and possible repeats. Volume 5 preserves the original sale and records its policy decisions. Before publishing anything, Volume 6 must still check the warehouse limits and apply its own approved policy. This document defines the existing read boundary only.

[Validation SRS](validation-engine-srs.md) · [Operating guide](validation-operating-guide.md) · [ETL hand-off](etl-validation-handoff.md) · [Loading policies](etl-loading-policies.md)

## 1. Select one result

1. Start with the authorized ingestion and the exact validation run selected for that ingestion. Confirm access outside the data readers. The Python readers filter by completion and identity. They do not establish user authorization.
2. Use `validation.runs.completed_run(run_id)` to check ingestion ownership and `validation.service.completed_report(run_id)` to obtain the validated summary and bounded samples. A missing result, rejected historical rule set or inconsistent digest, count or dataset result must stop consumption. Never fall back to the latest run for the file.
3. Match the intended `input_digest`, `summary_digest` and `pinned_inputs`. Pins include ingestion, binding and receipt digests, transformation version and evidence schema, contract and row-key versions, rules, source profile, non-product list and thresholds. The versioned registry entries have their own digests. Store the selected reference when a separately authorized workflow consumes it. A summary alone does not certify every individual database field.
4. Use the same run ID for every query. A repeated request with the same pins can reuse the run. A changed list can produce a different run for the same ingestion. Mixing records across them invalidates the totals.

`RUNNING`, `IN_PROGRESS` and `FAILED` provide no consumable policy rows. A failure report is diagnostic only. Never recover by reading partial rows, claiming a worker token, recalculating keys or rebuilding the ETL conversion path.

## 2. Read through the existing interfaces

The following functions are in [validation.runs](../apps/validation/runs.py). The [report service](../apps/validation/service.py) supplies the public summary. Use named fields and bounded iteration. Keep customers and raw data out of shared outputs.

| Reader | Unit and use |
| --- | --- |
| `completed_runs(ingestion_id)` | Candidate completed runs for this ingestion. Always scope the request. |
| `completed_run(run_id)` | One completed record or no result. Historical records may be visible here even when the current report service refuses them. |
| `completed_policy_rows(run_id)` | Exactly one `RowPolicyStatus` per staged row. Read `holds`, `exclusions`, `classifications_not_assessed` and the three flags below. |
| `completed_row_results(run_id)` | Sparse `RowCheckResult` records for `FLAGGED`, `NOT_ASSESSED` or `POSSIBLE_DUPLICATE`. Check `blocked_by`. A missing check record alone cannot establish publication readiness. |
| `completed_field_findings(run_id)` | Linked field, rule, detail, fault type and restricted tagged `input_value`. Access only for an authorized purpose. Never export raw values with the shared report. |
| `completed_dataset_results(run_id)` | One DS01, one DS02 and one DS03 per R01–R06. Use check and subject together. A missing or inconsistent set is a reason to stop. |

Use `(run_id, staged_record_id)` to join records. Within the pinned ingestion, `batch_number` and `position` are zero-based staging coordinates. An Excel sheet row or CSV line number is a different coordinate. Preserve the staged identity and the original evidence. An invoice, customer ID, fingerprint or repeated row key cannot replace a row identifier. Iterate in batch and position order when order matters.

## 3. Decide what the flags mean

| Stored flag | True when |
| --- | --- |
| `passes_v5_publication_checks` | There are no Volume 5 holds. |
| `passes_v5_product_demand_checks` | There are no holds and X01 does not exclude the product. |
| `passes_v5_customer_value_checks` | There are no holds and neither X01 nor X02 excludes the row. |

For each use, count each row once. A hold takes precedence. Otherwise a relevant exclusion wins, and the remaining rows pass. Retain every reason even when it does not change a bucket. Classifications can overlap holds. Never add field counts to infer the number of affected sales.

| Condition | Volume 5 result | Downstream interpretation |
| --- | --- | --- |
| R01 conversion evidence | `HELD_TYPE_UNRESOLVED` | One or more fields could not be read. Consult the linked findings. |
| R02 date issue | `HELD_DATE_UNRESOLVED` | Preserve the date evidence and reason. |
| R03 missing invoice | `HELD_INVOICE_MISSING` | No reliable invoice was supplied. |
| R04 required value absent | `HELD_VALUE_MISSING` | Identify missing stock, quantity or price fields. |
| R05 price below zero | `HELD_PRICE_NEGATIVE` | A zero price is allowed by this check. Never replace a negative price silently. |
| H01 timezone unknown | `HELD_TIMEZONE_UNKNOWN` | A hold can exist without a field finding. Check the source profile. |
| R06 unexplained sign | Finding without its own hold | Preserve signed returns and the separate cancellation interpretation. A negative quantity alone is valid. |
| X01 non-product | `EXCLUDED_NON_PRODUCT` | Excludes demand and customer value. Other checks still apply. |
| X02 blank customer | `EXCLUDED_UNIDENTIFIED_CUSTOMER` | Excludes customer value only. An unreadable ID can instead block classification. |

A guest sale with no other issue passes publication and demand but fails the customer-value flag. A negative-price non-product belongs to the held bucket for all three uses and retains X01. A sale with a 33-character invoice can pass all three flags while exceeding the 32-character warehouse field limit.

## 4. Preserve both members of a repeat

R07 points a later candidate to the first staged row in the same run. Use `RowPolicyStatus.duplicate_of_id` and `RowCheckResult.first_staged_record_id` for the link. They identify the first staged record. A policy row’s `key_marks` describes that row alone. For the pair use `duplicate_basis` and `unconfirmed_fields` from its R07 result.

- `CONFIRMED` means equality under the staged row-key rule without uncertainty marks. It does not prove that the customer was charged twice.
- `NOT_CONFIRMED` carries the combined field and reason marks. Preserve both spelling and precision reasons where present.
- Reading and precision notices can identify possible missed matches. Excel or batch inference can already have changed identifiers. Never infer original spelling from a rounded value.

R07 adds no fault or hold. Retain independent findings on either row. The display samples contain at most 20 pairs per basis. For all candidates use the completed readers, never the sample length. Treat a missing first row, forward link or cross-run link as an integrity problem.

## 5. Stop conditions and responsibilities

A DS01 reconciliation failure prevents completion. DS02 and DS03 warnings require attention at dataset level and do not change any row flag. A rate with zero assessed rows is null. Before downstream processing, confirm policy row coverage, exactly one bucket per use per row and a consistent eight-result dataset report. Reject inconsistent input instead of repairing the validation ledger.

Volume 6 still needs an owner-approved approach for warehouse field lengths, decimal bounds, required cancellation state, snapshot reuse, overlapping exports, review, quarantine, repair and publication. Keep changes to decisions separate from immutable validation evidence. This contract authorizes no implementation or automatic deletion.

**In plain language:** A later developer can tell why a sale was held and which analyses it passed. The original sale stays intact until the owner approves how later work will handle it.
