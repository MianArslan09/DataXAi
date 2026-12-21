# Volume 5 · Gate 5.5: Verification on real files

| | |
| --- | --- |
| Status | IMPLEMENTED. Owner evidence dated 2026-12-19 and 2026-12-20 is recorded below. The subsequent verification changes are NOT VERIFIED. Update 2026-12-21: the corrections are TESTED · POSTGRES VERIFIED · UCI VERIFIED by the V2 run. The owner FORMALLY ACCEPTED it on 2026-12-21; see the last section. |
| Authorized | 2026-12-19 by the owner: decisions P1–P5 approved, Claude Code lead developer for Gates 5.5 and 5.6 |
| Branch | `feat/volume-5-gate-5.5-verification`, from `6bd6167` at creation. PR #28 subsequently merged at `18a1228` |
| Requirements | SRS §12 (T9), §13 (T10), T15a, N1, N3, N4 |

## What Gate 5.5 proves

Gates 5.2–5.4 were tested on small, hand-built imports. Gate 5.5 runs the engine on the real files and checks the results against figures fixed in advance:

- **The demo files** (CSV, XLSX and the no-type-fault CSV). Each staged row is compared with the answer key, entry by entry (§12).
- **The UCI workbook.** Its figures are compared with those recorded in Volume 4.9 (§13). Time and memory are measured (N3, N4).

## Decisions (approved 2026-12-19)

| | Decision |
| --- | --- |
| P1 | Install `great-expectations==1.25.0` in the main environment under a constraints file, so no installed package changes |
| P2 | A new branch, starting from the Volume 5 branch head |
| P3 | A fresh disposable database, `dataxai_completion_v5` |
| P4 | Fold review items m1, m2, m3 and m5 into this gate. m4 and m6 stay accepted limitations, and m8 goes to Gate 5.6. |
| P5 | Three UCI validations: list v1 traced, list v2 timed, list v2 again as a reuse check |

P2 was first worded as "from main after the Volume 5 pull request merges". PR #28 was still open, so the branch starts from its head commit `6bd6167`. Integration with the merged main branch requires a separate owner decision.

## Changes

| File | Change |
| --- | --- |
| `apps/validation/dataset.py` | m5: a GX failure is `GreatExpectationsFailed` and a timeout is `GreatExpectationsTimedOut`, so a failed run records which one happened, by class name only. `gx_unavailable()` probes the interpreter's GX version without importing GX. |
| `apps/validation/management/commands/validate_ingestion.py` | m1: "in progress" now exits with code 3 instead of 0. m5: the command refuses before any run starts when the pinned GX is missing (`GX_UNAVAILABLE` or `GX_VERSION_MISMATCH`). |
| `apps/validation/tests/test_dataset.py` | m2: the GX child is loaded in a fresh interpreter. The test checks that analytics are off and that a swallowed network attempt still fails the child. m3: the DS01 receipt fields have four distinct values, so a swapped pairing fails. Also covers the timeout and the probe. |
| `apps/validation/tests/test_validation_command.py`, `test_row_stage.py` | m1 exit code; refusal when GX is missing; a GX timeout recorded as `FAILED`, publishing nothing |
| `scripts/verify_validation_demo.py` | T9: multiset comparison of findings, flagged and not-assessed results, holds, classifications, duplicate results and links, and one policy row per staged row. Includes the planted-copy self-test. |
| `scripts/run_uci_ingestion.py` | A fresh UCI ingestion under `interpretation-v2` and `uci-online-retail-ii` v2 (`Europe/London`), using the accepted ETL services only. A rerun resumes or rechecks the same binding. |
| `scripts/verify_validation_uci.py` | T10 figures, T15a, N1 checksums of every ETL row, N3 key-chunk size and traced memory, N4 time and peak memory, and the GX child's own peak |
| `apps/validation/tests/test_verify_validation_demo*.py`, `test_run_uci_ingestion.py`, `test_verify_validation_uci*.py` | The scripts' pure logic and safety refusals. On PostgreSQL: the 198-row sample matches its answer key entry by entry, and the ETL checksums survive validation. |

No ETL code changed (N6). The recorded legacy UCI ingestion cannot be validated, because every row is timezone-unknown (§8.5 rule 5). That is why `run_uci_ingestion.py` exists.

## Expected results

| Run | Expected |
| --- | --- |
| Demo CSV and XLSX | Receipt: 569 unresolved, 72,863 safe. Every comparison has 0 missing, 0 extra, 0 misplaced and 0 duplicated: 1,195 findings, 540 not-assessed results, 967 holds, 16,269 non-product and 2,210 unidentified-customer classifications, 341 confirmed duplicates. |
| Demo no-type-fault CSV | Receipt: 228 unresolved, 73,204 safe. 854 findings, no R01, 199 not-assessed results, 626 holds, 16,269 non-product and 2,210 unidentified-customer classifications, 341 confirmed duplicates. Use its own manifest and summary. |
| UCI, every run | 1,067,371 rows; 3,458 sign conflicts; 0 blank invoice numbers; 243,007 unidentified customers; 0 rows held for an unknown timezone; DS01 passed; ETL unchanged |
| UCI list v1, then v2 | 6,000, then 6,014 non-product rows. The first run's digest is unchanged. |
| UCI list v2 again | Returns the second run and writes no Volume 5 record |

Unit-price faults, possible duplicates and the per-analysis buckets are reported without an accepted figure. The 34,335 candidates from design note K5 are a cross-check only. The owner set the N4 target after the first measurement on 2026-12-20.

## Quick checks run on 2026-12-19 (Claude)

| Check | Result |
| --- | --- |
| New and changed SQLite tests, D7 environment (GX 1.25.0) | `test_dataset`, `test_validation_command`, `test_row_stage`, `test_verify_validation_demo`, `test_run_uci_ingestion`, `test_verify_validation_uci`: 94 passed |
| PostgreSQL, D7 environment | `test_verify_validation_demo_postgres`, `test_verify_validation_uci_postgres` and the existing `test_dataset_postgres`: 10 passed |
| Demo answer key, no database | The expected multisets built from the three real files match the hand-counted totals above |
| Ruff, Black, isort | Clean |

The initial quick checks excluded the full suite, demo and UCI runs and the main environment after the GX install. The owner ran these separately.

## Owner run

The launcher lives outside the repository, at `D:\dataxai\_local_archives\claude-reports\gate-5.5\gate55_launcher.py`. It writes its evidence to `D:\DataXAi-Benchmark-Evidence\gate55-<time>\`.

## 2026-12-20 · Owner evidence before the verification corrections

**TESTED · LOCALLY VERIFIED · POSTGRES VERIFIED · UCI VERIFIED** for the recorded Windows runs. The three demo imports matched their own answer keys in all 27 comparisons. Each comparison exercise detected the planted extra copy. The UCI workbook contained 1,067,371 rows across 22 batches. Both list versions matched the required figures, all eight dataset results passed, ETL checksums stayed unchanged and the repeat reused the second run.

The Windows regression rerun recorded 2,595 passes, no errors or failures and 43 permitted skips. All 275 validation cases passed. The first list-grant failure did not recur in isolation or in the rerun. Its cause is unconfirmed. Preserve the original evidence in `gate55-20261219-204217` and the rerun in `gate55-regression-20261220-112507-103494` outside the repository.

**N4.** The owner approved a provisional 45-minute ceiling for a fresh, untraced list v2 validation of this sealed workbook on the same machine under comparable conditions. Time only the validation service call. Exclude ingestion, profiling, evidence comparisons and reuse. The first observation took 2,228.222 seconds, 471.778 seconds inside the ceiling. Reuse took 0.071 seconds. The timed process reached 825.79 MiB. The separate GX probe reached 205.59 MiB. These two peaks cannot be added.

**N3.** The original 50,000-key maximum is supported. The 335,079,464-byte increment measured the broad write after key creation. The 668,680,978-byte peak covered the entire traced service. Neither isolates duplicate detection.

## 2026-12-20 · Verification corrections

**IMPLEMENTED · NOT VERIFIED** on the corrected files. No changes to the validation engine, ETL, rules, schema or historical evidence are part of this correction.

- `scripts/validation_verification.py` checks the sealed receipt, profile and binding. The demo verifier checks the local file and manifest digests, the sealed file digest, source, profile, version, counts and ordered batch layout before a claim. UCI preparation and verification share a registry check of all four profile fields. Preparation retains its execution-key check. Only approved failure codes and fixed fallback labels leave these three scripts.
- `scripts/validation_r07_profile.py` observes lazy key generation and the first-occurrence query separately. A fresh traced call also records the wider write, lazy encoding call, completion recount and entire service. Each stage reports calls, elapsed seconds, maximum traced bytes and maximum growth above entry. The stages overlap. A stage's growth is sensitive to allocations released during that stage. The encoding measurement covers the call, not the lifetime of cached cells.
- `scripts/verify_validation_uci.py --replay-r07` requires a matching completed run. PostgreSQL enforces a read-only repeatable snapshot. Reconstruct one verified source batch at a time, start tracing after reconstruction, build keys through the production iterator and look up the completed first occurrences. Every key must resolve. Release each chunk before the next one, and require full row coverage, one lookup per chunk and at most 50,000 keys. The reported replay peak is the largest Python allocation peak across these batch windows. The process peak includes reconstruction.
- The finished index contains all first occurrences. The original growing index and the write path have different workloads. Keep replay evidence separate from fresh-run memory and N4. Never reset a completed result for profiling.
- The owner runs quality checks, focused tests, receipt checks, the supplemental list v2 replay and the full Windows suite with the skip checker. Gate 5.5 Linux CI is **NOT VERIFIED**. Acceptance and Git integration remain separate owner decisions.

## 2026-12-21 · V2 results for the corrected files

The owner's V2 run on 20 December, `gate55-corrections-20261220-221147-263005`, finished VERIFIED.

- **TESTED · LOCALLY VERIFIED · POSTGRES VERIFIED.** The quality and migration checks exited 0. 343 focused cases passed. All three demo receipts matched before any claim. The full suite collected 2,684 tests: 2,641 passed, none failed, no errors, and 43 skips. Those are the permitted Windows skips, and none is a validation case. The skip checker exited 0. T19 passed in the full suite.
- **UCI VERIFIED** for the read-only list v2 replay: 1,067,371 rows in 22 batches, 22 lookups and 22 releases, and at most 50,000 keys. Key production peaked at 9,385,425 bytes and lookup at 25,910,589 bytes.
- N4 remains as recorded above: 2,228.222 seconds against the 2,700-second ceiling. The owner accepted E3 on 21 December as a qualified memory upper bound, recorded in the [Gate 5.6 index](validation-gate-5.6-plan.md).
- The final independent review found no blocking defect. It added a test for the row-key failure mapping in SRS §8.4, which is **TESTED**: its module passed 13 of 13 on Windows SQLite on 21 December. This section changes this plan's hash from the one pinned by the V2 launcher. Confirm the remaining files through the candidate identity check.
- The candidate identity check matched on 21 December. The owner formally accepted Gate 5.5 with Volume 5 on 21 December: "I accept Volume 5". Linux CI is **NOT VERIFIED**.
