# Volume 5 · Gate 5.4 implementation plan

The owner should be able to tell whether every sale was accounted for, how many customer IDs were blank and which checks exceeded their warning limits. A broken hand-off prevents completion. A high rate produces a warning while preserving the underlying sales and their individual holds.

| Item | Decision boundary |
| --- | --- |
| Owner | M Arslan Ahmad |
| Authority | The owner approved the D7 verdict and authorized Phase 3 and implementation of Gate 5.4 together on 16 December 2026. Acceptance, Git actions and the real-file and performance work in 5.5 remain separate. |
| References | [SRS §§4.2, 5.5, 8–11](validation-engine-srs.md), [Gate 5.3 entry conditions](validation-gate-5.3-plan.md#conditions-before-gate-54-production-completion), [hand-off §3](etl-validation-handoff.md#33-the-two-part-equality-check) |
| D7 | **TESTED · LOCALLY VERIFIED** for GX 1.25.0 in the owner's isolated Windows environment. All five working versions matched, pip reported no conflicts, and the two offline controls behaved as expected. Gate 5.4 evidence is separate. |
| Review | The owner runs the checks. Claude Code reviews Gate 5.3 C1 and Gate 5.4 together. |
| Status | [Formally accepted with C1 on 2026-12-16](PROJECT_STATE.md#2026-12-16--volume-5-correction-c1-and-gate-54-accepted). **IMPLEMENTED · TESTED · LOCALLY VERIFIED · POSTGRES VERIFIED** on Windows in the D7 environment. The independent review found no blocking or important defects. |

## Owner authorization · 16 December 2026

> I approve the D7 verdict. Go ahead with Phase 3 and complete the entire Gate 5.4 with maximum reasoning and logical thinking without leaving any loopholes. I will run the tests locally and Claude will review collectively.

The owner subsequently chose option 1. Use `rules-v1.1` by default, retain `rules-v1` for history only and refuse it on new requests. Pin `great-expectations==1.25.0` in `requirements/ml.txt`. Installing it in the working environment requires separate owner approval.

## Delivery order

| Step | Work inside `apps/validation` | Required outcome |
| --- | --- | --- |
| 5.4.1 | D7 compatibility | Preserve the verified interpreter, dependencies and working environment. |
| 5.4.2 | Dataset checks and GX | One reconciliation decision and seven rates, using pinned inputs and bounded aggregate data. |
| 5.4.3 | Run completion, integrity and reuse | E1 and E2. Verify the stored rows and publish all eight results atomically through one finalizer. |
| 5.4.4 | Python service, management command and external JSON | Provide a complete report, a restricted failure report, or a refusal with no report. No API. |
| 5.4.5 | Verification | Owner-run quality checks, migration drift, focused tests, PostgreSQL, full regression, T19 and Windows skip checker. |

## 5.4.2 · What GX checks

**DS01.** Keep the batch reader as the single authority for the bound attempt, one result per position and both parts of the D15(a) equality check. It compares non-date conversion issues with multiplicity, typed SAFE fields, date evidence and overall outcome. The row stage accumulates batch, row, SAFE and unresolved totals. GX compares those four counts with the sealed receipt. The existing locked recount verifies the policy and finding counts, checks all staged positions and rechecks earlier duplicate links and their marks. This division avoids re-parsing the import or implementing independent conversion rules. A discrepancy fails the run with `HANDOFF_RECONCILIATION_FAILED`. An unexpected evidence schema retains its distinct existing code. Neither publishes counts.

**DS02.** Count X02 exclusions including held rows, divided by all staged rows. Under `thresholds-v1`, shares at or below 25% pass. Higher shares warn.

**DS03.** For each of R01–R06 count affected rows once per check, divided by passed plus flagged rows for that check. Multiple field findings on a row count once. Exclude blocked rows from the denominator. R07 contributes no faults. At or below 5% passes. Above 5% warns. Warnings never introduce holds or change eligibility.

**Exact comparison.** The maximum permitted count is the floor of denominator times the exact pinned threshold. Compare integers in GX before rounding any display value. Recheck the decision against the reconciled counts at completion. Retain the numerator and denominator in the summary and store the measured fraction to eight decimal places. DS01 uses 1 for successful reconciliation. A rate with a zero denominator is `NOT_ASSESSED`, with a null measured value and “No rows assessed”. It cannot produce a warning. With zero rows the CSV receipt still has one batch and the Excel receipt has none. Both must reconcile and yield seven unassessed rates.

**N3 and N5.** GX receives a single row of integers with up to eleven aggregate comparisons. Its input size does not grow with the import. No cell, row identity, claim, file path, key or customer identifier goes to GX. Use an isolated process with analytics and usage statistics disabled before importing GX, an ephemeral context and no saved suites, stores, files or data docs. Discard library diagnostics and accept only validated decisions. A runtime failure must prevent completion. Keep the existing one-batch reader and limit of 50,000 live duplicate keys across iterator and caller.

## 5.4.3 · Completion and recovery

1. Use the existing refusal and claim service. A refusal writes nothing. An observer gets only the run ID and in-progress outcome. Reuse the existing COMPLETE run for the same pinned inputs without new writes, row processing or GX execution.
2. Process rows in staged order. Renew the claim for the dataset step. Release row batches and duplicate chunks before invoking GX. Run the aggregate checks outside the completion transaction so a takeover can proceed. Keep the decisions private to the worker.
3. **E1.** Reject the old flat dictionary, even if its counts look valid. Accept only `Totals`. Under the current claim and a single run lock, recheck registry digests, receipt identity, relationships and the stored row recount. Bind the GX decisions to exactly these counts. Reject pre-existing or inconsistent dataset records.
4. Insert exactly one DS01, one DS02 and six DS03 records with the existing unique subjects. Include their ordered results in the deterministic summary. Hash with the existing canonical JSON function. Exclude timings, IDs, samples, GX metadata and raw values. Commit the eight records, counts, summary, digest, finish time and COMPLETE transition together. **E2.** Remove the row-only connection switch and its fixture. Exercise the production finalizer in tests.
5. A stale worker cannot complete or fail a replacement run. Roll back attempted publication before recording a controlled failure. On an uncertain connection do not issue a second write. Recovery uses the existing ten-minute lease and a new run. Previous rows remain private.

## 5.4.4 · Service and reporting

Use `validation.service.validate_ingestion` and `manage.py validate_ingestion`. The command takes the ingestion ID and a new JSON destination outside the repository. Accept explicit versions through the same registry and source-profile checks as the Python service. Write only the full, completed report or the existing §9.2 failure report. An existing destination must remain unchanged. A report export error cannot change a committed run. Reuse allows a safe later export.

Include pinned inputs, findings by field, assessed and blocked counts, pass-rate descriptions, holds, classifications including held rows, the three use buckets and the warehouse qualification. Report confirmed and unconfirmed candidate counts, bounded position pairs with reasons and both notice lists. Report all eight dataset decisions with thresholds. Exclude cell values, customer IDs, claim tokens, individual hashes and raw exceptions. No data repair, quarantine, warehouse write, HTTP endpoint or ETL change belongs here.

## 5.4.5 · Verification matrix

| Cases | Required evidence |
| --- | --- |
| DS01, T3, T5, T17 | Exact import and batch counts, both evidence checks, staged positions and first links. Changed receipt, missing policy, broken link or discrepant totals fail with no published summary. ETL fingerprints and tables remain unchanged. |
| DS02, DS03, T3 | Equal to and just over 25% and 5%, held blank customers, overlapping field findings, assessed denominators, six independent subjects, pinned thresholds and unchanged buckets. |
| T18, T21 | R05 with no assessed rows and both empty import shapes. Check nulls, status, wording and all eight stored results. |
| E1, E2, T6, T7a–b, T15b–c | Refuse a flat summary. Count writes during reuse. Test registry drift, a takeover during GX, a late claimant, rollback after a partial insert, privacy on failure, and digest equality after retry. |
| N2, N3, N5, T19 | Exercise the real offline GX adapter on aggregate data, bounded duplicate samples, notice retention and structured JSON. Keep T19 at 130,000 rows, four lookups and 50,000 peak live keys. |
| E3, N3, N4 | **DEFERRED** to Gate 5.5. Measure elapsed time, process peak including GX and peak traced R07 memory on fresh UCI. Investigate whole-batch evidence encoding and the locked recount. |

## Decisions and risks for owner review

- **GX inputs.** Recommend the one-row summary of observed counts and integer bounds. A second sales frame would exceed the intended memory scope and expose unnecessary data. The detailed checks stay with the hand-off and locked recount.
- **Version history (decided).** Preserve the original digest. Pin `rules-v1.1` with typed X01 for new runs. Refuse a request for the historical `rules-v1` with `UNKNOWN_VERSION` before writing. Its completed records remain readable by ID.
- **Rounding and receipts.** Recommend eight-place fractions with the exact count pair retained. An above-limit rate may display as the limit after rounding, so the count pair and warning are authoritative.
- **D7 and runtime cost.** Use the tested GX 1.25.0 environment for owner verification. Other releases and production deployment remain unverified. A separate process adds startup cost but isolates GX state and output. Missing GX, a timeout or malformed responses must fail closed.
- **Acceptance.** Review the owner’s evidence and independent findings before accepting this gate. Keep Git and later gates separate.

**In plain language:** Check every sale first, let GX compare the totals, then publish the whole result together. A warning leaves sales intact. If the numbers cannot be trusted, the run publishes no counts.
