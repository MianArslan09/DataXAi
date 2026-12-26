# DataXAi Requirements Traceability

| Field | Value |
| --- | --- |
| Author | M Arslan Ahmad (project owner) |
| Version | 5, import mapping step S1.1 (version 4 covered the Volume 5 evidence review) |
| Date | 2026-11-30; updated 2026-12-03 for the accepted Gates 2 and 4, and 2026-12-12 for the accepted Volume 10a and 2026-12-20 for the Volume 5 evidence review, and 2026-12-25 for import mapping steps S1.1 (§3.1) and S1.2 (§3.2) |
| Requirements baseline | Thesis Chapters 1–4: FR-01..FR-25 (§3.3, pp. 45–48) and NFR-01..NFR-14 (§3.6, pp. 55–59) |
| Code baseline | `main` at `a749c326ded2e2949c74467e891bbd86d1c7dc60` (PR #21) for the rows last updated before 2026-12-12. Volume 10a rows: `main` at `25255052e9f7d3df1280008f3f1e10826b72b4f0` (PR #25), with the frontend in PR #26. |
| Volume 5 | [20 December checkpoint](PROJECT_STATE.md#volume-5-evidence-review) and [acceptance evidence](validation-gate-5.6-plan.md). Gate 5.5 corrections and final integration require their own evidence. |
| Scope | Single business with role-based access control (owner decision, 2026-11-30). Multi-shop and multi-tenant work is deferred. |
| Frontend evidence update | [15 December 2026](PROJECT_STATE.md#2026-12-15--sales-import-interface-and-single-business-scope), PR #27, implementation `32c5b81`. Requirement statuses are unchanged. |

This document maps every thesis requirement to the evidence that already exists, or to the volume that will deliver it.

**It records prior evidence; nothing was rerun to produce it.**

- Test files and code locations were checked to exist at the code baseline.
- Execution results come from the dated checkpoints in [`PROJECT_STATE.md`](PROJECT_STATE.md), with the provenance recorded there: owner-executed, Codex-reported, or CI.
- Thesis requirement IDs differ from the handbook Volume 1 numbering, so always cite thesis IDs.

## 1. Status key

| Status | Meaning |
| --- | --- |
| **E** | Implemented and tested in Volume 4, with recorded evidence |
| **E\*** | Implemented and tested, but the thesis's verification procedure has not been executed exactly as written. The gap is listed in §4. |
| **P** | Partly implemented or partly evidenced. The missing part and its owner volume are named. |
| **Pol** | Awaits enforcement of a rule defined in Volume 4.9 Gate 2 (`docs/etl-loading-policies.md`, accepted 2026-12-02) by the named later volume |
| **G4** | Volume 4.9 Gate 4 (per-row conversion outcomes), accepted 2026-12-03. The rows that cited it now record its evidence. |
| **10a** | Implemented and tested in Volume 10a, accepted 2026-12-12, with recorded evidence |
| **V*n*** | Awaits Volume *n* |
| **R** | Deferred by the single-business scope decision; needs owner-approved reconciliation with the thesis. It is never claimed as met. |

## 2. Functional requirements (thesis §3.3)

For Volume 5, bare implementation names refer to [apps/validation](../apps/validation/) and test names to [its tests](../apps/validation/tests/). The [evidence index](validation-gate-5.6-plan.md) maps the validation SRS T1–T22 and N1–N6 separately from thesis NFRs. A partial row identifies a contribution or an outstanding evidence decision. No new acceptance is inferred.

| ID | Requirement (short form) | Status | Evidence | Remaining work and owner |
| --- | --- | --- | --- | --- |
| FR-01 | Authenticate each user and check the assigned role before a protected operation | 10a | JWT login, refresh and identity: `apps/accounts/tests/test_auth.py`, `apps/accounts/tests/test_me_endpoint.py`. Role permission classes: `apps/core/tests/test_permissions.py`. Volume 10a applies exact role checks to every submission and execution endpoint: `apps/submissions/tests/test_permissions.py`, `test_api_submissions.py`, `test_api_executions.py`. | Each later volume applies role checks to its own endpoints. Role vocabulary: **RC-2**, resolved for Volume 10a (§5). |
| FR-02 | Only the Admin creates and deactivates accounts and assigns roles; a deactivated account is denied on its next request | P, R | `User.Role` model (`apps/accounts/models.py`) | No account-management API and no deactivation recheck: V10. "Business access" assignment: **R**. |
| FR-03 | Seller and Manager requests are limited to their own business | **R** | — | Multi-shop deferred (2026-11-30) |
| FR-04 | Only an Admin makes platform-wide changes such as source connections; changes are logged; credentials stay on the server | P | Source credentials are server-side configuration only: `config/source_database.py`, [`SOURCE_DATABASE_CONFIGURATION.md`](SOURCE_DATABASE_CONFIGURATION.md), `apps/etl/tests/test_source_configuration.py` | No audited, Admin-managed source-connection record. Open owner decision **RC-3** (§5); V10. |
| FR-05 | A Seller uploads CSV or XLSX, or requests a PostgreSQL import; the receipt identifies source and submission | P, R | CSV, Excel and PostgreSQL adapters: `apps/etl/tests/test_sources_csv.py`, `test_sources_excel.py`, `test_sources_postgres.py`. Ingestion identity: `StagingIngestion`; `apps/etl/tests/test_ingestion_runs.py`. Volume 10a upload endpoint and submission record: `apps/submissions/tests/test_api_submissions.py`, `test_uploads.py`. Sealed receipt naming the source and submission: `test_api_executions.py`, and the owner's PostgreSQL runs on 2026-12-12. | A PostgreSQL import requested from the frontend is not in Volume 10a. "Configured for the business" and "identified as to business": **R**. |
| FR-06 | Report an unreadable source or a missing required column; pass an empty value in a present column to record-level validation | P | Detection: `apps/etl/tests/test_sources_csv.py` (`test_missing_required_columns_raises`, `test_malformed_csv_raises_malformed_source_error`); `apps/etl/tests/test_sources_excel.py` (`test_invalid_workbook_raises_malformed_source_error`, `test_unknown_sheet_name_raises_malformed_source_error`). Empty values stay nullable through type conversion (`apps/etl/tests/test_transforms_type_converter.py`). | Reporting the reason to the user: V10. Under `interpretation-v2` (**G4**, accepted 2026-12-03), an **unparseable** value marks only its own row `UNRESOLVED`, with the field and a reason code; earlier versions still fail the whole batch. |
| FR-07 | Save each extracted row as received, with its source, sheet or table, batch number, extraction time and position | **E** | SER-v1 serialization (`apps/etl/tests/test_serialization.py`); atomic raw staging (`apps/etl/tests/test_staging_persistence.py`); verified reconstruction (`apps/etl/tests/test_staging_reader.py`); `StagingRecord.row_position`. [`PROJECT_STATE.md`](PROJECT_STATE.md) checkpoints: "SourceBatch Serialization Contract (SER-v1) - Formal Owner Acceptance Record, 2026-10-24", "Volume 4.4.3 — Atomic Raw Staging Persistence: Formal Owner Acceptance, 2026-10-30", "Volume 4.4.4 — SourceBatch Reconstruction and Replay: FORMALLY OWNER ACCEPTED — 2026-10-31". | Later decisions must refer back to the staged row. Gate 3 contract (C5) defines that reference for Volume 5. |
| FR-08 | A Manager chooses a submission to process; the run is linked to the submission and rules version | P, R | Volume 10a: Submission and Execution records, the Manager-only start endpoint and dispatch: `apps/submissions/tests/test_api_executions.py`, `test_models.py`, `test_tasks.py`. The execution records the interpretation version, `interpretation-v2`. Keep the Volume 10a execution separate from the validation run. `runs.resolve_inputs` pins the ingestion, rules version and digest. `test_runs.py` covers input changes and reuse (T6). | A direct submission-to-validation workflow still needs integration evidence. The business qualifier remains **R**. |
| FR-09 | Show Awaiting Processing, Processing, Complete or Failed, with row counts | P | [Status labels](../frontend/src/components/ImportUI.tsx) and [execution details](../frontend/src/pages/ImportDetail.tsx) separate current progress from sealed counts. [Browser tests](../frontend/tests/import-workflow.spec.ts) cover queued and running work, failures, pending receipts and reopening a completed run. See the [15 December checkpoint](PROJECT_STATE.md#2026-12-15--sales-import-interface-and-single-business-scope). | Confirm the D8 status mapping on the revised screens against Django and compare all four counts with the same sealed receipt. The live interruption exercise remains open. |
| FR-10 | A retry of the same run and batch reuses the committed outcome; each source row is counted once | E (attempt level), Pol | Outcome persistence and identical-retry verification (4.4.5); claim fencing and recovery (4.4.6): `apps/etl/tests/test_transformation_attempts.py`, `test_attempt_claims.py`, `test_pipeline_runs.py`. Checkpoints: "2026-11-02 — Volume 4.4.5: Implementation and Verification Completed; Owner Acceptance Pending" (its formal acceptance is recorded in the next checkpoint) and "2026-11-04 — Volume 4.4.6: Formal Owner Acceptance". | "Counted once in an aggregate": policy D4 (Gate 2), enforced in V6, V8 and V9 |
| FR-11 | A Manager sets versioned validation rules, alert thresholds and acceptable repairs | P | `registries.py` pins rules, thresholds, source profiles and permitted lists. `test_registries.py` and `test_runs.py` cover digests, retired rules and list permissions (T20). | Manager editing, repair policies and statistical alert controls remain in later volumes. |
| FR-12 | Save the failed type conversion or business rule, with the original input value, against the source row and field | P | Gate 4 (accepted 2026-12-03). Under `interpretation-v2`, a value that cannot be converted marks only its own row `UNRESOLVED`. The row's saved outcome names the field and a reason code (`interpretation-outcome-v2`) and points to the staged row, which keeps the original value (FR-07). Tests: `apps/etl/tests/test_row_conversion_outcomes.py`, `apps/etl/tests/test_row_conversion_postgres.py`. The owner's runs of the full demo CSV and XLSX matched the answer key row by row: 569 of 73,432 rows `UNRESOLVED`. [`PROJECT_STATE.md`](PROJECT_STATE.md) checkpoint: "2026-12-03 — Volume 4.9 Gate 4 accepted". `handoff.py` reconstructs the original tagged value. `writer.py` links each `FieldFinding` to the failed rule, field and staged row. `test_handoff_postgres.py` covers JSONB round trips. `test_row_stage_postgres.py` and T9 cover saved results. | The database finding holds the original input. The ETL outcome stays separate. Keep findings out of shared reports. Retain partial status until owner review. |
| FR-13 | Business rules, z-scores and Isolation Forest on eligible records, with flagged, assessed and not-assessed rows per method | P | `row_checks.py`, `policy.py` and `reconciliation.py` account for assessed, flagged and unassessed rows, with field counts. `test_policy.py` and `test_dataset_postgres.py` cover T3, T4 and T18. | The rules portion is covered. Statistical methods and price outliers belong to V7. |
| FR-14 | Keep signed return quantities; flag unexplained sign conflicts | P, Pol | Signed values preserved: `apps/etl/tests/test_transforms_type_converter.py` (`test_negative_integer_preserved`, `test_csv_negative_quantity_preserved`, `test_negative_price_preserved`). Cancellation marker: `apps/etl/tests/test_transforms_business_rules.py`. `row_checks.py` flags unexplained sign conflicts without holding on R06 alone. `test_row_checks.py` covers cancellation signs. T10 recorded 3,458 conflicts. | Preserve signed quantities. Downstream return accounting remains governed by the loading policy. |
| FR-15 | Automated repair only when the active rule permits it; estimates marked; an anomaly score alone changes nothing | V6 | — | — |
| FR-16 | Each correction in a separate processed record with full provenance | V6 | — | — |
| FR-17 | Mug-price example: source line retained, processed line corrected after authorization | V6 | — | — |
| FR-18 | Quarantine unresolved items, identifying field, reason and affected analyses | P | `models.py`, `writer.py` and `policy.py` record holds, applicable findings and affected uses. `test_row_stage_postgres.py` and `test_policy.py` cover T12 and T22. | This supplies quarantine inputs. V6 owns quarantine, repair and review. |
| FR-19 | A Manager inspects quarantine and records decisions without overwriting earlier ones | V6 | — | — |
| FR-20 | A sale with a missing customer counts in weekly product units but not in customer histories | P, Pol | `policy.py` and `test_policy.py` (T4) retain an otherwise passing guest purchase for demand and exclude it from customer value. `test_row_checks.py` distinguishes blank from unreadable (T13). | V6, V8 and V9 must enforce the flags when publishing and building histories. |
| FR-21 | Prophet forecast of weekly units per product | V8, V11 | — | — |
| FR-22 | 90-day net spend for an identified customer (BG/NBD → XGBoost), with currency shown | V9, V11 | — | Currency will come from the source profile planned for Gate 2. Net-spend definition: D4. |
| FR-23 | Keep the untreated, simple-repair and DataXAi-repair histories for evaluation | V16, V6 | — | The synthetic fault manifest planned for Gate 2 will supply known faults |
| FR-24 | Show repair facts with template and Groq explanations; read-only, authorized facts | V12 | — | "Authorized for that business": **R** qualifier |
| FR-25 | Fall back to the template explanation when Groq is unavailable | V12 | — | — |

## 3. Non-functional requirements (thesis §3.6)

| ID | Requirement (short form) | Status | Evidence | Remaining work and owner |
| --- | --- | --- | --- | --- |
| NFR-01 | Background response: return an execution reference without waiting for the worker | 10a | Starting processing returns 202 with the execution reference and queues the job after the commit: `apps/submissions/tests/test_api_executions.py` (`test_the_manager_starts_processing`, `test_celery_mode_dispatches_after_commit`). The owner's runs on 2026-12-12 returned at once. | — |
| NFR-02 | Bounded extraction and staging: sequential batches, no retained earlier batches | P | Sequential bounded coordinator (4.5.3a): `apps/etl/tests/test_ingestion_runs.py`. UCI staged in 22 batches of 50,000 (4.4.7 and 4.5.3b). | The thesis procedure has not been recorded: 1,000 and 10,000 rows at 1,000 per batch, live batch-reference instrumentation, and peak worker and container memory. Gap **NG-1**. |
| NFR-03 | Concurrency limit; waiting submissions keep their references | P | One worker with concurrency 1 and prefetch 1 (`docker-compose.yml`). Waiting executions stay `QUEUED` with their references, and the sweep sends any older than 60 seconds again: `apps/submissions/tests/test_sweep.py` (`test_old_queued_executions_are_returned_for_dispatch`), `test_tasks.py`. | A configurable limit and the two-submission procedure have not been run. "Two business submissions": **R** wording |
| NFR-04 | Stage all 1,067,371 UCI rows on the specified host with bounded batches | P | Checkpoint "2026-11-25 — Volume 4.5.3b: Evidence-Gated Ingestion Completion": workbook SHA-256 recorded; 525,461 and 541,910 rows across 22 batches; 1,067,371 staged; ingestion COMPLETE and sealed. Also checkpoint "2026-11-05 — Volume 4.4.7: Real UCI/PostgreSQL Loading & Performance Verification — Formal Owner Acceptance". | Peak memory was not measured, and no container restart count was recorded. Host equivalence is unverified. Gap **NG-2**. |
| NFR-05 | Committed staging, metadata, attempts and results survive application and database restarts | P | PostgreSQL persistence of staging, attempts and results (4.4.3–4.4.5). The sealed completion proof persisted across a Docker Desktop restart (4.5.3b). Reconstruction needs no live source (4.4.4, `load_source_batch`). | The thesis procedure has not been executed as one recorded run: record identifiers, counts, positions and fingerprints; restart; require exact agreement; reconstruct a batch with the source disconnected. Gap **NG-3**. |
| NFR-06 | Atomic batch outcome, reuse on redelivery, claim fencing | E\* | Atomic outcome persistence and identical-retry verification (4.4.5). Generation fencing and recovery (4.4.6): `apps/etl/tests/test_attempt_claims.py` (`test_terminal_writes_and_renewal_are_fenced`, `test_recovery_advances_generation_without_changing_source_or_identity`). Post-commit acknowledgment loss simulated (4.6 Gate 3). | The thesis procedure stops a **worker** before and after commit. There are no workers until V10a. Gap **NG-4**. |
| NFR-07 | Committed facts readable during a Redis outage; finite transient retries | P | Status and receipt reads use only the database. Dispatch makes one attempt (`retry=False`); a broker failure leaves the execution `QUEUED`, and the sweep sends it again: `apps/submissions/tests/test_tasks.py` (`test_a_broker_failure_is_not_raised`), `test_api_executions.py` (`test_a_broker_failure_still_creates_the_execution`). | A live Redis-outage run has not been executed. |
| NFR-08 | Completion withheld until scope, staged batches and results reconcile; staged-range replay reads only requested batches | E\* | COMPLETE certifies bound extraction, staging and interpretation (4.5.3b): `apps/etl/tests/test_ingestion_completion.py`. Staged-range continuation without upstream extraction (4.5.3a): `apps/etl/tests/test_ingestion_runs.py`. UCI interruption, recovery and acknowledgment (4.5.3b). | "Submission" status: V10a. PostgreSQL-source completion: deferred. The exact two-sheet procedure (interrupt after sheet one, replay with the source disconnected, require an incomplete status) has not been recorded as one run. Gap **NG-5**. |
| NFR-09 | Decision facts and template available without waiting for Groq | V12 | — | — |
| NFR-10 | One effective review decision under concurrent reviews | V6 | — | — |
| NFR-11 | Explanations and outputs tied to the decision version or run they describe | V6, V12 | — | — |
| NFR-12 | Business isolation on every lookup, status request and queued operation | **R** | — | Multi-shop deferred (2026-11-30) |
| NFR-13 | Server-side role and account checks; only the Manager runs UC-04 and resolves UC-05 | P, R | Permission classes: `apps/core/tests/test_permissions.py`. Volume 10a applies server-side exact-role checks, which also refuse inactive accounts. Only the Manager starts processing: `apps/submissions/permissions.py`, tested in `apps/submissions/tests/test_permissions.py` and `test_api_executions.py` (`test_only_the_manager_may_start`). | The rest of UC-04 (validation and healing steps) and UC-05 resolution: V5 and V6. "Assigned business": **R**. |
| NFR-14 | Credentials and the Groq key stay server-side; Groq receives only authorized facts | P | Credential-free source labels: `apps/etl/tests/test_staging_models.py` (`test_source_reference_rejects_unsanitized_or_oversized_values`). An invalid test source URL is rejected without echoing it (`validate_test_source_url` in `config/source_database.py`). Sanitized diagnostics (4.6). | Groq request content: V12 |

### 3.1 Import mapping, step S1.1 (added 2026-12-25)

The owner accepted step S1.1 of the Standard Sales Format on 2026-12-25. See the [project-state record](PROJECT_STATE.md#2026-12-25--standard-sales-format-step-s11-accepted) and the [contract](import-mapping-contract.md). The statuses in §2 and §3 are unchanged; this table adds evidence only. Test names refer to `apps/etl/tests/test_column_mapping.py` and `test_column_mapping_postgres.py`. Claude ran both on Windows on 2026-12-25 at the owner's request, at the uncommitted change on `feat/etl-import-mapping` based on `main` `a7413cc`. Linux CI is NOT VERIFIED.

| ID | What S1.1 adds | Still open |
| --- | --- | --- |
| FR-05 | The ETL reads CSV and XLSX files with the shop's own column names through a confirmed mapping (`apps/etl/column_mapping.py`). Three invented layouts stage the same rows, row keys and totals in both formats (`test_three_csv_layouts_stage_the_same_rows`, `test_three_xlsx_layouts_stage_the_same_rows`). Mapped files bind, complete, seal and are recognised again on PostgreSQL. | Choosing an import source and confirming its mapping at upload: S1.2 and S1.3 |
| FR-06 | A missing required field, an unknown field or a changed header is refused. The message names the Standard Format field or a column position, never a cell value (`test_create_refuses_with_safe_messages`, `test_changed_header_is_refused`). An empty cell in a mapped column stays blank for record-level validation (`test_csv_values_are_staged_exactly_as_written`). | Showing the reason to the user: S1.2 |
| FR-07 | Mapped rows are staged with their cell text unchanged, and the snapshot stays the bound source. The mapping, its version and its digest are pinned in the `file-parser-v2` recipe (`test_mapped_recipe_is_v2_and_rebuilds_the_same_mapping`, `test_binding_locks_the_mapping`, `test_interrupted_mapped_import_resumes_with_its_own_mapping`). Unmapped files keep `file-parser-v1` and their recorded staged results. | — |
| FR-14 | A return line keeps its negative quantity in every mapped layout (the three-layout tests). | A shop's own return convention: S1.5 |
| FR-20 | A customer declared "not supplied" is staged blank (`test_declarations_build_blank_and_copied_columns`). | Enforcement downstream is unchanged |
| NFR-14 | No unmapped value, invented phone number or shop column name appears in staged rows, logs or errors (`test_unmapped_personal_data_reaches_no_row_log_or_error`, `test_repr_hides_shop_column_names` and the PostgreSQL tests). | — |

### 3.2 Import mapping, step S1.2 (added 2026-12-25)

The owner accepted step S1.2 on 2026-12-25. See the [project-state record](PROJECT_STATE.md#2026-12-25--standard-sales-format-step-s12-accepted) and the [contract](import-mapping-contract.md) §10. The statuses in §2 and §3 are unchanged; this table adds evidence only. Tests are in `apps/etl/tests/test_import_preview.py`, `apps/submissions/tests/test_import_mapping.py` and `test_import_mapping_postgres.py`, run on Windows on 2026-12-25. Linux CI is NOT VERIFIED. Not live in the Docker worker.

| ID | What S1.2 adds | Still open |
| --- | --- | --- |
| FR-05 | A Seller chooses an import source at upload; the worker reads the header and a 20-row preview through the draft mapping; the Seller confirms and the Manager approves with the digest; the worker processes the file through that version (`test_a_confirmed_mapping_is_processed_with_file_parser_v2`) | Screens and a live run: S1.3 |
| FR-06 | Refusals are shown with exact codes and messages that name only Standard Format fields (`test_a_bad_draft_is_refused_without_shop_column_names`, `test_a_confirmation_needs_every_fact`); a file that no longer matches its mapping fails with `mapping_mismatch` | Showing them on screen: S1.3 |
| FR-07 | The confirmed version is never changed and is recorded on the execution; the receipt's recipe pins it (`test_a_confirmed_mapping_is_never_changed`, the PostgreSQL test) | — |
| FR-14 | The return convention is stated at confirmation; `C` order numbers are refused unless the shop declared that convention (`test_the_worker_finds_a_c_order_beyond_the_preview`) | Using the convention in validation: S1.5 |
| FR-20 | `customer_id` may be declared not supplied; a phone column or phone-like values cannot be the customer ID (`test_phone_numbers_in_the_customer_column_block_confirmation`) | Names chosen as customer IDs are not detected |
| NFR-14 | Unmapped columns never enter a preview, staging, log or error; sample rows are removed when processing starts (`test_a_preview_reads_the_first_rows_through_the_draft`, `test_the_manager_starts_processing_with_the_confirmed_digest`) | Rows of never-started previews are kept |

## 4. Evidence gaps against the thesis verification procedures

These gaps are recorded, not scheduled. **None is executed in Volume 4.9 unless the owner schedules it separately.** No reruns were performed for this document.

| Gap | Requirement | What is missing | Suggested home |
| --- | --- | --- | --- |
| NG-1 | NFR-02 | The 1,000-row and 10,000-row runs at 1,000 per batch, with live batch-reference instrumentation and peak worker and container memory. The 4.4.7 checkpoint states that constant-memory operation is not claimed. | V13 (Testing Hardening), or an owner-scheduled run |
| NG-2 | NFR-04 | Peak memory and container restart count for the full UCI run. Host equivalence: the thesis specifies an AMD Ryzen 5, 16 GB RAM, Windows 11 Pro, WSL2 Ubuntu and Docker Compose; the recorded runs used the Windows development environment with PostgreSQL in Docker Desktop. The owner's stated machine (HP ProBook 445 G8, 16 GB) is unverified until the Volume 4.9 environment check. | V13 or V14 |
| NG-3 | NFR-05 | One recorded restart procedure with exact before-and-after agreement and disconnected-source reconstruction | V13 or V14 |
| NG-4 | NFR-06 | The worker-stop procedure. Volume 10a provides Celery workers and a recovery sweep that marks a silent worker's execution `INTERRUPTED` (`apps/submissions/tests/test_sweep.py`), but the live procedure has not been run. | V10a follow-up |
| NG-5 | NFR-08 | The exact two-sheet interrupt-and-replay procedure, with an incomplete status at submission level | V10a or V13 |

## 5. Reconciliation items for the owner

| Item | Description |
| --- | --- |
| RC-1 | **Multi-shop scope (R rows).** Wholly multi-shop: FR-03 and NFR-12. Business qualifiers: FR-02, FR-04, FR-05, FR-08, FR-11, FR-24, NFR-03 and NFR-13. Also UC-04, UC-05, UC-10, §3.3, §3.8, §3.9.3, §4.2, §4.4.1, §4.5.1, §4.5.3, §4.5.4 and Figures 4.11, 4.17(c) and 4.17(e). These need owner-approved reconciliation with the thesis and must never be claimed as met. |
| RC-2 | **Role vocabulary.** The code defines Admin, Data Engineer and Business Analyst. The thesis and the 2026-11-30 scope decision use Admin, Manager and Seller. **Resolved for Volume 10a by the owner's R-B decision (2026-12-10):** the stored role values stay unchanged. Business Analyst is shown and treated as Seller, and Data Engineer as Manager (`apps/submissions/permissions.py`, `frontend/src/auth/roleAdapter.ts`). No rename was made. |
| RC-3 | **FR-04 source connections.** Choose between an audited, Admin-managed source-connection record and the current server-side environment configuration. |

## 6. Maintenance

- Update this document when a volume delivers or changes a requirement's status.
- Cite the dated `PROJECT_STATE.md` checkpoint and the test files.
- Keep earlier statuses in Git history rather than rewriting them in place.
- An **E** status needs recorded execution evidence. Implementation alone is not enough.

## Note added 2026-12-26 — FR-14 and step S1.5

Validation now uses the shop's declared return convention (`rules-v1.2`): a negative-quantity return is no longer flagged, a `NO_RETURNS` shop's negative quantity is flagged `NO_RETURNS_DECLARED`, and a status-column shop is read through the listed return words. Evidence: `apps/validation/tests/test_return_conventions.py` and the runs tests, TESTED on Windows by Claude on 2026-12-26. The PostgreSQL check in `test_import_mapping_postgres.py` is NOT VERIFIED until CI runs.
