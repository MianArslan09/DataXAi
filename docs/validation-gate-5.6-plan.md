# Gate 5.6 · Volume 5 evidence and acceptance

M Arslan Ahmad · 20 December 2026

The engine explains which sales need attention, which uses they pass and where a repeat may need review. This index connects those claims to tests and real imports. The latest correction run has passed the focused tests and demo receipt checks. A final decision still needs the remaining Windows results, a review of the measurement limits and the owner's sign-off. Integration is a separate decision.

[Requirements](validation-engine-srs.md) · [Thesis map](requirements-traceability.md) · [Operating guide](validation-operating-guide.md) · [Volume 6 hand-off](validation-volume-6-handoff.md) · [Project record](PROJECT_STATE.md#volume-5-evidence-review)

## Scope and evidence dates

Draft 5 was accepted on 10 December, the foundations on 14 December, row checks on 15 December and C1 with the dataset checks on 16 December. The earlier gates were integrated through PR #28 according to the [Gate 5.5 record](validation-gate-5.5-plan.md). This index does not extend that PR's evidence to later files.

The evidence labels below identify owner-run Windows artifacts held outside source control. All dates are in December 2026. Do not commit raw reports, daily logs or manifests.

| Reference | Source and scope | Result |
| --- | --- | --- |
| H | 20 Dec, `gate55-regression-20261220-112507-103494/full-suite.xml` and Windows skip report, before corrections | **TESTED**. 2,595 passed, 43 permitted skips, no failures or errors. All 275 validation cases passed. The separate ETL hand-off and row-key modules account for another 123 cases, including four presentation cases. These counts are contained in the total. |
| D | 19–20 Dec, `gate55-20261219-204217/demo-*-validation.json` | **TESTED**. Nine comparisons for each of three imports passed. The comparator detected its planted extra finding each time. |
| U | Same folder, `uci-check-1-list-v1-traced.json`, `uci-check-2-list-v2-timed.json` and `uci-check-3-list-v2-reuse.json` | **UCI VERIFIED** for the recorded imports and calls. The timed call and repeat have different purposes. |
| F | 20 Dec, `gate55-corrections-20261220-221147-263005/focused-tests.xml` and the correction log through the three demo receipts | **TESTED · POSTGRES VERIFIED** for this scope. All 343 focused cases passed, including 320 validation cases, with no errors, failures or skips. All three sealed demo receipts matched. |
| Remaining correction evidence | R07 replay JSON, new full JUnit, T19 properties, Windows skip checker and final Downloads summary | **NOT VERIFIED** at this checkpoint. The focused selection excludes the large T19 case. A successful preflight is insufficient to establish replay or regression results. |
| V | 20 Dec, completed later the same evening: `gate55-corrections-20261220-221147-263005/full-suite.xml`, `r07-replay.json`, the Windows skip checker and the V2 log. Recorded on 21 Dec. | **TESTED · LOCALLY VERIFIED · POSTGRES VERIFIED** for the full suite: 2,684 collected, 2,641 passed, 0 failed, 0 errors and 43 permitted skips. All 321 validation cases passed, including the full T19 case. **UCI VERIFIED** for the read-only R07 replay: 1,067,371 rows, 22 batches, 22 lookups, 22 releases and a 50,000-key maximum. This supersedes the "NOT VERIFIED" row above for these items. |

F includes PostgreSQL preflight, quality checks, Django checks and migration drift with exit 0. The Django warning `staticfiles.W004` remains recorded. The 13-file verification manifest includes the Gate 5.5 plan. This checkpoint leaves the pinned files untouched. The two earlier launcher attempts produced no test results. V2 uses the archived evidence folder.

## SRS acceptance cases

The rows cite representative cases observed in the named JUnit files. Each link opens the test module. Cases with multiple parameters, checks spanning several modules and real-file runs are grouped by requirement. A small fixture never substitutes for D or U.

| Case | What the evidence demonstrates | Test references |
| --- | --- | --- |
| T1 | Rule paths, required fields, sign, typed X01, guest and unreadable customer. See the full row-check module. | [test_x01_real_csv_preserves_classification_across_inferred_types](../apps/validation/tests/test_row_checks.py) (F)<br>[test_t13_excel_ids_and_blank_customer_have_different_outcomes](../apps/validation/tests/test_row_checks.py) (F)<br>[test_sign_uses_the_exact_marker_and_never_holds](../apps/validation/tests/test_row_checks.py) (F) |
| T2 | Keep separate blockers and count an unreadable field once. | [test_t2_missing_invoice_and_multiple_distinct_blockers](../apps/validation/tests/test_row_checks.py) (F)<br>[test_t12_t18_t20_blocking_fields_and_list_binding](../apps/validation/tests/test_row_stage_postgres.py) (F) |
| T3 | Reconcile row totals, buckets and distinct receipt fields under the lock. | [test_t3_totals_must_agree_under_lock](../apps/validation/tests/test_row_stage.py) (F)<br>[test_ds01_pairs_each_count_with_its_own_receipt_field](../apps/validation/tests/test_dataset.py) (F)<br>[test_t3_ds02_ds03_inclusive_thresholds_and_held_blanks](../apps/validation/tests/test_dataset_postgres.py) (F) |
| T4 | Six-sale example and per-use totals. | [test_t4_six_sales](../apps/validation/tests/test_policy.py) (F) |
| T5 | PostgreSQL ETL state, positions and read-only SQL. See also U. | [test_t5_t17_bound_attempt_by_position_without_writes](../apps/validation/tests/test_handoff_postgres.py) (F)<br>[test_t5_t6_t17_etl_read_only_reuse_and_private_summary](../apps/validation/tests/test_row_stage_postgres.py) (F) |
| T6 | Reuse the same result and digest without writes or another GX call. | [test_t6_complete_reuse_no_writes_or_gx_and_private_json](../apps/validation/tests/test_dataset_postgres.py) (F)<br>[test_t6_start_reuse_and_completion_leave_etl_untouched](../apps/validation/tests/test_runs_postgres.py) (F) |
| T7a | Refuse invalid requests before creating records. | [test_t7a_refusals_on_real_records_write_nothing](../apps/validation/tests/test_runs_postgres.py) (F)<br>[test_retired_version_refuses_without_run_or_report](../apps/validation/tests/test_validation_command.py) (F) |
| T7b | Hide partial results and suppress counts after failure. | [test_t7b_failure_at_batch_two_preserves_only_invisible_earlier_records](../apps/validation/tests/test_row_stage_postgres.py) (F)<br>[test_t7b_dataset_failure_publishes_nothing](../apps/validation/tests/test_dataset_postgres.py) (F) |
| T8 | Read a supported legacy ingestion using its own schema. | [test_t8_legacy_date_outcome](../apps/validation/tests/test_row_stage_postgres.py) (F)<br>[test_t8_legacy_requires_its_own_exact_shape](../apps/validation/tests/test_handoff.py) (F) |
| T9 | Three real answer keys in D, plus the sample, injected copy and wrong-file guard. | [test_t9_sample_matches_its_answer_key_entry_by_entry](../apps/validation/tests/test_verify_validation_demo_postgres.py) (F)<br>[test_the_planted_copy_self_test_needs_the_comparison_to_see_it](../apps/validation/tests/test_verify_validation_demo.py) (F)<br>[test_same_name_and_coordinates_but_different_bytes_refuse_before_claim](../apps/validation/tests/test_verify_validation_demo_postgres.py) (F) |
| T10 | Actual UCI numbers come from U. Fixtures check comparisons and scope. | [test_the_recorded_uci_figures_are_what_is_compared](../apps/validation/tests/test_verify_validation_uci.py) (F)<br>[test_uci_rejects_another_profile_before_validation](../apps/validation/tests/test_validation_verification.py) (F) |
| T11 | H covers P1–P7 and the ETL key suites. Inspect C8 separately. | [test_every_position_joins_once_and_traces_to_its_source](../apps/etl/tests/test_validation_handoff_postgres.py) (H)<br>[test_the_read_path_writes_nothing](../apps/etl/tests/test_validation_handoff_postgres.py) (H)<br>[test_every_planted_xlsx_copy_is_a_confirmed_candidate_and_nothing_else_is](../apps/etl/tests/test_row_keys_presentation.py) (H)<br>[test_reading_and_keying_writes_nothing_and_keeps_fingerprints](../apps/etl/tests/test_row_keys_postgres.py) (H) |
| T12 | Separate field findings from affected and held rows. | [test_t12_e1_two_conversion_findings_on_one_held_sale](../apps/validation/tests/test_row_checks.py) (F)<br>[test_t12_e2_three_missing_values_on_one_held_sale](../apps/validation/tests/test_row_checks.py) (F) |
| T13 | Distinguish unreadable inputs, blank customers and blocked checks. | [test_t13_excel_ids_and_blank_customer_have_different_outcomes](../apps/validation/tests/test_row_checks.py) (F)<br>[test_t12_t18_t20_blocking_fields_and_list_binding](../apps/validation/tests/test_row_stage_postgres.py) (F) |
| T14 | Use the Volume 5 wording and preserve the long-invoice limit example. | [test_t14_long_invoice_and_case_sensitive_product_exclusion](../apps/validation/tests/test_row_checks.py) (F)<br>[test_t6_complete_reuse_no_writes_or_gx_and_private_json](../apps/validation/tests/test_dataset_postgres.py) (F) |
| T15a | Preserve the first list result and reuse the second. See U. | [test_t15a_shape_a_changed_list_gives_a_new_run_and_keeps_the_old_one](../apps/validation/tests/test_runs.py) (F)<br>[test_t15a_outcomes](../apps/validation/tests/test_verify_validation_uci.py) (F) |
| T15b | Allow one active claim per ingestion and pinned request. | [test_t15b_two_simultaneous_identical_requests_create_one_run](../apps/validation/tests/test_runs_postgres.py) (F) |
| T15c | Fence expired workers, including during GX. Compare retry digests. | [test_t15c_an_expired_run_is_taken_over_and_its_worker_fenced](../apps/validation/tests/test_runs_postgres.py) (F)<br>[test_t15c_takeover_during_dataset_checks_fences_the_old_worker](../apps/validation/tests/test_dataset_postgres.py) (F)<br>[test_retry_after_last_row_uses_identical_pins_and_summary](../apps/validation/tests/test_row_stage_postgres.py) (F) |
| T16 | Preserve both purchases and independent findings. | [test_t16_both_purchases_pass_and_a_held_repeat_keeps_its_findings](../apps/validation/tests/test_writer_postgres.py) (F) |
| T17 | Reconcile impossible dates and readable negative prices separately. | [test_t17_readable_negative_price_survives_an_impossible_date](../apps/validation/tests/test_row_checks.py) (F)<br>[test_t5_t17_bound_attempt_by_position_without_writes](../apps/validation/tests/test_handoff_postgres.py) (F) |
| T18 | Zero assessed rows give a null rate and no warning. | [test_t18_null_rate_and_overlapping_exclusions](../apps/validation/tests/test_policy.py) (F)<br>[test_t12_t18_t20_blocking_fields_and_list_binding](../apps/validation/tests/test_row_stage_postgres.py) (F) |
| T19 | Full 130,000-row case in H and V. F covers smaller mark, notice and release cases. | [test_t19_real_130000_rows_never_retain_more_than_50000_keys](../apps/validation/tests/test_writer_postgres.py) (H)<br>[test_t19_union_of_first_and_candidate_marks_across_batches](../apps/validation/tests/test_writer_postgres.py) (F)<br>[test_t19_unequal_readings_and_no_links_preserve_notices](../apps/validation/tests/test_writer_postgres.py) (F)<br>[test_released_after_advance_exhaustion_and_close](../apps/validation/tests/test_duplicates.py) (F) |
| T20 | Enforce list ownership, version grants and default classification. | [test_t20_a_list_from_another_profile_is_refused](../apps/validation/tests/test_runs.py) (F)<br>[test_a_list_version_the_profile_does_not_permit_is_refused](../apps/validation/tests/test_runs.py) (F)<br>[test_t12_t18_t20_blocking_fields_and_list_binding](../apps/validation/tests/test_row_stage_postgres.py) (F) |
| T21 | Empty CSV with one batch and empty Excel selection with none. | [test_t21_empty_receipt_shapes](../apps/validation/tests/test_row_stage_postgres.py) (F) |
| T22 | Count one held non-product in each use without double subtraction. | [test_t22_held_non_product_counts_once_in_each_use](../apps/validation/tests/test_policy.py) (F) |

For T11 also see the [P1–P7 evidence and C8 boundary](etl-validation-handoff.md) and [row-key qualifications](etl-row-key-proposal.md). The [row hand-off](../apps/validation/handoff.py) reconstructs one staged batch, reconciles conversion and date evidence separately and preserves positional identity. The [writer](../apps/validation/writer.py) delegates to the public ETL key iterator. The independent ETL checksums in the UCI script are audit observations. The import preparation script is a different, write-authorized operation.

## Real-file reconciliation

Each demo has 73,432 rows. Compare each file to its own manifest and summary. A missing manifest row generally means there was no planted event. It does not establish that a customer identifier was present.

| D | Safe | Unresolved | Field findings | Hold entries | Not assessed | Confirmed copies |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| CSV | 72,863 | 569 | 1,195 | 967 | 540 | 341 |
| Excel | 72,863 | 569 | 1,195 | 967 | 540 | 341 |
| CSV without planted type faults | 73,204 | 228 | 854 | 626 | 199 | 341 |

Both lists in U covered 1,067,371 rows in 22 batches under `interpretation-v2` and the approved London profile. The reports matched 3,458 sign conflicts, zero missing invoice numbers, 243,007 unidentified customers and zero timezone holds. List v1 classified 6,000 non-products and v2 classified 6,014. All eight dataset checks passed. The earlier summaries and ETL checksums remained unchanged. Reuse retained the second run and the reported record counts. T6 adds SQL-level evidence on small imports.

The following are observations from the timed v2 report. They do not set new thresholds.

| Use | Passes | Held | Excluded, would otherwise pass | Total |
| --- | ---: | ---: | ---: | ---: |
| Publication policy | 1,067,366 | 5 | 0 | 1,067,371 |
| Product demand | 1,061,357 | 5 | 6,009 | 1,067,371 |
| Customer value | 820,551 | 5 | 246,815 | 1,067,371 |

Five negative-price rows were held. All five also had the non-product classification. This explains the difference between 6,014 classified and 6,009 excluded for demand. There were 34,335 confirmed staged candidates linked to 32,907 distinct first rows, with no unconfirmed candidate reported. Both purchases remain in each pair.

## Non-functional requirements

These are the validation SRS identifiers, distinct from the thesis NFR numbering.

| ID | Evidence and boundary |
| --- | --- |
| N1 | T5, T6 and U. The service writes validation records. The ETL checks cover SQL writes, counts, fingerprints and replay. Counts alone cannot exclude in-place changes. |
| N2 | `test_runs.py` checks changes to each input and registry pins. T6 reuses a result. T15c and `test_retry_after_last_row_uses_identical_pins_and_summary` compare recovery. Run identities and timing stay outside the summary digest. |
| N3 | H includes the four T19 chunks of 50,000, 50,000, 20,000 and 10,000 rows with four lookups. F checks first allocation, early closure, empty streams, partial chunks and read-only replay on a small PostgreSQL fixture. Use the large replay separately. |
| N4 | U measured the fresh, untraced list v2 service at 2,228.222 seconds, about 479 rows per second. The local 2,700-second ceiling leaves 471.778 seconds. Reuse took 0.071 seconds. |
| N5 | F includes `test_validation_verification.py` with 18 CLI error cases, offline GX and count-only input checks in `test_dataset.py`, private JSON in T6 and restricted failure output in T7b. Field findings remain sensitive. |
| N6 | Validation belongs in [apps/validation](../apps/validation/). Review the integration diff for any ETL drift and preserve the C8 public read boundary. A clean Windows result alone cannot establish the final Git diff. |

## Measurement limits

The cap is on live duplicate keys. A source batch can be larger. The original traced run measured a 335,079,464-byte increase during the wider write and a 668,680,978-byte peak over the service. The first excludes construction. The second includes unrelated allocations. The untraced parent reached 825.79 MiB and a separate GX probe reached 205.59 MiB. Do not add these process peaks.

V2 reads an existing completed index after loading each batch. Require exact run identity, 1,067,371 rows, 22 lookups and 22 releases, a 50,000-key maximum and separate positive key-generation and lookup measurements. The process peak includes reconstruction. Compare neither elapsed replay time nor the earlier traced runtime to N4.

**Decision E3.** The fresh-run observer can measure the encoding call and locked recount. The cached cells can remain live beyond that encoding call. The existing large run did not isolate their cost or the combined parent and child peak. F demonstrates the observer on a small import. The completed-index replay cannot reconstruct those missing fresh-run quantities. Recommend accepting the scoped evidence after V2 succeeds and explicitly deferring those extra measurements. A stricter requirement needs a separately authorized fresh profile. Never reset a completed result for profiling.

**E3 owner decision, 21 December.** Accepted as a qualified upper bound after V2 succeeded:

- The 825.79 MiB parent peak already includes the fresh run's encoding, key work, writes and locked recount.
- Adding the separate 205.59 MiB GX probe gives about 1.01 GiB. That sum is a bound, not a measured simultaneous peak. It is within the provisional 1.5 GB local ceiling.
- Working set is not commit charge, and PostgreSQL server memory is excluded.
- Per-step encoding and recount measurements are **DEFERRED**.

## Review and release decisions

| Step | Deliverable or decision |
| --- | --- |
| 5.6.1 | The thesis map separates contributions to seven FRs from downstream responsibilities. The tables here cover T1–T22 and N1–N6. |
| 5.6.2 | The operating guide covers inputs, exits, reports, refusals, recovery and privacy. The PowerShell example was reviewed as text. Execution of this exact example is **NOT VERIFIED**. |
| 5.6.3 | Dated records preserve the prior evidence. The SRS records the row-key failure mapping in §8.4 and risk decisions in §17. The owner's roadmap remains separate. |
| 5.6.4 | The read contract identifies the completed readers, policy flags, lineage and limits of duplicate evidence. It creates no new downstream implementation. |
| 5.6.5 | Technical self-review is separate from independent approval. Review the final candidate and corrected Windows evidence. Record blocking issues, decisions on limitations and the owner's exact acceptance wording and date when supplied. On 20 December the final independent review found no blocking defect. The owner accepted its recommendation on 21 December. The identity check matched, and the new m8 test passed locally. The owner formally accepted Volume 5 on 21 December: "I accept Volume 5". |
| 5.6.6 | Confirm the current base, technical and documentation diffs and file list before owner-authorized Git actions. Recheck any executable changes introduced during integration. Require Linux CI and its skip checker on the actual PR revision. Record the run and merge IDs only after confirmation. |

**In plain language:** The reports show what the engine checked and what it left untouched. The owner still needs the remaining test evidence and a clear decision about measurement limits before signing off. Update 21 December: the remaining tests passed, and the owner decided the memory limit. The owner accepted Volume 5 on 21 December.

