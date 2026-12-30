# DataXAi — Project Roadmap

## Detailed Documentation

- Volume 1: [`docs/handbook/volume-01-foundations.md`](handbook/volume-01-foundations.md)
- Volume 2: [`docs/handbook/volume-02-environment-setup.md`](handbook/volume-02-environment-setup.md)
- Volume 3: [`docs/handbook/volume-03-database-auth-core.md`](handbook/volume-03-database-auth-core.md)
- Volume 4 checkpoints and current implementation state: [`docs/PROJECT_STATE.md`](PROJECT_STATE.md)

The supplied filename `volume-02-environment-repository.md` is not present in the live repository; the existing Volume 2 handbook is named `volume-02-environment-setup.md`.

## 18-Volume Roadmap

1. Foundations
2. Environment & Repository
3. Database, Auth & Core Infrastructure
4. ETL Engine
   - 4.1 ETL Prerequisites
   - 4.2 ETL Source Abstraction
   - 4.3 ETL Transform Layer
   - 4.4 ETL Load Layer
   - 4.5 PipelineRun Integration
   - 4.6 ETL Error Handling
   - 4.7–4.8 ETL Testing
   - 4.9 ETL Verification Checkpoint
5. Data Validation Engine
6. Auto-Healing Engine
7. Anomaly Detection
8. Forecasting
9. CLV
10. REST APIs
11. Dashboard
12. NLP Chatbot
13. Testing Hardening
14. Deployment
15. Production Hardening
16. Research Evaluation
17. Documentation
18. Final Repository Review

## Volume 4.3 Submilestone Status

**4.3.1 — Transform contract and alias mapping: IMPLEMENTED, LOCALLY VERIFIED, and OWNER ACCEPTED.** Current-main commit: `c406b19`.
- **4.3.1a — Duplicate canonical-column protection: IMPLEMENTED, COMMITTED, LOCALLY VERIFIED, and OWNER ACCEPTED.** Current-main commit: `35f0e8d`.
- **4.3.2 — Type Conversion: IMPLEMENTED, LOCALLY VERIFIED, and FORMALLY OWNER ACCEPTED on 2026-10-18.** See the final dated acceptance record and verification evidence in `docs/PROJECT_STATE.md`.

**4.3.3 — Dates and Business Rules: IMPLEMENTED, LOCALLY VERIFIED, and FORMALLY OWNER ACCEPTED on 2026-10-21.** Acceptance covers DT-001 through DT-007 and BR-001 through BR-004. Implementation commit: `6df1e1b` on `feat/etl-4.3.3`. Date interpretation now composes with the accepted converter and cancellation component, preserving safe/unresolved paths and explicit unknown-timezone evidence. Previously recorded verification evidence (not rerun for this documentation reconciliation): 342 focused tests passed; full suite 437 passed with zero skips; nine PostgreSQL integration tests passed; Ruff, Black, and isort passed across 124 repository Python files. See the 2026-10-21 formal acceptance record and preserved 2026-10-20 checkpoint in `docs/PROJECT_STATE.md` for verification evidence and limitations, and [`DATE_NORMALIZATION.md`](DATE_NORMALIZATION.md) for the contract.

Remaining gates:
- Volume 4.4.1 is owner accepted as recorded below; Volume 4.4.2 and all later subphases/milestones remain closed until explicit owner authorization
- any business rules beyond approved cancellation enrichment require separate owner authorization
- downstream treatment of unknown source timezones and nullable cancellation markers must be explicitly designed before loading

Date interpretation and cancellation enrichment do not complete the full ETL pipeline. Acceptance of 4.4.1 below does not authorize Volume 4.3.4, Volume 4.4.2, or later work.

Volume 4.3 must not implement Great Expectations validation, the Pydantic Validation Engine, auto-healing, anomaly detection, forecasting, CLV, or NLP/chatbot.

Volume 4.3.1 implements structural alias mapping, Volume 4.3.2 implements strict type conversion, and Volume 4.3.3 adds date interpretation and cancellation enrichment by composition. The full Volume 4 ETL pipeline remains incomplete; end-to-end loading has not been verified.

Historical configuration risk at the 4.3 acceptance checkpoint: the application's `SOURCE_DATABASE_URL` credentials failed authentication, while source-test PostgreSQL verification used a separate connection. This open-risk statement is superseded for the verified local configuration by the 2026-10-22 stabilization evidence in `docs/PROJECT_STATE.md`; configuration PR #2 is merged into main (`c8943b0`). Docker application-container startup remains unverified by that evidence. No database connection was retested for this documentation reconciliation.

Business rules:
- negative quantity is valid
- negative unit price is a fault

These business rules constrain later ETL and validation behavior; they are not decisions applied by the 4.3.1 alias mapper.

## Volume 4.4 Subphase Status

**4.4.1 - SourceBatch Serialization Contract (SER-v1): IMPLEMENTED, TESTED, LOCALLY VERIFIED according to recorded evidence, and FORMALLY OWNER ACCEPTED.** Implementation commit: `ab4567a`, branch `feat/etl-4.4.1-serialization`, [PR #3](https://github.com/MianArslan09/DataXAi/pull/3) (open according to the owner at reconciliation). The acceptance record is dated 2026-10-24; the exact earlier acceptance-decision date was not supplied.

Recorded evidence: owner-reported local 237 focused tests passed, Ruff/Black/isort and staged whitespace checks passed; owner-reported [GitHub Actions Run #17](https://github.com/MianArslan09/DataXAi/actions/runs/40003492128) succeeded with lint, 700 tests passed, 99% reported coverage, and Docker build. These are prior execution results, not fresh tests performed during documentation reconciliation. The coverage figure is the run's reported aggregate, not a serializer-specific guarantee. See the appended checkpoint in `docs/PROJECT_STATE.md` for the public API, supported fidelity, prior fixture verification, and limitations.

SER-v1 preserves supported SourceBatch representations through encoding/decoding and canonical content fingerprinting. It does not implement PostgreSQL staging, warehouse loading, transformation, validation, or end-to-end pipeline execution. Volume 4.4 Load Layer and the full ETL pipeline remain incomplete. Unknown source timezones and nullable cancellation markers still require an approved downstream loading policy.

**4.4.2 and all later subphases/milestones remain closed until explicit owner authorization.** This acceptance supersedes older blanket 4.4-closed statements only for 4.4.1. It does not authorize another implementation step or imply that PR #3 has been merged.

## Status Rule

Roadmap scope and completion labels are not proof of implementation or verification. Determine implementation status from the live code, tests, migrations, Git state, and current verification recorded in `docs/PROJECT_STATE.md`.

## Volume 3 Application Database Verification

**Volume 3 — Database, Auth & Core Infrastructure: LOCALLY VERIFIED** for local application database bootstrap and migration state (2026-10-11). This milestone owns the application schema and its migrations. The Docker/environment setup is Volume 2; this recovery is distinct from ETL Volume 4.3.1. See `docs/PROJECT_STATE.md` for the supplied migration, `showmigrations`, system-check, effective-settings, and 22-table evidence. This local verification does not claim end-to-end application behavior or production readiness.

## Latest Volume 4 Gate — 2026-10-27

<!-- DATA X AI CHECKPOINT 2026-10-27 V4.4.2 OWNER ACCEPTED -->

This checkpoint supersedes earlier current-gate statements above while preserving their historical evidence.

- **4.4.1 — SER-v1:** Remains formally owner accepted. The supplied handoff reports PR #3 merged; this update has not independently verified its remote status.
- **4.4.2 — Staging Database Schema:** IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED according to recorded prior evidence, and FORMALLY OWNER ACCEPTED on 2026-10-27. Accepted scope is five models, reversible migration, same-batch PostgreSQL composite constraints and lossless escaped JSON-text storage of authoritative SER-v1 data, including `U+0000`. Prior results: 110 focused and 810 full-suite tests passed with zero failures/skips, exit 0; system, migration-drift and quality checks passed. These checks were not rerun for documentation.
- **Git integration:** At this checkpoint the four scoped implementation/test files are uncommitted on `feat/etl-4.4.2-staging-schema` at baseline HEAD `c39da8d`. Owner plans PR and merge after documentation review. No 4.4.2 CI or merge success is claimed.
- **4.4.3 — Raw Staging Persistence:** The handoff supplies proposed design topics for a later owner-directed task: atomic batch persistence, explicit ingestion identity, positional reconciliation, bounded bulk insertion and idempotency. This update does not start design or authorize implementation. Obtain explicit authorization and review the detailed contract before implementing.
- **Remaining Volume 4:** Loader/attempt services, PipelineRun integration, error handling and end-to-end verification remain incomplete. Unknown timezone and nullable cancellation handling still require approved downstream policies. Operational/derived JSONB restrictions and full SER-v1/accounting checks remain relevant to later persistence design.

See the 2026-10-27 acceptance checkpoint in `PROJECT_STATE.md` for evidence, storage guarantees and limitations. Acceptance of the schema does not complete the Load Layer or the full ETL pipeline.

## Latest Volume 4 Gate — 2026-10-30

<!-- DATA X AI CHECKPOINT 2026-10-30 V4.4.3 OWNER ACCEPTED -->

This current checkpoint supersedes earlier gate statements, including the historical 4.4.3-not-authorized statement, without rewriting those records.

- **4.4.1 — SER-v1:** Remains formally owner accepted.
- **4.4.2 — Staging Database Schema:** Remains formally owner accepted on 2026-10-27. Verified historical Git integration: PR #4 merged on 2026-10-27, merge commit `f61fc7f`.
- **4.4.3 — Atomic Raw Staging Persistence:** IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED according to recorded evidence, and FORMALLY OWNER ACCEPTED on 2026-10-30. Accepted scope includes atomic header/record persistence, bounded bulk insertion, ingestion-scoped identity and sequencing, verified idempotent replay, conflict rejection, PostgreSQL concurrency and rollback checks, and final contract hardening.
- **Evidence:** Codex-reported initial 21 focused PostgreSQL tests, 110 staging regression tests and 831 full-suite tests passed; full suite had zero failures/skips, exit 0. Final hardening: 23 PostgreSQL tests passed, zero failures/skips, 12.58 seconds, exit 0; quality/whitespace checks passed. The full suite was not rerun after hardening. Independent source review preceded the two final tests. No tests were rerun for this documentation update.
- **Current Git boundary:** 4.4.3 implementation remains uncommitted on `feat/etl-4.4.3-raw-staging` at `f61fc7f`. Owner acceptance does not claim a 4.4.3 commit, push, PR, CI result or merge.
- **4.4.4 — Next proposed design gate:** Not implemented or automatically authorized. Obtain explicit owner authorization before starting; later milestones remain gated.

Retries must reuse the original ingestion UUID and batch number. Equal content under another valid sequential batch number remains distinct. Outer transactions govern ultimate durability; persistence retry safety does not guarantee deterministic PostgreSQL re-extraction or cross-session checkpoint recovery. See the 2026-10-30 `PROJECT_STATE.md` checkpoint for the accepted limitations and evidence provenance.

Volume 4.4 and end-to-end ETL remain incomplete. Transformation-attempt execution, ingestion finalization, replay orchestration, PipelineRun integration and warehouse publication remain future work. Unknown source timezones and nullable cancellation markers still require approved loading policies; no million-row staging throughput or full-pipeline verification is claimed.

## Latest Volume 4 Gate — 2026-10-31

<!-- DATA X AI CHECKPOINT 2026-10-31 V4.4.4 OWNER ACCEPTED -->

This checkpoint supersedes earlier 4.4.4-proposed/unauthorized statements while preserving them as historical records.

- **4.4.1 — SER-v1:** Formally accepted and merged through PR #3 (`af24048`, 2026-10-24).
- **4.4.2 — Staging Database Schema:** Formally accepted and merged through PR #4 (`f61fc7f`, 2026-10-27).
- **4.4.3 — Atomic Raw Staging Persistence:** Formally accepted and merged through PR #5 on 2026-10-30 (`52da230`). These integration records are confirmed by local Git history.
- **4.4.4 — SourceBatch Reconstruction and Replay:** IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED according to recorded evidence, INDEPENDENTLY REVIEWED, and FORMALLY OWNER ACCEPTED on 2026-10-31. The read-only Python service reconstructs one staged batch with metadata, position/count, SER-v1 and fingerprint checks; it is not an HTTP endpoint. Its implementation remains uncommitted on `feat/etl-4.4.4-reconstruction` at `52da230`; no push, PR, merge or GitHub CI success is claimed.
- **4.4.5 — Next architecture/design gate:** Not implemented, not tested and not formally accepted. Explicit owner authorization is required before starting; later milestones remain gated.

See the 2026-10-31 `PROJECT_STATE.md` checkpoint for Codex-reported results (29 reader, 23 persistence, 110 schema and 862 full-suite tests passed), independent source-review provenance, initial sandbox limitations and accepted architectural boundaries. No tests were rerun for this documentation update.

Reconstruction materializes one batch, assumes immutable committed records, and retains the existing fingerprint exclusions. Full Volume 4.4/end-to-end ETL remain incomplete. Downstream transformation execution, recovery/orchestration, ingestion finalization and warehouse publication remain outside 4.4.4; real-dataset reconstruction throughput is not verified. Unknown timezone and nullable cancellation loading policies remain pending.

## 2026-11-02 — Volume 4.4.5: Implementation and Verification Completed; Owner Acceptance Pending

<!-- DATA X AI CHECKPOINT 2026-11-02 V4.4.5 REVIEWED PENDING ACCEPTANCE -->

**IMPLEMENTED — TESTED — LOCALLY VERIFIED — POSTGRES VERIFIED — INDEPENDENTLY REVIEWED — OWNER ACCEPTANCE PENDING.**

This checkpoint supersedes historical statements that 4.4.5 was proposed, unauthorized or not implemented, without changing those historical records. Implementation and reported verification are complete; formal owner acceptance has not been recorded and is not implied by test success, independent review or documentation authorization.

The approved Option 2 service registers, starts, completes and fails attempts using existing models and application PostgreSQL. It persists exact positional SAFE/UNRESOLVED outcomes and bounded evidence with `result_payload` SQL NULL; it does not persist full transformed values or execute transformations. Hardening verifies exact SER-v1 index representations, genuine concurrent first registration and SQL NULL distinct from JSONB null.

Recorded evidence: 98 focused, 483 related and 960 full-suite tests passed, with zero failures/skips in final runs; Django, migration-drift and quality checks passed. Independent final source review found no acceptance-blocking defects; no independent test execution is claimed. See the 2026-11-02 `PROJECT_STATE.md` checkpoint for provenance, earlier failed/environment-blocked runs and architectural boundaries. No tests were rerun for this documentation update.

Live branch is `feat/etl-4.4.5-attempt-persistence` at `fe7209e`, the accepted 4.4.4 PR #6 merge baseline. Current 4.4.5 work remains uncommitted; no push, PR, merge or CI success is verified. Next action is explicit owner acceptance review, with Git integration separately authorized. **Volume 4.4.6 and later gates remain closed.** Full Volume 4.4/end-to-end ETL remain incomplete.

## 2026-11-04 — Volume 4.4.6: Formal Owner Acceptance

<!-- DATA X AI CHECKPOINT 2026-11-04 V4.4.6 OWNER ACCEPTED -->

**FORMALLY OWNER ACCEPTED — 2026-11-04.** Volume 4.4.6 is implemented and verified according to earlier reported execution: 159 focused, 483 related and 1,021 full-suite tests passed, zero failures/skips; Django, migration-drift and quality checks passed. Independent source review found no acceptance-blocking defects. No tests were rerun for this documentation update.

Accepted scope: PostgreSQL claim acquisition, renewal, expired-claim recovery, generation fencing and safe completion/failure integration, with shared `attempt_config.py` integrity validation before claim changes. No new models, migrations, Redis locks, Celery orchestration or warehouse loading. Recovery is explicit; legacy unclaimed RUNNING work is not automatically recovered; fencing covers cooperating service writers and does not guarantee exactly-once computation.

Volume 4.4.5 is formally accepted and merged through PR #7 (`cb20b6a`). This latest checkpoint supersedes historical pending/closed status statements without changing them. Detailed evidence and limitations are in the dated `PROJECT_STATE.md` checkpoint. Volume 4.4.6 Git integration remains pending on `feat/etl-4.4.6-recovery-fencing`; no PR/merge completion is claimed. **4.4.7 remains a future gated milestone, not authorized by this acceptance.** Full Volume 4.4/end-to-end ETL remain incomplete.

## 2026-11-05 — Volume 4.4.7: Formal Owner Acceptance

<!-- DATA X AI CHECKPOINT 2026-11-05 V4.4.7 OWNER ACCEPTED -->

**FORMALLY OWNER ACCEPTED — 2026-11-05; technical verification PASSED.** Volume 4.4.7 (Real UCI/PostgreSQL Loading & Performance Verification) is IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED and UCI VERIFIED within its verification-harness scope. This checkpoint supersedes earlier future-gate statements while preserving historical entries. Volume 4.4.6 is merged through PR #8 at `358677f`.

- **Owner-executed evidence:** 1,044 full-suite and 23 focused PostgreSQL tests passed; Ruff, Black, isort, Django (0 issues) and migration-drift checks passed. The isolated `dataxai_benchmark_447` database was migrated successfully. No execution was repeated for this documentation update.
- **Benchmark:** fixture 18 rows/2 batches; real pilot 50,000 rows; full resume 1,067,371 source/staged/reconstructed/outcome rows across 22 batches, all SAFE date interpretations, zero UNRESOLVED, exit 0. Batch 0 was verified/reused; batches 1–21 were new. SAFE does not mean business-validated, repaired or warehouse-ready; source timezone remains unknown.
- **Performance boundary:** 6,025.6266 seconds and about 177.14 reconciled rows/second describe the resume execution, not fresh-ingestion time or insertion throughput. Batch-9 source verification took about 369.1 seconds for an unconfirmed reason. Processing overhead is significant; resume may rescan the workbook. Full-run traced peak memory and process peak RSS were not measured; database growth is a whole-database metric. Detailed evidence, digest, provenance and limitations are in the 2026-11-05 `PROJECT_STATE.md` checkpoint; local JSON reports agree with the supplied benchmark record.
- **Git integration:** pending / NOT YET CONFIRMED for 4.4.7 on `feat/etl-4.4.7-staging-verification` at `358677f`; implementation files remain untracked. Acceptance does not establish a commit, push, PR, merge or GitHub CI result.

**Next permitted activity:** controlled documentation review and separately owner-directed Git/PR integration. Post-acceptance performance investigation is PROPOSED; no optimization or later milestone implementation is authorized. Preserve accepted SER-v1, staging, lineage, recovery, idempotency and fencing contracts. Full Volume 4.4/end-to-end ETL remain incomplete; healing, quarantine, anomaly detection, analytics publication, API orchestration and downstream loading policy are not completed by this harness.

## 2026-11-08 — Performance-phase closure

Volume 4.4.7 is owner accepted and integrated through PR #9 (`44c3d60`). Gates 1–5 are implemented, locally verified and owner accepted. Their work covers bounded profiling, writer snapshot reuse, validated persisted-payload hashing, and exact flat-string comparisons before and after dtype construction. Performance-series Git integration is **PENDING**.

Gate 5 acceptance on November 8 includes the historical fresh-run qualification. The proposed 5k replay criterion was **NOT MET** (2.374 s saved against 3.166 s); separate owner acknowledgment is pending. See the [November 8 project-state checkpoint](PROJECT_STATE.md#2026-11-08--performance-optimization-gates-15-closed-and-owner-accepted). Next comes owner documentation review and separately authorized Git integration planning. Volume 4.4 remains incomplete; no Gate 6 or Volume 4.5 work is authorized.

## 2026-11-10 — Volume 4.5.2: Formal Acceptance

<!-- DATAXAI CHECKPOINT 2026-11-10 V4.5.2 ROADMAP -->

Volume 4.5.2 — Single-Batch PipelineRun Integration is **FORMALLY OWNER ACCEPTED**.

The accepted scope integrates synchronous single-batch coordination, a protected optional PipelineRun-to-TransformationAttempt association, transactional terminal projection, established claim-generation fencing, controlled failure handling, verified replay and PostgreSQL regression coverage.

Owner-reported verification:

- 1,137 full-regression passes with 42 conditional skips, exit 0.
- 42 separately passing Gate 2–4 historical compatibility checks.
- 3 final hardening passes.
- Passing Django system and migration-drift checks.
- Passing Ruff, targeted Black, isort and Git whitespace checks.
- Passing independent architecture and code review.

Implementation branch: `feat/etl-4.5.2-pipeline-run`.

Integration baseline: PR #10 merge `d7ae559`.

Git integration remains pending at this checkpoint. The seven historical evidence artifacts are excluded.

This checkpoint supersedes earlier roadmap statements that Volume 4.5 implementation was unauthorized, without rewriting those historical records.

Volume 4.5.3a and 4.5.3b remain separately gated. No next-phase implementation is authorized through the 4.5.2 integration workflow.

## 2026-11-10 — Volume 4.5.3a Acceptance Checkpoint

<!-- DATAXAI CHECKPOINT 2026-11-10 V4.5.3A ROADMAP -->

**Volume 4.5.3a — Sequential Multi-Batch Coordination and Staged-Range Continuation: FORMALLY OWNER ACCEPTED.**

Accepted implementation:

- Sequential execution across multiple staged source batches.
- Live CSV, Excel, and PostgreSQL source traversal through existing adapters.
- Explicit inclusive staged-range execution and replay.
- Immutable execution summaries with batch and row accounting.
- Controlled stop-on-failure behavior.
- Preservation of staging lineage, transformation-attempt identity, transactional result integrity, idempotent replay, and claim-generation fencing.
- No new database migration.

Verification evidence: owner-reported full regression of 1,161 passed, 42 conditional skips, zero failures, exit 0, and 175.30 seconds. Focused verification reported 24 coordinator tests passed and 31 existing single-batch tests passed.

Implementation commit: `a9be83e`.

Branch: `feat/etl-4.5.3a-multi-batch`.

Base: Volume 4.5.2 merged `main` at `8277ac0`.

Documentation Git commit, PR, GitHub CI, and merge remain pending at this dated checkpoint.

**Next gate:** Volume 4.5.3b requires independent authorization and verification of immutable-input scope, durable completion evidence, and controlled ingestion finalization.

Volume 4.5.3a does not prove whole-ingestion completeness, finalize ingestion status, perform automated healing, publish warehouse data, or authorize Volume 4.5.3b development.

This checkpoint supersedes older planning-only status statements without deleting historical records.

## 2026-11-25 — Current milestone and integration

Volume 4.5.3a is integrated through PR #12. React and frontend CI are integrated through PR #13. The active 4.5.3b technical commit is `2c0df0c`. Bound CSV/Excel completion, recovery and receipt acknowledgment are implemented and technically verified on Windows with PostgreSQL and UCI. The owner formally accepted the verified bound CSV/Excel scope on 2026-11-25 with the documented limitations; integration into main remains pending. Native Linux durability and production parser-account isolation remain open. See the [November 25 project-state checkpoint](PROJECT_STATE.md#2026-11-25--volume-453b-evidence-gated-ingestion-completion).

The next action is the separate documentation commit and a reviewed pull request against main. Volume 4.6 (error handling) remains unauthorized. Business validation, healing, warehouse publication and predictive services remain separate roadmap work.

## 2026-11-26 — Volume 4.6 Gate 1 integration checkpoint

<!-- DATAXAI CHECKPOINT 2026-11-26 V4.6 GATE1 ROADMAP -->

Volume 4.5.3b is integrated through PR #14 at `642d10fe1867375220db2b585a559f7d3e41a7e7`; the earlier pending-integration statement is historical. Its accepted bound CSV/Excel completion guarantees and limitations remain in force.

Volume 4.6 Gate 1 is IMPLEMENTED, TESTED and LOCALLY VERIFIED within its focused scope: a pure safe-diagnostic classifier in `apps/etl/error_handling.py` and focused tests in `apps/etl/tests/test_error_handling.py`, technical commit `29eb0a38496558b3de564e745563fc5ef0336d79`. Prior Codex evidence records 101 passing focused tests, zero failures/skips, and passing Ruff, Black, isort and whitespace checks. The owner reports an independent source assessment with no blocking defects and authorizes Git integration, including a merge commit conditional on all specified PR checks passing. No separate formal acceptance or independent test execution is inferred.

Safe catalog descriptors and conservative recovery guidance preserve existing exception behavior. No persistence, migration, state transition, retry orchestration, service instrumentation or frontend API is added. Diagnostics do not establish retry eligibility or committed state. See the [dated project-state record](PROJECT_STATE.md#2026-11-26--volume-46-gate-1-verification-and-authorized-git-integration) for evidence, limitations and the integration conditions. Tests were not rerun for this checkpoint; PR, CI and merge remain pending at its preparation.

Gate 2 (Source and Cleanup Correctness) and Gate 3 are not implemented and not yet authorized. Volume 4.6 remains incomplete. Volumes 4.7–4.8 ETL testing and 4.9 verification remain later gates; this checkpoint establishes no independently approved detailed scope for them.

## 2026-11-26 — Volume 4.6 Gate 2 locally accepted; manual Git integration pending

<!-- DATAXAI CHECKPOINT 2026-11-26 V4.6 GATE2 ROADMAP -->

Gate 1 is integrated through [PR #15](https://github.com/MianArslan09/DataXAi/pull/15) at c70ffd14899ac69792d18d93bb109ca9f46e31f5. Its earlier pending-integration statements remain historical. Gate 2 — Source and Cleanup Correctness — is IMPLEMENTED, TESTED and LOCALLY VERIFIED within its reported scope, and the owner accepts that implementation and its targeted review corrections.

Completed work covers accurate source opening/parsing failures, safe diagnostics, primary-error-preserving cleanup and snapshot verification only after successful cleanup. The two independent source-review findings were corrected: generic ETLError wrapping now preserves recognized database classification through restricted trusted causes, and adapter diagnostics omit source paths/worksheet/table names while retaining internal metadata and lineage. No new exception hierarchy, migrations, lifecycle states, retry orchestration, APIs or CI changes were added.

Separate prior evidence: original focused run 83 passed; original selected regression run 239 passed and one POSIX directory-fsync skip on Windows; final correction/affected-compatibility run 160 passed with zero failures/skips. These overlapping counts must not be combined, and the original regression run is not post-correction verification. Targeted Ruff, Black, isort and whitespace checks passed. No tests were rerun for this documentation update. See the [dated project-state checkpoint](PROJECT_STATE.md#2026-11-26--volume-46-gate-2-local-owner-acceptance-and-manual-integration-handoff) for implementation, review provenance and limitations.

Native POSIX durability, the full allowed parser-version matrix and new live PostgreSQL/full-backend/Docker/UCI verification are not established by Gate 2's focused checks. Original exception chains remain potentially sensitive; recovery guidance never authorizes retries. All previously accepted source, staging, lineage and completion contracts remain in force.

Gate 2 remains uncommitted on codex/etl-4.6-gate2 in D:\dataxai-etl-4.6-gate2. Automated Git integration authorization is withdrawn; the owner will manually perform Git integration and review CI. Gate 2 is not merged and its CI verification is pending. Gate 3 is not implemented or authorized. Volume 4.6 remains incomplete; 4.7–4.8 testing and 4.9 verification remain separately gated without newly approved detailed scopes.


## 2026-11-27 — Volume 4.6 Gate 3 locally accepted; integration and formal closure pending

<!-- DATAXAI CHECKPOINT 2026-11-27 V4.6 GATE3 ROADMAP -->

This dated checkpoint supersedes earlier current-status summaries while preserving the roadmap structure and historical records. Gate 1 — Failure Classification — is accepted and merged through [PR #15](https://github.com/MianArslan09/DataXAi/pull/15) at `c70ffd14899ac69792d18d93bb109ca9f46e31f5`. Gate 2 — Source and Cleanup Correctness — is accepted and merged through [PR #16](https://github.com/MianArslan09/DataXAi/pull/16) at `6e2f4658cd4651fbe86113f1ffcfd33a1fca887e`.

Gate 3 — Coordinator Diagnostics and Failure Verification — is IMPLEMENTED, TESTED, LOCALLY VERIFIED and POSTGRES VERIFIED within the recorded scope, independently reviewed and corrected, and FORMALLY OWNER ACCEPTED on 2026-11-27. It provides safe coordinator operation/stage diagnostics using existing identities and classifier contracts, visible safe JSON alongside structured extras, best-effort logging/serialization isolation, terminal-failure distinction and nested reporting without duplicate primary observations. Existing transaction, lifecycle, fencing, explicit recovery, lineage, snapshot and completion-proof contracts are preserved.

The independent reviews covered ten initial files and three corrected files. Both findings were resolved: ordinary logging now renders the safe projection, and recovery/acknowledgment tests verify exact final accounting as well as prior identity preservation. No further blocking defects were identified within the reviewed scope. See the [November 27 project-state checkpoint](PROJECT_STATE.md#2026-11-27--volume-46-gate-3-formal-local-acceptance-and-manual-integration-handoff) for the ten-file inventory, detailed resolutions, provenance and limitations.

Separate evidence: Codex's initial 51 focused passes, 218 selected compatibility passes, and corrected 55 focused passes (zero failures/skips); passing targeted Ruff, Black, isort and whitespace checks; and the owner's 16 PostgreSQL passes in 24.62 seconds (zero failures/skips) against the corrected implementation and isolated disposable local databases. Counts overlap and must not be summed; the 218-test selection was not rerun after corrections. The first PostgreSQL attempt had 16 fixture setup errors due to stopped containers; after Docker Desktop startup and required role-permission confirmation, the same selection passed without implementation changes. No tests were rerun for this documentation update.

Verification covered three real pre-commit connection interruptions, three simulated post-commit acknowledgment losses, one broken logging handler and nine existing rollback, expiry/fencing, lifecycle, acknowledgment and corruption checks. Post-commit acknowledgment loss was simulated after real commits; production network partitions, crashes and crash durability are not certified. Logging is best-effort, exception chains remain sensitive, and recovery guidance never authorizes automatic retries. Prior Volume 4.4/4.5 limitations remain in force; SAFE is date interpretation, not business validation. No full UCI ingestion, million-row benchmark, local full-backend regression or Docker build was run during Gate 3. No new models, migrations, retries, repair workflows, APIs or frontend features were introduced. The selected required PostgreSQL tests already enforce availability through `application_postgres`; no CI change was necessary.

All three Volume 4.6 technical gates are locally verified or previously integrated. Gate 3 remains uncommitted in `D:\dataxai-etl-4.6-gate3` on `feat/etl-4.6-gate3`, baseline HEAD `6e2f4658cd4651fbe86113f1ffcfd33a1fca887e`. Separate technical and documentation commits, GitHub CI and merge remain pending for manual owner execution. **Formal Volume 4.6 closure remains pending successful integration into main.**

**Next planned milestone: Volume 4.7, after formal Volume 4.6 closure**, subject to separate scope review and explicit owner authorization. No new Volume 4.7 requirements are established and no implementation is authorized here. Volumes 4.8 and 4.9 retain their separately gated roadmap roles. Current work stops after the three authorized documentation updates and reporting; Git integration and the Excel tracker remain owner-controlled.

## 2026-11-27 — Volume 4.6 closed and Volume 4.7 Gate 1 accepted

| Milestone | Status and next step |
| --- | --- |
| Volume 4.6 | Formally owner accepted and merged through [PR #17](https://github.com/MianArslan09/DataXAi/pull/17) at `21d32aed329f4eca62c76ccd4c87d01ea36d5bba`. All three CI jobs passed. |
| Volume 4.7 Gate 1 | Real PostgreSQL Source Integration and Required Verification is implemented, independently reviewed, locally PostgreSQL-verified and formally owner accepted. Separate technical and documentation commits, push, PR, candidate CI and merge remain pending. |
| Volume 4.7 Gate 2 | CSV/XLSX cleanup-failure verification is approved within the two-gate plan. Implementation awaits separate owner authorization. Volume 4.7 remains incomplete. |
| Volumes 4.8 and 4.9 | The roadmap retains 4.8 for ETL testing and 4.9 for the ETL Verification Checkpoint. |

The [Gate 1 acceptance record](PROJECT_STATE.md#volume-47-gate-1-acceptance) distinguishes the prior Volume 4.6 CI results from Gate 1's local verification and records the limits of the interruption and replay evidence.

## 2026-11-27 — Volume 4.7 Gate 2 accepted and ready for final integration

This checkpoint supersedes earlier pending Gate 1 integration and Gate 2 implementation summaries while preserving historical records and the established roadmap structure.

| Milestone | Current status |
| --- | --- |
| Volume 4.7 Gate 1 | Formally accepted and merged through PR #18 at `01f58f3a15a0a401d0cc1d9d031b34379e815f02`. The reviewer independently confirmed the merge. Candidate CI passed according to the owner and was not independently reinspected at the owner's request. |
| Volume 4.7 Gate 2 | IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED, independently reviewed and FORMALLY OWNER ACCEPTED within the recorded scope. CSV/XLSX parser cleanup failure preserves committed work and prevents premature sealing. Explicit recovery and read-only sealed acknowledgment preserve the original execution. |
| Volume 4.7 closure | Ready for final integration. Gate 2 technical and documentation commits, push, PR, candidate CI and merge remain pending. Formal closure requires Gate 2 merge and verified integration. |
| Volume 4.8 | Pending separate planning and owner authorization within ETL Testing. |
| Volume 4.9 | Retains the ETL Verification Checkpoint role. |

Gate 2 changed one integration test file. Independent static source review found no blocking findings and required no correction cycle. Prior Codex evidence includes passing static checks and two database-free cleanup regressions in 4.31 seconds. The owner reports four PostgreSQL passes in 12.24 seconds with zero failures, errors or skips and successful environment restoration. The XML remains owner-retained evidence in Downloads. Detailed commit identities, guarantees, report provenance and limitations are recorded in the [Gate 2 acceptance checkpoint](PROJECT_STATE.md#volume-47-gate-2-acceptance).

The cleanup fault and post-commit acknowledgment loss are deliberate simulations. Production network partitions and crash durability remain unverified. SAFE covers date interpretation, business validation remains separately gated, and the test timing establishes no throughput result. Full local regression was not run. Preserve focused acceptance boundaries, false-positive checks, exact state comparisons and independent review before expensive manual verification.

## 2026-11-30 — ETL verification roadmap and Future Enhancements

Volume 4.7 is formally closed through PRs #18 and #19. The owner formally accepted Volume 4.8 Gate 1 on November 29, 2026. After PR #20 merged and independent review confirmed the Linux evidence on profile L, the owner formally accepted Gate 2 and closed Volume 4.8 on November 30, 2026, within its verified scope and documented limitations. Documentation integration remains pending separate owner-controlled Git actions. [Project state](PROJECT_STATE.md#2026-11-30-reconciliation-of-volumes-47-and-48) · [Qualification evidence](etl-environment-qualification.md)

**Next planned milestone — Volume 4.9, Final ETL Verification Checkpoint.** Implementation requires separate owner authorization and approval of a bounded plan covering the existing evidence, remaining ETL limitations, downstream loading policies and the staging-to-validation integration boundary. Volume 5 remains a subsequent milestone.

**Future Enhancements.** The owner has deferred multi-shop and multi-tenant SaaS functionality. The current product serves a single business with role-based access control. If the thesis explicitly requires either deferred capability, academic requirements reconciliation remains outstanding. Tenant models, migrations and multi-shop infrastructure are outside current implementation scope.

## 2026-12-03 — Proposed: shop-specific column mapping for sales imports

**Status: Proposed — subject to owner approval.** Not approved, not implemented, NOT VERIFIED. No implementation date is set. This section records a feasibility review only; no code was changed. Volume 4.9, its gates and its acceptance records are unchanged, and so is the accepted 4.3.1 fixed alias mapping.

**Need.** A shop uploads its existing sales export without renaming columns, for example with "Order ID", "SKU" and "Qty" instead of "Invoice", "StockCode" and "Quantity". On the first import it previews and confirms the suggested matches. Later imports of the same export reuse the confirmed mapping. The accepted 4.9 loading rules already list this as an open item for future planning ("Shop headers that differ from the template", `docs/etl-loading-policies.md` §10); that record is unchanged.

**Scope.** One business: the 2026-11-30 single-business decision stands, and multi-shop and multi-tenant work stays deferred. CSV and XLSX imports through the bound snapshot path (4.5.3b) only. "Shop-specific" means this business's own export layouts. Not included: changing values (derived fields, unit conversion), per-source date formats or timezones, exports that mark returns differently (for example a "Type" column instead of a negative quantity or a "C" invoice prefix), and PostgreSQL mapping.

**Feasibility verdict: feasible within the current architecture.** It depends on no unresolved architecture decision. The open decisions below choose between workable options.

| Topic | Finding (code read at `main` `1c006e5`) |
| --- | --- |
| Where required headers are enforced | Three checks require the eight `CANONICAL_COLUMNS` before anything is staged: the snapshot's raw CSV header screen (`_csv_header_width` in `apps/etl/source_snapshots.py`), the CSV reader (`CsvSource.extract`) and the Excel reader (`ExcelSource._extract_batches`). `SourceBatch.__post_init__` checks again. |
| Where the mapping must run | In those three places, on the header only, before the checks: export label → canonical source name. Values, row order and row count would be untouched. Unmapped extra columns would keep their labels, as today. |
| What stays unchanged | `CANONICAL_COLUMNS`, the `SourceBatch` contract, SER-v1, staging, `load_source_batch`, the 4.3.1 `AliasMapper` and `ALIAS_MAP`, date and type interpretation, `interpretation-v2` outcomes and the planned ETL-to-Validation hand-off. Every layer after the reader would still see the canonical names. |
| Difference from 4.3.1 | 4.3.1 is a fixed rename in code from the eight canonical source names to warehouse names. It runs after staging and is the same for every file. This proposal is a business-confirmed, versioned rename from an export's own labels to those eight names, applied while reading. The two would run in sequence: export label → canonical source name (proposed) → warehouse name (4.3.1, unchanged). |
| Original file and headers | The retained snapshot already keeps the exact uploaded bytes, including the original header row. The preview would read the same snapshot that the import then binds, so what was confirmed is exactly what is imported. Row positions and source names would not change, so `(ingestion, batch, position)` lineage is unchanged, and the pinned label → name pairs trace each staged column back to its original label. |
| Retries keep their original mapping | The mapping pairs, version and digest would go into the ingestion's parser recipe, which the completion-proof binding digest already covers. `_verify_binding`, used by `bind_file_ingestion`, sealing and `complete_bound_ingestion`, rebuilds the scope from the stored recipe and refuses any mismatch. A retry or recovery would therefore use the mapping it was bound with, even after a newer version is confirmed. |
| Two exports from the same shop | Each export type would be a named import source, for example "POS export" and "Online store export", with its own mapping versions. The user chooses the source at upload, and the system never switches source silently. The same label can mean different things in each source, such as "Amount" as a line total in one and a unit price in another. A recorded header signature lets the system flag a changed layout, or a file whose layout matches another source. Identical headers cannot tell two sources apart, so the source the user selects always decides (AC-7). |

**Contract changes and prerequisites.**
- The CSV and Excel readers and the snapshot CSV screen accept an optional header mapping. Without one, behaviour is unchanged.
- `CsvScope`, `ExcelScope` and the parser recipe carry the mapping only when one is used. Unmapped imports keep today's `file-parser-v1` recipe byte for byte, so existing completion proofs stay valid. `_verify_binding` restores the mapping from the stored recipe.
- New append-only records, with a migration: an import source and its confirmed mapping versions (pairs, header signature, who confirmed and when). A confirmed version is never edited; a change creates a new version.
- A read-only preview service reads the header and a few sample rows from the snapshot, suggests matches and lists problems. It stages nothing.
- Prerequisites: the Volume 10 upload and submission flow, and role decision RC-2 on who may confirm a mapping.

**PostgreSQL: a separate limitation.** `PostgresSource` selects the canonical column names in its query (`apps/etl/sources/postgres_source.py`), and PostgreSQL ingestions have no parser recipe or completion proof in which to pin a mapping. PostgreSQL sources keep the existing requirement that the table already uses the canonical names. This does not block the CSV/XLSX proposal.

**Recommended placement.**
- **ETL prerequisite** (reader mapping, recipe pinning, mapping records, preview service): the first separately authorized sub-step of Volume 10, in its import part (the requirements traceability matrix calls it V10a: submission records and dispatch). The feature is only useful once users upload through the product, and Volumes 5–9 read canonical staged data and do not need it. Placing it here also avoids reopening the Volume 4 ETL milestones.
- **Import API** (upload, preview, confirm, save and reuse): Volume 10, with the upload endpoint and submission receipt (FR-05) and missing-column reporting (FR-06).
- **Confirmation screen:** Volume 11.

**Acceptance criteria.**
- **AC-1.** A CSV or XLSX file with the eight canonical headers imports with no extra setup. Staged rows, outcomes and receipt totals match today's, its parser recipe is byte-identical, and ingestions bound before the change still verify and recover.
- **AC-2.** The same data with renamed headers ("Order ID", "SKU", "Qty" and so on), after one confirmation, gives the same staged values at every position, the same outcomes and the same receipt totals as the canonical file.
- **AC-3.** Before anything is staged, the preview shows missing required fields, duplicate or blank headers, two columns mapped to one field, a mapped column that clashes with an existing canonical-name column, and ambiguous labels. Labels such as "Amount", "Total", "Value" or "Unit Cost" are never pre-selected as the unit price (`Price`); the user must choose and confirm that the column is the selling price per unit. Confirmation is refused until every problem is resolved.
- **AC-4.** A later file whose header layout differs from the confirmed version, because a column was added, removed or renamed, stops for review instead of reusing the mapping. A confirmed change creates a new version.
- **AC-5.** A retry or recovery of an earlier import keeps the mapping pinned in its own recipe, even after a newer version exists. Binding verification refuses a different mapping.
- **AC-6.** Two import sources keep separate mappings. A file that matches another source's layout is flagged, never switched silently. PostgreSQL behaviour is unchanged.
- **AC-7.** Two sources with identical headers but different meanings are handled by the user's selection, never by the headers alone. Example: `Amount` is the unit price in the till export and the line total in the online export. The same file gives the till mapping when the till source is selected and the online mapping when the online source is selected, and DataXAi never guesses the source from those headers. When the selected source supplies only a line total and no unit price, the preview asks for a unit-price column and confirmation is refused until one is mapped.

**Open owner decisions.**
1. Approve or reject this proposal and its placement.
2. Recipe versioning for mapped imports: a new recipe contract name, such as `file-parser-v2`, used only for mapped imports (recommended), or an optional member in `file-parser-v1`.
3. Where the mapping records live: `apps/etl` (recommended) or a separate app.
4. Rename while reading (recommended), or stage the original labels and map later. The second option keeps the original labels in staging, as the §10 item suggests, but changes the accepted SER-v1 and 4.3.1 contracts.
5. Exports that lack a required field, such as no customer ID on walk-in POS sales or no country for a domestic shop: refuse in the first version (recommended), or allow a declared-absent field.
6. Derived fields, such as a line-total "Amount": not supported in the first version (recommended), because computing a price would change values before staging. On many Pakistani bills "Rate" is the unit price and "Amount" is quantity × rate.
7. The list of known labels used for suggestions, for example "Bill No" → `Invoice` and "Rate" → `Price`.
8. Who may confirm a mapping. This depends on role decision RC-2.

**Note added 2026-12-22.** This text was written on 2026-12-03 and is added here unchanged. Its status is still Proposed. The upload and submission flow it names as a prerequisite has since been delivered in Volume 10a (PRs #25 and #26). Compare the code findings with the current `main` before making a decision.

## 2026-12-12 — Volume 10a integrated

Volume 10a is formally accepted: sales file submissions, Manager-started processing and sealed receipts, with the live frontend screens. The backend merged through PR #25. The frontend and the acceptance record are in PR #26. The evidence and remaining limits are in the [December 12 project-state record](PROJECT_STATE.md#2026-12-12--volume-10a-accepted-sales-file-submissions-processing-and-receipts). Open follow-ups: browser token renewal after 5 minutes, live worker-stop and Redis-outage runs, and an account-management API. Volume 5 continues under its own gates.

## 2026-12-15 — Sales import screens and next integration

[PR #26](https://github.com/MianArslan09/DataXAi/pull/26) merged the accepted Volume 10a frontend. [PR #27](https://github.com/MianArslan09/DataXAi/pull/27) improves dashboard navigation, execution progress and sealed receipts. The [15 December checkpoint](PROJECT_STATE.md#2026-12-15--sales-import-interface-and-single-business-scope) separates frontend regression results from the pending live review.

The next proposed API work covers the Admin user directory, account creation and activation controls for the existing business. Multiple users can already sign in. The November 30 decision to defer multi-business operation still applies. Business registration, reassignment and tenant isolation remain future enhancements. Validation and predictive modelling keep their separate gates.

## 2026-12-22 — Volume 5 integrated and one main workspace

Volume 5 merged through [PR #29](https://github.com/MianArslan09/DataXAi/pull/29) at `df14a4d`, and Linux CI passed. Development now continues in one folder, `D:\dataxai`. See the [December 22 project-state record](PROJECT_STATE.md#2026-12-22--volume-5-integration-and-single-workspace).

Volume 6 stays closed until the owner authorizes it. The Admin account-management API and the column-mapping proposal above also await owner decisions.

## 2026-12-22 — Security Gates 1 to 3

The owner approved three security gates: secrets and database access, login and upload limits, and server-side sign-out. They are implemented and tested, and the owner accepted them on 2026-12-23. Git integration and rollout are pending. See the [project-state record](PROJECT_STATE.md#2026-12-22--security-gates-1-to-3) and the [rollout steps](security-settings.md#5-rollout-on-the-owners-computer).

HTTPS and the remaining production hardening stay in Volume 15.

## 2026-12-24 — Security Gates 1 to 3 in use

The security gates merged through [PR #31](https://github.com/MianArslan09/DataXAi/pull/31), and Linux CI passed. They now run on the owner's computer with a rebuilt worker. See the [project-state record](PROJECT_STATE.md#2026-12-24--security-rollout-and-worker-rebuild).

The next work still needs an owner decision: the Admin account-management API, the column-mapping proposal or Volume 6.

## 2026-12-25 — Validation API and screens integrated

The Manager can run the Volume 5 validation engine from the website and read its results. The owner accepted this work on 2026-12-25, and it merged through [PR #33](https://github.com/MianArslan09/DataXAi/pull/33). The rollout to the owner's computer is pending. See the [project-state record](PROJECT_STATE.md#2026-12-25--validation-api-and-screens-accepted). Volume 6 still needs separate authorization.

## 2026-12-25 — Column mapping approved and step S1.1 accepted

On 2026-12-24 the owner approved the column-mapping work as Stage 1 of the DataXAi Standard Sales Format, in steps S1.1 to S1.5. The 3 December proposal above keeps its original text. Where the approved decisions differ from its recommendations, the decisions apply:

- Mapping records will live in `apps/submissions`, not `apps/etl`. The ETL receives a plain mapping object and needs no migration.
- Customer ID may be declared "not supplied". So may the product code or the product name, as long as the other one is mapped. The product name may also be used as the code. Country is always "not supplied" for mapped files.
- Unmapped columns are not staged. The original snapshot stays the bound source.
- A line total without a unit price stops the import. No price is computed.

Rename while reading, and the `file-parser-v2` recipe for mapped files only, were adopted as recommended.

| Step | Content | Status |
| --- | --- | --- |
| S1.1 | The ETL reads CSV and XLSX files through a confirmed mapping | FORMALLY OWNER ACCEPTED on 2026-12-25; Git integration pending |
| S1.2 | Mapping records, inspection and preview, the API and the `pk-retail` profile | Needs the owner's go-ahead |
| S1.3 | Screens, the order-sheet template and a live run | Later |
| S1.4 | Title rows and separate date and time columns | Only if needed |
| S1.5 | `rules-v1.2` for a shop's return convention | A short design first |

At the ETL level, S1.1 covers AC-1, AC-5 and the reading part of AC-4. For AC-2, three different layouts stage the same rows, row keys and totals. A mapped CSV is read as text, by decision, so its staged values can differ from the same data in a canonical CSV. AC-3, AC-6, AC-7 and the review step of AC-4 belong to S1.2. See the [project-state record](PROJECT_STATE.md#2026-12-25--standard-sales-format-step-s11-accepted) and the [contract](import-mapping-contract.md).

## 2026-12-25 — Step S1.2 accepted

The owner accepted S1.2 on 2026-12-25: mapping records, header inspection and preview by the worker, the API and the `pk-retail` profile. See the [project-state record](PROJECT_STATE.md#2026-12-25--standard-sales-format-step-s12-accepted).

| Step | Status |
| --- | --- |
| S1.1 | FORMALLY OWNER ACCEPTED; committed locally |
| S1.2 | FORMALLY OWNER ACCEPTED on 2026-12-25; committed locally; not live |
| S1.3 | Next: screens, order-sheet template, migration and worker rebuild, live run |
| S1.4 | Only if needed |
| S1.5 | A short design first |

Against the acceptance criteria above:

- **AC-3.** The preview request refuses missing required fields, repeated fields, a reused column and unusable or repeated headings before anything is read. `Amount`, `Total`, `Value` and `Cost` are never suggested as the unit price, and confirmation needs an explicit "selling price per unit". A mapped file stages only its mapped columns, so a clash with an existing canonical-name column cannot reach staging.
- **AC-4.** Every file for an import source stops for the Seller's confirmation; the inspection shows whether its header equals the latest confirmed version. A change in columns or facts creates a new version.
- **AC-6.** Each import source keeps its own versions. The inspection lists other sources with exactly the same header; it never switches source.
- **AC-7.** The source is always the one the Seller selected at upload. No dedicated test pairs two sources with identical headers and different meanings; that is covered by design, not by a test. A line total without a unit price cannot be confirmed.

## 2026-12-26 — Step S1.3 accepted

| Step | Content | Status |
| --- | --- | --- |
| S1.1 | Reading files through a confirmed mapping | Accepted 2026-12-25 |
| S1.2 | Mapping records, preview, confirmation, API, `pk-retail` | Accepted 2026-12-25 |
| S1.3 | Screens, order sheet, migrations, worker rebuild, live run | Accepted 2026-12-26 |
| S1.4 | Title rows above the header, separate date and time columns | Only if a real shop file needs it |
| S1.5 | The declared return convention in validation (`rules-v1.2`) | Next: a short design for the owner first |

Open decisions: removing customer ID values from the preview API, and making the layout an explicit choice once a shop has layouts.

## 2026-12-26 — Step S1.5 accepted

| Step | Status |
| --- | --- |
| S1.1 to S1.3 | Accepted, committed locally |
| S1.4 | Deferred until a real shop file needs it |
| S1.5 | Accepted 2026-12-26 on quick checks; PostgreSQL and the full suite are left to CI |

Next: push `feat/etl-import-mapping`, open one pull request for S1.1 to S1.5, and after the merge rebuild the worker. Each step needs the owner's approval.

## 2026-12-29 — Step S1.6 accepted

| Step | Status |
| --- | --- |
| S1.1, S1.2, S1.3, S1.5 | Accepted, committed locally |
| S1.4 | Deferred until a real shop file needs it |
| S1.6 | Accepted 2026-12-29 on quick checks: sales channel, no customer IDs in previews, explicit layout choice |

This closes the two open decisions noted on 2026-12-26. Next: push `feat/etl-import-mapping`, open one pull request for S1.1 to S1.6, merge, rebuild the worker, apply `submissions 0003` and import the three UCI layout files live. No more import features before Volume 6. Each step, and Volume 6 itself, needs the owner's approval.

## 2026-12-30 — Standard Sales Format closed

| Step | Status |
| --- | --- |
| S1.1, S1.2, S1.3, S1.5, S1.6 | Accepted, merged through [PR #35](https://github.com/MianArslan09/DataXAi/pull/35) and live |
| S1.4 | Deferred until a real shop file needs it |

Three simulated shop layouts of the same UCI sales were imported live and gave the same 316 sales. See the [project-state record](PROJECT_STATE.md#2026-12-30--standard-sales-format-merged-live-and-closed). No real shop file has been tested. Next: a one-page plan for Volume 6, which stays closed until the owner authorizes it.
