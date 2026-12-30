# DataXAi Agent Instructions

## Project

DataXAi — Auto-Heal ETL Pipelines & Predictive Analytics Platform for Pakistani E-Commerce SMEs.

Repository: `D:\DataXAi`

## Source of Truth

Use this priority whenever sources disagree:
1. Live code, tests, migrations, and actual Git state.
2. `docs/PROJECT_STATE.md`.
3. `docs/handbook/volume-01-foundations.md`.
4. The live Volume 2 handbook file, currently `docs/handbook/volume-02-environment-setup.md`.
5. `docs/handbook/volume-03-database-auth-core.md`.
6. `docs/PROJECT_ROADMAP.md` for future intended work.

The requested path `volume-02-environment-repository.md` is absent from the live checkout. Never treat historical documentation or a roadmap's “Done” label as proof of current verification.

## Milestone-Gated Development

- Inspect the live implementation, tests, migrations, settings, documentation, and CI before changing anything.
- Implement one approved sub-step at a time, verify that sub-step for real, report the result, and stop for approval.
- Never silently continue into another milestone or implement a later volume early.
- Volume 4.3.1 (transform contract and alias mapping) is implemented at current-main commit `c406b19`, locally verified, and owner accepted. Volume 4.3.1a (duplicate canonical-column protection) is implemented, committed at current-main commit `35f0e8d`, locally verified, and owner accepted. Volume 4.3.2 (Type Conversion) is IMPLEMENTED, LOCALLY VERIFIED, and FORMALLY OWNER ACCEPTED on 2026-10-18. Volume 4.3.3 (Dates and Business Rules, DT-001 through DT-007 and BR-001 through BR-004) is IMPLEMENTED, LOCALLY VERIFIED, and FORMALLY OWNER ACCEPTED on 2026-10-21; implementation commit `6df1e1b`. Volume 4.4.1 (SourceBatch Serialization Contract, SER-v1) is IMPLEMENTED, TESTED, LOCALLY VERIFIED according to recorded evidence, and FORMALLY OWNER ACCEPTED; implementation commit `ab4567a`, PR #3. Acceptance is recorded in the 2026-10-24 checkpoint in `docs/PROJECT_STATE.md`; the exact earlier decision date was not supplied. Volume 4.4.2 and all later subphases/milestones remain closed until explicit owner authorization.

## Implementation Rules

- Existing implementations are the baseline. Modify the existing architecture in place; never create parallel implementations.
- Keep changes narrow. No uncontrolled broad refactors or unrelated module changes.
- No TODO/pseudocode placeholders in implemented work; deliver complete files.
- Preserve project naming and architecture. Leave placeholder apps untouched until their designated volume.

## Git Rules

- Never delete or recreate `.git` or the repository.
- Never run destructive Git operations, rewrite history, or reset/discard user changes.
- Never stage automatically; when staging is explicitly authorized, stage only the named paths.
- Never commit or push automatically. Review `git diff` before suggesting a commit.

## Verification Honesty

Use only these status labels when appropriate: `IMPLEMENTED`, `TESTED`, `LOCALLY VERIFIED`, `DOCKER VERIFIED`, `POSTGRES VERIFIED`, `UCI VERIFIED`, `NOT VERIFIED`, and `DEFERRED`.

Never claim a test, migration, Django check, Docker run, PostgreSQL run, UCI run, or other verification occurred unless it actually occurred against the current repository state. Keep current verification separate from historical evidence in `docs/PROJECT_STATE.md` and preserve historical checkpoints.

## DataXAi Architecture Boundaries

Preserve Django 5.2 LTS + DRF; one Django app per module under `apps/`; JWT via SimpleJWT; Admin as the RBAC permission superset; PostgreSQL warehouse; separate `SOURCE_DATABASE_URL`; and the CSV/Excel/PostgreSQL source abstraction via `SourceBatch`.

Keep Great Expectations dataset-level validation, Pydantic row-level validation, deterministic auto-healing, quarantine/DLQ, Prophet forecasting, `btyd` + XGBoost CLV, Groq narration/chatbot, Django templates + Bootstrap 5 + HTMX, Plotly.js + ECharts.js, Celery + Redis, and Docker Compose within their designated module boundaries.

## Critical Business Rules

- Negative `OrderLine.quantity` is valid business data because returns/cancellations are legitimate.
- Negative `OrderLine.unit_price` is a data-quality fault.
- ETL transformation is not the Validation Engine.
- Do not move validation, healing, anomaly detection, forecasting, CLV, or NLP logic into the ETL transform layer.

## Current Development Gate

Volume 4.3.2 (Type Conversion) is IMPLEMENTED, LOCALLY VERIFIED, and FORMALLY OWNER ACCEPTED on 2026-10-18. Volume 4.3.1 and 4.3.1a remain owner accepted. See `docs/PROJECT_STATE.md` for the final acceptance record, verification evidence, and historical application `SOURCE_DATABASE_URL` authentication risk and its recorded 2026-10-22 local configuration resolution (PR #2 is merged). Volume 4.3.3 (Dates and Business Rules, DT-001 through DT-007 and BR-001 through BR-004) is IMPLEMENTED, LOCALLY VERIFIED, and FORMALLY OWNER ACCEPTED on 2026-10-21; implementation commit `6df1e1b`. See the dated acceptance record in `docs/PROJECT_STATE.md` for previously recorded verification evidence. The full ETL pipeline remains incomplete. Unknown source timezones and nullable cancellation markers still require an approved loading policy. Volume 4.4.1 (SourceBatch Serialization Contract, SER-v1) is IMPLEMENTED, TESTED, LOCALLY VERIFIED according to recorded evidence, and FORMALLY OWNER ACCEPTED; implementation commit `ab4567a`, PR #3. Acceptance is recorded in the 2026-10-24 checkpoint in `docs/PROJECT_STATE.md`; the exact earlier decision date was not supplied. Volume 4.4.2 and all later subphases/milestones remain closed until explicit owner authorization.

## Latest Owner-Accepted Gate — 2026-10-27

<!-- DATA X AI CHECKPOINT 2026-10-27 V4.4.2 OWNER ACCEPTED -->

Volume 4.4.2 (Staging Database Schema) is IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED according to recorded prior evidence, and FORMALLY OWNER ACCEPTED on 2026-10-27. Its five models, reversible migration, PostgreSQL composite batch-membership constraints and escaped JSON-text SER-v1 storage preserve supported `U+0000` values. Prior verification: 110 focused and 810 full-suite tests passed, zero failures/skips; see `docs/PROJECT_STATE.md`. No tests were rerun for this documentation update.

This checkpoint supersedes earlier blanket 4.4.2-closed statements. At acceptance reconciliation the implementation is uncommitted on `feat/etl-4.4.2-staging-schema`, baseline HEAD `c39da8d`; inspect live Git before claiming commit, PR, CI or merge. The owner intends to perform PR/merge after documentation review.

The supplied 4.4.3 raw staging persistence handoff is proposed design reference material. This documentation request does not authorize starting that task or implementing it. Proceed only on explicit owner instruction; later implementations require an approved scope and acceptance criteria. Preserve SER-v1, existing staging and PipelineRun behavior, positional lineage and source data. Full Volume 4.4 and end-to-end ETL remain incomplete.

## Latest Owner-Accepted Gate — 2026-10-30

<!-- DATA X AI CHECKPOINT 2026-10-30 V4.4.3 OWNER ACCEPTED -->

Volume 4.4.3 (Atomic Raw Staging Persistence) is IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED according to recorded evidence, and FORMALLY OWNER ACCEPTED on 2026-10-30, including final hardening and documented limitations. See the dated `docs/PROJECT_STATE.md` checkpoint for Codex-reported execution evidence and independent-review provenance; no tests were rerun for this documentation update.

Use the latest dated acceptance checkpoint to interpret current milestone gates while retaining live code/tests/migrations/Git as the implementation source of truth. Earlier 4.4.3-not-authorized statements describe their historical dates and are superseded by this checkpoint. All existing architecture, data-quality, preservation and scope-control rules remain in force.

Volumes 4.4.1 and 4.4.2 remain accepted; local Git history verifies 4.4.2 PR #4 merged on 2026-10-27 at `f61fc7f`. At this reconciliation, 4.4.3 is uncommitted on `feat/etl-4.4.3-raw-staging` at that HEAD. Acceptance is not proof of commit, PR, CI, push or merge; inspect live Git before claiming integration.

Preserve ingestion-scoped `(ingestion_id, batch_number)` identity, verified replay and legitimate duplicate batches. Fingerprints are content verifiers, not deduplication identities. Outer transactions control durability; retry safety does not imply deterministic upstream re-extraction or cross-session recovery. Preserve accepted serializer, schema, source and transformation contracts.

**Volume 4.4.4 is only the next proposed design gate, not implemented or authorized.** It and later milestones require explicit owner authorization. Full Volume 4.4/end-to-end ETL remain incomplete; downstream loading policies for unknown timezones and nullable cancellation markers remain pending.

## Latest Owner-Accepted Gate — 2026-10-31

<!-- DATA X AI CHECKPOINT 2026-10-31 V4.4.4 OWNER ACCEPTED -->

Volume 4.4.4 (SourceBatch Reconstruction and Replay) is IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED according to recorded evidence, INDEPENDENTLY REVIEWED, and FORMALLY OWNER ACCEPTED on 2026-10-31. Detailed Codex-reported execution evidence, independent source-review provenance and accepted limitations are in the dated `docs/PROJECT_STATE.md` checkpoint; no tests were rerun for this documentation update.

This current gate supersedes earlier statements that 4.4.4 was only proposed or unauthorized; preserve those historical records. Volumes 4.4.1 and 4.4.2 remain accepted and merged (PR #3 / `af24048`, PR #4 / `f61fc7f`). Volume 4.4.3 remains accepted and merged through PR #5 on 2026-10-30 at `52da230`. At this reconciliation, 4.4.4 implementation is uncommitted on `feat/etl-4.4.4-reconstruction` at that HEAD. Acceptance does not establish commit, push, PR, merge or CI success; inspect live Git before claiming integration.

Preserve the read-only `load_source_batch()` Python service and accepted writer/SER-v1/schema contracts. No HTTP endpoint is implemented. Reconstruction materializes one batch, assumes immutable committed staging records and preserves the existing fingerprint exclusions. All existing architecture, data-quality, preservation and Git rules remain in force.

**Volume 4.4.5 is the next architecture/design gate: not implemented, not tested and not formally accepted.** Explicit owner authorization is required before starting it or later milestones. Full Volume 4.4/end-to-end ETL remain incomplete; downstream loading policies remain pending.

## 2026-11-02 — Volume 4.4.5: Implementation and Verification Completed; Owner Acceptance Pending

<!-- DATA X AI CHECKPOINT 2026-11-02 V4.4.5 REVIEWED PENDING ACCEPTANCE -->

**IMPLEMENTED — TESTED — LOCALLY VERIFIED — POSTGRES VERIFIED — INDEPENDENTLY REVIEWED — OWNER ACCEPTANCE PENDING.**

This latest gate supersedes historical 4.4.5-proposed/unauthorized/not-implemented statements while preserving their chronology. Explicit owner authorization covered the completed implementation; formal owner acceptance is still pending. The owner reports independent final source review with no blocking defects, not independent test execution. Detailed recorded execution evidence (98 focused, 483 related, 960 full-suite passes), hardening, environment incident and limitations are in the 2026-11-02 `docs/PROJECT_STATE.md` checkpoint. No tests were rerun for this documentation update.

Preserve Option 2 outcome/evidence-only storage with SQL NULL result payloads, exact positional lineage, immutable raw staging data and accepted serializer/model/transform contracts. Do not treat SAFE as validation or warehouse readiness. Live branch/HEAD is `feat/etl-4.4.5-attempt-persistence` / `fe7209e`, the accepted 4.4.4 PR #6 merge baseline; current 4.4.5 changes remain uncommitted and no PR/merge/CI verification is claimed.

Next action is owner acceptance review; Git integration requires separate owner instructions. **Do not begin Volume 4.4.6 or later work without explicit authorization.** Full Volume 4.4/end-to-end ETL remain incomplete. All existing architecture, preservation, scope-control and Git rules remain in force.

## 2026-11-04 — Volume 4.4.6: Formal Owner Acceptance

<!-- DATA X AI CHECKPOINT 2026-11-04 V4.4.6 OWNER ACCEPTED -->

**Volume 4.4.6 is FORMALLY OWNER ACCEPTED — 2026-11-04**, following implementation, PostgreSQL verification, configuration-integrity hardening and independent source review with no blocking defects. Volume 4.4.5 is formally accepted and merged through PR #7 (`cb20b6a`). This latest gate supersedes earlier pending/closed statements while preserving historical records.

Preserve accepted PostgreSQL claim/renewal/recovery and generation-fencing behavior, safe completion/failure integration, shared `attempt_config.py` validation and existing persistence guarantees. See the 2026-11-04 `docs/PROJECT_STATE.md` checkpoint for prior evidence (159 focused, 483 related, 1,021 full-suite passes), quality checks and limitations. No tests were rerun for this update.

Git integration of 4.4.6 remains pending on `feat/etl-4.4.6-recovery-fencing`; acceptance does not establish PR/merge completion. **Volume 4.4.7 remains a future gated milestone requiring explicit owner authorization.** Keep all existing architecture, preservation and Git rules; full ETL remains incomplete.

## 2026-11-05 — Volume 4.4.7: Formal Owner Acceptance

<!-- DATA X AI CHECKPOINT 2026-11-05 V4.4.7 OWNER ACCEPTED -->

**Volume 4.4.7 is FORMALLY OWNER ACCEPTED — 2026-11-05; technical verification PASSED.** This current gate supersedes the earlier future-milestone statement without rewriting history. Volume 4.4.6 is merged through PR #8 (`358677f`). See the dated `docs/PROJECT_STATE.md` checkpoint for owner-executed tests, isolated PostgreSQL/UCI evidence, resume-only performance interpretation and accepted limitations; no tests were rerun for this documentation task.

Volume 4.4.7 Git integration remains pending / NOT YET CONFIRMED on `feat/etl-4.4.7-staging-verification`. Next activity is controlled documentation and separately owner-directed Git/PR integration. Performance investigation is PROPOSED, not authorized implementation; later milestones remain gated. Preserve accepted SER-v1, staging, positional lineage, recovery, idempotency and claim fencing. SAFE is date interpretation, not full validation or warehouse readiness; the full ETL pipeline remains incomplete. Keep local benchmark reports, logs, datasets and review archives out of source-control changes. All existing preservation and Git rules remain in force.

## 2026-11-08 — Current performance-phase gate

The owner accepted performance Gates 1–5, including Gate 5 on November 8. Volume 4.4.7 is integrated through PR #9 at `44c3d60`. The performance series is locally implemented and verified; its Git integration is pending. Preserve the historical checkpoints and use the [November 8 project-state record](docs/PROJECT_STATE.md) for current evidence.

The owner accepted the Gate 5 fresh-run historical qualification. The 5k replay saving of **2.374 s** missed the proposed **3.166 s** threshold; separate owner acknowledgment remains **PENDING**. Current work is limited to owner documentation review and separately authorized Git integration planning. Keep independent SER-v1, staging, lineage and fencing checks intact. Gate 6 and Volume 4.5 are closed; Volume 4.4 remains incomplete.

## 2026-11-10 — Current Gate: Volume 4.5.2 Formally Accepted

<!-- DATAXAI CHECKPOINT 2026-11-10 V4.5.2 AGENT GATE -->

Volume 4.5.2 — Single-Batch PipelineRun Integration is IMPLEMENTED, OWNER-VERIFIED, INDEPENDENTLY REVIEWED and FORMALLY OWNER ACCEPTED.

The accepted implementation provides synchronous PostgreSQL single-batch coordination using existing staging, transformation-attempt lifecycle, claim-generation fencing and verified outcome-ledger contracts.

A nullable protected PipelineRun-to-TransformationAttempt relationship and migration preserve compatibility with historical runs.

Owner-reported evidence includes:

- 1,137 passing full-regression tests with 42 conditional skips.
- 42 separately passing historical compatibility checks.
- 3 final hardening passes.
- Successful Django system and migration-drift checks.
- Passing code-quality verification and independent review.

The accepted implementation must not be expanded during Git integration.

Preserve original staging records, positional lineage, SER-v1, idempotent replay, recovery, fencing, transactional finalization and controlled error handling.

Current integration branch: `feat/etl-4.5.2-pipeline-run`.

Baseline: PR #10 merge commit `d7ae559`.

Git integration and CI remain pending at this checkpoint.

Historical ZIP archives, JSON reports, logs, patches and benchmark evidence must remain untracked.

No source deletion, history rewriting, unrelated refactoring, benchmark reruns or Volume 4.5.3 implementation is authorized.

This checkpoint supersedes older gate-status statements while preserving their historical context.

Volume 4.5.3a and 4.5.3b remain independently gated.

## 2026-11-10 — Current Accepted Gate: Volume 4.5.3a

<!-- DATAXAI CHECKPOINT 2026-11-10 V4.5.3A AGENT GATE -->

Volume 4.5.3a — Sequential Multi-Batch Coordination and Staged-Range Continuation is IMPLEMENTED, OWNER-VERIFIED, INDEPENDENTLY REVIEWED, and FORMALLY OWNER ACCEPTED.

Implementation commit: `a9be83e`.

Integration branch: `feat/etl-4.5.3a-multi-batch`.

Accepted implementation files:

- `apps/etl/ingestion_runs.py`
- `apps/etl/tests/test_ingestion_runs.py`

The coordinator delegates individual batch work to the existing Volume 4.5.2 PipelineRun services.

Preserve source metadata, staging integrity, SER-v1, exact row accounting, transformation-attempt identity, result-ledger integrity, explicit recovery, replay compatibility, and PostgreSQL claim-generation fencing.

Do not infer complete source scope from normal iterator exhaustion. Live extraction requires a designated single producer. Staged-range continuation does not resume upstream extraction.

Owner-reported verification: 1,161 full-regression passes, 42 conditional skips, 24 focused coordinator passes, 31 single-batch regression passes, and independent review.

Git implementation commit is complete; documentation commit, PR, GitHub CI, and merge remain pending.

Preserve the seven historical untracked evidence artifacts.

Do not introduce ingestion-wide COMPLETE transitions, authoritative extraction-completion claims, multi-producer coordination, automated healing, quarantine, warehouse publication, or Volume 4.5.3b implementation as part of this integration.

Further development requires separate owner authorization.

## 2026-11-25 — Current gate: 4.5.3b formally owner accepted

This checkpoint supersedes earlier integration and development-gate summaries. PR #12 integrated 4.5.3a. PR #13 integrated the React frontend and its CI. Its business workflows use demo data. Live API coverage is limited to JWT login, identity, refresh and health.

Volume 4.5.3b is implemented in local commit `2c0df0c`, independently reviewed and Windows/PostgreSQL/UCI verified per the [project state](docs/PROJECT_STATE.md). Formal owner acceptance was granted on 2026-11-25 for the verified bound CSV/Excel scope with documented limitations; main integration remains pending. Preserve snapshot custody, parser binding, ordered lineage, SER-v1, SQL NULL outcomes, fenced retries and atomic receipt sealing. COMPLETE covers bound extraction, staging and interpretation. Keep downstream business services separately gated.

Use separate technical and documentation/acceptance commits. The existing technical commit already includes the original operating guide. Preserve history and review guide amendments with the documentation changes. Keep the index, unrelated work, separate frontend worktree, archives and external evidence intact. Obtain owner authorization for each Git action and before any Volume 4.6 work.

## 2026-11-26 — Current gate: Volume 4.6 Gate 1 Git integration authorized

<!-- DATAXAI CHECKPOINT 2026-11-26 V4.6 GATE1 AGENTS -->

This dated checkpoint supersedes earlier current-status summaries without rewriting history. Volume 4.5.3b is merged through PR #14 at `642d10fe1867375220db2b585a559f7d3e41a7e7`; preserve its accepted scope and limitations.

Gate 1 is IMPLEMENTED, TESTED and LOCALLY VERIFIED for its focused scope in technical commit `29eb0a38496558b3de564e745563fc5ef0336d79`. It adds only `apps/etl/error_handling.py` and `apps/etl/tests/test_error_handling.py`: a pure classifier with safe catalog descriptors, existing error codes and conservative recovery guidance. Existing exceptions and service behavior remain unchanged. No persistence, migration, state transition, orchestration, logging framework or API is introduced. Recovery advice is not authorization, and original exceptions remain potentially sensitive.

Prior Codex evidence records 101 focused tests passed with zero failures/skips and passing Ruff, Black, isort and whitespace checks. The owner reviewed an independent source assessment reporting no blocking defects and authorized technical/documentation commits, push, PR and a merge commit only after the specified checks pass. This does not create a separate formal acceptance statement or claim independent test execution. See [PROJECT_STATE.md](docs/PROJECT_STATE.md) for detailed provenance and limitations. No tests were rerun for this checkpoint; PR/CI/merge remain pending at preparation.

Integration is restricted to the two Python files plus `docs/PROJECT_STATE.md`, `docs/PROJECT_ROADMAP.md` and `AGENTS.md`, with separate technical and documentation commits. Stop on unexpected changes, baseline movement, conflicts or failed CI; do not change implementation without authorization. Preserve original/backend/frontend/review worktrees, unrelated files, archives and datasets; do not delete branches or worktrees.

Gate 2 (Source and Cleanup Correctness) and Gate 3 are not implemented and not yet authorized. Stop after Gate 1 Git integration. Keep later milestones separately gated and preserve snapshot custody, SER-v1, lineage, SQL NULL outcomes, fencing, explicit recovery and atomic evidence-backed completion. SAFE is interpretation, not business validation.

## Permanent engineering guardrails — all volumes, subphases and gates

These rules apply to all future work, alongside explicit owner authorization and the existing preservation rules.

- Preserve previously accepted contracts. Identify any necessary contract change and obtain owner approval before implementing it.
- Review cross-component compatibility, including callers, wrappers, consumers and cleanup paths; a local fix must not silently change another component's guarantees.
- Preserve meaningful exception categories, reasons, error codes and recovery guidance across component boundaries. Unknown failures must remain conservative.
- Protect sensitive information in errors, logs and diagnostic outputs. Use controlled diagnostic text; do not expose credentials, raw source values, source paths or query details unnecessarily.
- Preserve internal metadata, provenance, source identity and lineage. Sanitize diagnostic projections without rewriting source data or authoritative evidence.
- Maintain requirement-to-implementation-to-evidence traceability: state the demonstrated problem, affected code, expected behavior and actual verification.
- Run focused regression tests for changed behavior and affected compatibility contracts. Disclose skipped checks and distinguish prior evidence from current execution.
- Critically review correctness, failure paths, cleanup, security, compatibility and scope before delivery.
- Explicitly disclose limitations and unresolved issues; do not equate local verification, owner acceptance, CI success and Git integration.
- Choose the smallest safe implementation. Reuse existing mechanisms; avoid speculative abstractions, new architectural layers and overengineering.
- Avoid unnecessary tests, repeated suites, benchmarks and compute consumption. Expand verification only for a specific unresolved risk and within owner authorization.
- Use project-oriented names for new branches, such as `feat/<module>-<milestone>-<purpose>`, rather than tool-oriented prefixes. Do not rename existing branches without explicit authorization.
- Preserve the repository owner's configured Git author and committer identity. Do not change Git identity configuration or override author/committer identity through command flags or environment variables without explicit owner authorization.

## 2026-11-26 — Current gate: Volume 4.6 Gate 2 locally accepted; manual integration pending

<!-- DATAXAI CHECKPOINT 2026-11-26 V4.6 GATE2 AGENTS -->

This checkpoint supersedes earlier current-gate and integration-authorization summaries while preserving their history. Gate 1 is integrated through [PR #15](https://github.com/MianArslan09/DataXAi/pull/15), merge commit c70ffd14899ac69792d18d93bb109ca9f46e31f5. Gate 2 is IMPLEMENTED, TESTED and LOCALLY VERIFIED within its reported scope; the owner accepts the implementation and targeted review corrections within that scope.

Gate 2 improves source opening/parsing classification, safe diagnostics, resource cleanup and snapshot verification after successful cleanup. The independent source review's two findings were corrected: recognized database classification now survives exact generic ETLError wrapping, and source paths/worksheet/table names are removed from adapter operational extras and missing-column messages. Preserve source metadata, parser configuration, lineage and completion safeguards.

Prior Codex execution evidence is separate and overlapping: original focused tests 83 passed; original selected regressions 239 passed with one Windows platform skip for POSIX directory fsync; final correction/affected-compatibility tests 160 passed with zero failures/skips. Targeted Ruff, Black, isort and whitespace checks passed at the reported implementation and correction checkpoints. Do not add these counts or present the earlier regression run as a rerun after corrections. See [PROJECT_STATE.md](docs/PROJECT_STATE.md) for exact scope, review provenance and limitations.

The existing worktree is D:\dataxai-etl-4.6-gate2 on codex/etl-4.6-gate2, with HEAD c70ffd14899ac69792d18d93bb109ca9f46e31f5. Gate 2 technical changes are uncommitted. Automated Git integration authorization is withdrawn: the owner will manually stage, commit, push, create/merge the PR and review CI. Manual Git integration and Gate 2 CI verification remain pending. No Gate 2 commit, push, PR or merge was performed by Codex.

The current authorization covers only AGENTS.md, docs/PROJECT_STATE.md and docs/PROJECT_ROADMAP.md. No tests or benchmarks were rerun for this documentation task. Do not modify technical files, stage, commit, push, create/merge PRs, rename branches, change Git configuration, alter other worktrees or update the Excel tracker. Gate 3 is not implemented or authorized; stop after documentation and reporting. Volume 4.6 remains incomplete.


## Permanent guardrail additions — 2026-11-27

These requirements apply to all future volumes, subphases and gates, together with the existing permanent engineering guardrails:

- Preserve accepted contracts, cross-component compatibility, meaningful classifications, internal metadata, provenance and lineage.
- Obtain independent source review of corrections before expensive verification; keep review evidence separate from test-execution evidence.
- Verify operational diagnostic visibility through ordinary rendered logging output, not only in-memory log fields. Preserve safe structured projections and sensitive-information protection.
- Distinguish preservation of prior identities from exact execution accounting; verify absence of unintended additional attempts, runs and outcomes where recovery or acknowledgment is affected.
- Use focused regression tests and conserve compute resources; expand verification only for an identified risk and within explicit owner authorization.
- Use professional, project-oriented branch names. Verify the intended branch name and commit message before authorized Git write commands.
- Preserve the owner's configured Git author and committer identity; do not override identity or modify Git credentials/configuration without explicit authorization.
- Keep technical and documentation/acceptance commits separate. Explicit owner authorization governs Git operations; acceptance alone does not authorize staging, committing, pushing, PR creation or merging.

## 2026-11-27 — Current gate: Volume 4.6 Gate 3 formally accepted locally

<!-- DATAXAI CHECKPOINT 2026-11-27 V4.6 GATE3 AGENTS -->

This checkpoint supersedes earlier current-gate and integration-pending summaries while preserving their historical context. Gate 1 is accepted and merged through [PR #15](https://github.com/MianArslan09/DataXAi/pull/15) at `c70ffd14899ac69792d18d93bb109ca9f46e31f5`. Gate 2 is accepted and merged through [PR #16](https://github.com/MianArslan09/DataXAi/pull/16) at `6e2f4658cd4651fbe86113f1ffcfd33a1fca887e`.

Gate 3 — Coordinator Diagnostics and Failure Verification — is IMPLEMENTED, TESTED, LOCALLY VERIFIED and POSTGRES VERIFIED within the recorded scope, independently reviewed and corrected, and FORMALLY OWNER ACCEPTED on 2026-11-27. The owner accepts its implemented, independently reviewed and locally verified scope. See the [dated project-state checkpoint](docs/PROJECT_STATE.md#2026-11-27--volume-46-gate-3-formal-local-acceptance-and-manual-integration-handoff) for all ten technical files, evidence provenance, resolved findings and limitations.

Preserve safe coordinator operation/stage attribution and correlation using existing identities, Gate 1 classification and Gate 2 database-wrapper handling, best-effort logging/serialization isolation, and nested reporting without duplicate primary failure observations. The rendered message retains the `etl.coordinator_failure` prefix alongside safe JSON; the structured `LogRecord.etl` projection is preserved. Observed terminal FAILED attempts are distinguished from corrupt completion evidence without changing exception families, terminal-state immutability or recovery policy. Preserve transaction boundaries, lock ordering, SER-v1, source metadata, ordered lineage, claim fencing, explicit recovery, SQL NULL outcomes and atomic completion proofs.

Separate prior Codex runs: 51 focused passes; 218 selected compatibility passes; 55 corrected focused passes with zero failures/skips. These counts overlap and must not be summed; the 218-test selection was not rerun after corrections. Targeted Ruff, Black, isort and whitespace checks passed. Owner-reported independent reviews covered ten initial files and three corrected files; both findings were resolved without further blocking defects within that scope. Source review is not independent test execution.

Owner-executed PowerShell verification against the corrected implementation and isolated disposable local application PostgreSQL databases: 16 passed in 24.62 seconds, zero failures/skips. The initial attempt had 16 fixture setup errors because PostgreSQL containers were stopped; after starting Docker Desktop and confirming the role's required permissions, the same selection passed without implementation changes. No credentials are recorded. No tests were rerun for this documentation update.

Post-commit acknowledgment loss was simulated after real successful commits; this is not certification of network partitions, server crashes or production crash durability. Logging may lose observations if its sink fails. Original exception chains remain potentially sensitive; recovery guidance is not automatic retry permission. Prior Volume 4.4/4.5 limitations remain applicable. SAFE remains date interpretation, not business validation. No new models, migrations, states, automatic retries, repair workflows, APIs or frontend features are introduced. The existing `application_postgres` fixture already enforces PostgreSQL availability for the selected required tests; no CI configuration change was necessary.

Worktree: `D:\dataxai-etl-4.6-gate3`; branch: `feat/etl-4.6-gate3`; local HEAD: `6e2f4658cd4651fbe86113f1ffcfd33a1fca887e`. All three Volume 4.6 technical gates are locally verified or previously integrated. Gate 3 technical and documentation commits, GitHub CI and merge remain pending. Formal Volume 4.6 closure requires successful integration into main.

Current authorization is documentation-only for `AGENTS.md`, `docs/PROJECT_STATE.md` and `docs/PROJECT_ROADMAP.md`. The owner will perform all Git integration manually. Do not stage, commit, push, rename branches, create/merge PRs, change Git credentials, modify technical files or the Excel tracker, or alter protected worktrees. Volume 4.7 is the next planned milestone after formal Volume 4.6 closure; scope review and separate owner authorization are required. Stop after documentation and reporting.

## 2026-11-27 — Volume 4.7 Gate 1 formally owner accepted

Volume 4.6 is formally accepted and merged through [PR #17](https://github.com/MianArslan09/DataXAi/pull/17) at `21d32aed329f4eca62c76ccd4c87d01ea36d5bba`. The owner formally accepts Volume 4.7 Gate 1, Real PostgreSQL Source Integration and Required Verification, within its implemented, independently reviewed and locally verified scope. The [project-state checkpoint](docs/PROJECT_STATE.md#volume-47-gate-1-acceptance) records the owner-executed PostgreSQL results separately from the earlier CI evidence.

Preserve unordered PostgreSQL extraction, same-traversal SER-v1 evidence, positional lineage, legitimate duplicate multiplicity and signed values. Keep the seeded source separate from the disposable application database. Preserve exact committed-prefix accounting, explicit staged-only replay and safe diagnostic classification. PostgreSQL ingestions remain OPEN without authoritative final counts or completion proofs.

Volume 4.7 remains incomplete. Gate 2 is approved in the plan and requires separate implementation authorization. Separate Gate 1 technical and documentation commits, push, PR, candidate CI and merge remain pending on `feat/etl-4.7-gate1`. Existing engineering and Git guardrails continue to apply.

## 2026-11-27 — Volume 4.7 Gate 2 formally owner accepted

This checkpoint supersedes earlier current-status summaries while retaining their historical context and all existing engineering guardrails.

Gate 1 is formally accepted and merged through PR #18 at `01f58f3a15a0a401d0cc1d9d031b34379e815f02`. The reviewer independently confirmed the merge. Candidate CI passed according to the owner, who requested that CI not be independently reinspected.

Gate 2 — Persisted Completion Behavior After CSV and XLSX Parser Cleanup Failure — is IMPLEMENTED, TESTED, LOCALLY VERIFIED and POSTGRES VERIFIED within its accepted scope, independently reviewed and FORMALLY OWNER ACCEPTED. Its sole technical file is `apps/etl/tests/test_coordinator_failures_postgres.py`. Preserve the real parsing and persistence boundaries, independently observed commits, exact synthetic exception identity, unsealed failure state, immutable binding and snapshot, original execution and raw SER-v1 data through explicit recovery, safe rendered diagnostics, and read-only sealed acknowledgment with parser-recipe verification.

Owner-executed verification on November 27 recorded four passes in 12.24 seconds with zero failures, errors or skips. Independent source review identified no blocking findings and required no implementation correction cycle. Full evidence provenance and limitations are recorded in the [Gate 2 acceptance checkpoint](docs/PROJECT_STATE.md#volume-47-gate-2-acceptance).

Carry forward explicit acceptance boundaries, requirement-to-assertion traceability, false-positive prevention, exact persisted-state comparison and critical self-review before submission. Arrange independent source review before expensive manual verification. Preserve owner-managed baseline fetching and workspace preparation under the applicable authorization. Apply these principles proportionately within existing gates and focused verification.

The worktree is `D:\dataxai-etl-4.7-gate2`, branch `feat/etl-4.7-gate2`, at the Gate 1 merge baseline above. Gate 2 technical and documentation commits, push, PR, candidate CI and merge remain pending. **Volume 4.7 is ready for final integration. Formal closure requires Gate 2 merge and verified integration.** Volume 4.8 awaits separate planning and owner authorization. Current authorization covers only the three acceptance documents and reporting, with the technical file, empty Git index, other worktrees and Excel tracker preserved.

## 2026-11-30 — Current ETL gate and product scope

Volume 4.7 is formally closed and integrated. The owner accepted Volume 4.8 Gate 1 on November 29, 2026. PR #20 merged before the final independent Linux evidence review. Following that review, the owner formally accepted Gate 2 and closed Volume 4.8 on November 30, 2026, within its verified scope and documented limitations. Documentation integration awaits separate owner-controlled Git actions. Earlier integration-pending checkpoints retain their original dates. [Project state](docs/PROJECT_STATE.md#2026-11-30-reconciliation-of-volumes-47-and-48) · [Environment qualification](docs/etl-environment-qualification.md)

Keep the current product scoped to one business with role-based access control. Multi-shop and multi-tenant SaaS belong in Future Enhancements. If the thesis mandates either capability, record the academic requirement for reconciliation. This decision confers no authority to change ETL, authorization or warehouse models.

Volume 4.9, the Final ETL Verification Checkpoint, requires a separately approved bounded plan and owner authorization. Volume 5 remains gated.

## 2026-12-02 — Volume 4.9 Gates 1 and 2 accepted

The owner accepted Volume 4.9 Gate 1 (stricter CI and the requirements map) and Gate 2 (source profiles, the synthetic demo dataset and the loading rules) on 2026-12-02. Both are IMPLEMENTED, TESTED and LOCALLY VERIFIED; the full UCI profile also makes Gate 2 UCI VERIFIED. The owner's final Windows run gave 1,750 passed, 43 allowed skips and 0 failed. Details are in the [project state](docs/PROJECT_STATE.md#2026-12-02--volume-49-gates-1-and-2-accepted).

Use the accepted source profiles in `docs/etl-source-profiles.md` and the rules in `docs/etl-loading-policies.md`. UCI's `Europe/London` time zone is an owner-approved assumption that no run has applied yet. The UCI non-product list is version 2 (28 codes). Keep generated data, logs and evidence outside the repository.

The work is committed on `feat/etl-4.9-verification` and is not pushed or merged yet. Every Git action needs the owner's approval. Gate 4, which turns unreadable values into per-row outcomes, is next and needs separate authorization. Gate 3 comes after Gate 4 is accepted. Branch names and commit subjects keep the project's style (`feat/etl-…`, `feat(etl):`, `docs(etl):`) with plain wording; commit bodies, PR text and code comments are plain, natural English. M Arslan Ahmad is the only author.

## 2026-12-03 — Volume 4.9 Gate 4 accepted

The owner accepted Volume 4.9 Gate 4 (per-row conversion outcomes) on 2026-12-03. It is IMPLEMENTED, TESTED, LOCALLY VERIFIED and POSTGRES VERIFIED; Linux CI has not run on it yet. The owner's final Windows run gave 1,874 passed, 43 allowed skips and 0 failed. All three demo files were VERIFIED row by row against their answer keys. Details are in the [project state](docs/PROJECT_STATE.md#2026-12-03--volume-49-gate-4-accepted) and the design in `docs/etl-row-conversion-outcomes.md`.

Under `interpretation-v2`, a value that cannot be converted marks only its own row `UNRESOLVED`, with the field and a reason code in `interpretation-outcome-v2` evidence. Earlier versions keep `date-outcome-v1` and their whole-batch failure exactly. A row-conversion version must be activated once per database (`scripts/check_version_unused.py --activate`, record in `ETL_ACTIVATION_DIR`). The service refuses it, and anything older than its activation, at every entry point and in `complete_attempt`. Keep `ROW_CONVERSION_VERSIONS` append-only, and never put raw values in outcome evidence. Conversion outcomes are not validation: validation, healing and quarantine stay in Volume 5.

Gate 4 is uncommitted on `feat/etl-4.9-verification`. Every Git action needs the owner's approval. Gate 3, the validation hand-off contract, is the last Volume 4.9 gate and starts on the owner's instruction. Volume 5 remains gated.

## 2026-12-10 — Volume 4.9 Gate 3 accepted and Volume 5 Draft 5 ready for review

The owner accepted all eight row-key differences, `row-key-v1` with its A5 Excel precision qualification, D15 option (a) and [`etl-validation-handoff-v1`](docs/etl-validation-handoff.md) on 2026-12-10. The [owner's exact decision and evidence](docs/PROJECT_STATE.md#2026-12-10--volume-49-gate-3-and-row-keys) supersede earlier gate summaries. Volume 4 is closed by the owner. PR #22 merged 4.9 Gates 1 and 2 at `7f9e874`. PR #23 merged Gate 4 at `1c006e5`.

The owner's Windows runs cover 100 focused row-key cases on 2026-12-07 and 1,997 full-suite passes with 43 allowed skips and zero failures or errors on 2026-12-09. The Windows checker passed. The prerequisite is IMPLEMENTED, TESTED, LOCALLY VERIFIED and POSTGRES VERIFIED for the recorded scope. Independent review of the corrections is DEFERRED to the complete Volume 5 review. Linux CI for this work is NOT VERIFIED.

The next owner decision is Gate 5.1 acceptance of [Draft 5](docs/validation-engine-srs.md). Gate 3 and prerequisite integration require separate Git approvals. Preserve the owner's roadmap edit. Obtain explicit authorization before Gate 5.2. The owner runs every test, including quick checks, and controls dependency changes. Give PowerShell instructions and keep test logs in Downloads.

Keep the engine in `apps/validation`. Use only contract C8 for ETL access. Follow §3.2 for the typed copy and §3.3 for reconciliation. Use `iter_row_keys` with the 50,000-key cap, retain first-occurrence marks across chunks, consume each chunk before advancing and report both notice types. Confirmation concerns staged values. Keep both sales. Volume 6 owns repair, quarantine and publication.

## 2026-12-10 — Volume 5 Gate 5.1 accepted

The owner accepted [Draft 5](docs/validation-engine-srs.md) and approved Git integration planning. This [decision](docs/PROJECT_STATE.md#2026-12-10--volume-5-gate-51-accepted) supersedes the earlier request for review. Use plain English for commit messages and the pull request. Keep the owner's roadmap changes separate. Ask for approval before each Git action and before starting Gate 5.2.

## 2026-12-12 — Volume 10a accepted

The owner formally accepted Volume 10a on 2026-12-12: sales file submissions, Manager-started processing in the Docker worker and sealed receipts under contract [`api-10a-v1`](docs/backend-api-integration.md), with the live frontend screens. The [dated record](docs/PROJECT_STATE.md#2026-12-12--volume-10a-accepted-sales-file-submissions-processing-and-receipts) holds the evidence and limits. It supersedes the earlier statements that live API coverage is limited to login, identity, refresh and health, and that the frontend's business workflows use demo data; both now hold only outside sales imports. PR #25 merged the backend at `2525505`. The frontend and this record are in PR #26.

Keep the R-B rule. Only the Seller (`business_analyst`) uploads, only the Manager (`data_engineer`) starts processing, and the Admin reads everything. Sellers see only their own submissions. It is a recorded exception; `core.permissions` keeps the Admin superset elsewhere. Run processing only in the Docker worker. Never start the Compose `web` service, which runs migrations, and always pass `-p dataxai`. Never delete the `dataxai_etl_activation` volume or use `down -v` or prune. Do not change the accepted ETL services, `interpretation-v2` or the `pk-presentation` profile from this app; a new profile or version needs its own gate.

Open items are the browser token renewal after 5 minutes, live worker-stop and Redis-outage runs, and an account-management API. Each Git action and each new gate still needs the owner's approval.

## 2026-12-15 — Sales import interface and single-business scope

[PR #26](https://github.com/MianArslan09/DataXAi/pull/26) merged the accepted Volume 10a frontend at `756f766`. [PR #27](https://github.com/MianArslan09/DataXAi/pull/27) updates the dashboards, processing timeline and sealed receipt. See the [15 December checkpoint](docs/PROJECT_STATE.md#2026-12-15--sales-import-interface-and-single-business-scope) for the test evidence and pending live review.

Keep API mode scoped to one configured business with multiple users. Preserve the Volume 10a upload, processing and read permissions. Business Assignments belongs to the historical demo only. The next proposed integration is Admin account management within this business. It needs separate approval. Multi-business support remains deferred.

## 2026-12-12 — Volume 5 Gate 5.2 authorized

PR #24 merged Gate 3, `row-key-v1` and SRS Draft 5 into `main` at `c65c3bb`. Its Linux CI passed (run 48508157590). The owner authorized Gate 5.2 on 2026-12-12 and made Claude responsible for Volume 5, with Codex assisting under a written work split. See the [dated record](docs/PROJECT_STATE.md#2026-12-12--pr-24-merged-and-volume-5-gate-52-authorized). Work happens on `feat/volume-5-validation-engine`. Gate 5.2 is limited to records, migration, registries, pinning, refusals, claims, leases, failure codes and reuse. Gates 5.3–5.6 each need separate authorization. The owner runs the tests and approves every Git action. On 2026-12-12 the owner closed A9 for `row-key-v1` after Codex's review and Claude's independent review of the Step C corrections (row-key proposal §13.8).

## 2026-12-14 — Volume 5 Gate 5.2 accepted

M Arslan Ahmad formally accepted Gate 5.2 on 2026-12-14. See the [acceptance and verification record](docs/PROJECT_STATE.md#2026-12-14--volume-5-gate-52-accepted). All 91 focused cases passed. The full Windows run included those cases and recorded 2,088 passes, 43 allowed skips and zero failures or errors. The Windows skip checker passed. These are owner-run results. Gate 5.2 Git integration and Linux CI are NOT VERIFIED here.

The owner's 2026-12-13 decision assigns Codex the lead developer role for the rest of Volume 5 and supersedes the 2026-12-12 work split. M Arslan Ahmad remains the sole author. Use `D:\dataxai-volume-5-validation-engine` for this work. The owner runs all commands and tests, keeps logs in Downloads and approves each implementation step, dependency change and Git action separately.

The owner authorized acceptance documentation and the [Gate 5.3 plan](docs/validation-gate-5.3-plan.md) only. Wait for explicit approval before implementing row checks. Keep validation in `apps/validation`. Preserve the two migrations, claim fencing, read-only ETL contract C8, input pins and completed-only readers. Build on the existing run services. Keep the 50,000-key limit across caller and iterator together. Gates 5.4–5.6 remain separately gated.

## 2026-12-14 — Volume 5 Gate 5.3 remains open

The owner subsequently approved implementation of 5.3.1 through 5.3.5 together and requested one combined owner-run verification. The [plan](docs/validation-gate-5.3-plan.md) remains open. Row checks and their tests are **IMPLEMENTED** and **NOT VERIFIED**. Keep the production row stage internal and preserve completed-only readers. The owner runs every check locally and keeps the evidence in Downloads. Review that evidence before recommending acceptance. This approval covers no Git action, dependency change or work on Gates 5.4–5.6.

## 2026-12-15 — Volume 5 Gate 5.3 accepted

M Arslan Ahmad, sole author and owner, formally accepted all five Gate 5.3 steps. The [acceptance record](docs/PROJECT_STATE.md#2026-12-15--volume-5-gate-53-accepted) supersedes the 2026-12-14 open-gate instructions. **IMPLEMENTED · TESTED · LOCALLY VERIFIED · POSTGRES VERIFIED** for row validation. The owner's corrected Windows run passed all 174 validation cases within 2,171 total passes, with 43 allowed skips and no failures or errors.

The 2026-12-13 lead developer assignment remains in force for the rest of Volume 5. The lead developer is responsible for technical review, checking the owner's test evidence and reporting remaining risks. The owner accepted Gate 5.3 on that basis without requiring a separate reviewer. Record this as self-review. The owner runs all tests locally, keeps logs in Downloads and controls acceptance, dependencies and each Git action.

Keep row-only completion restricted to the disposable database connection in the validation tests. Preserve the read-only ETL hand-off, claim fencing, completed-only readers and the 50,000-key limit. Gate 5.4 requires separate authorization, beginning with the D7 compatibility check. Gates 5.5–5.6 and Git integration remain separately gated.

## 2026-12-16 — Volume 5 correction C1 and Gate 5.4 accepted

M Arslan Ahmad formally accepted correction C1 and Gate 5.4 on 2026-12-16. The decision followed Claude's independent review, which found no blocking or important defects. See the [acceptance record](docs/PROJECT_STATE.md#2026-12-16--volume-5-correction-c1-and-gate-54-accepted).

**IMPLEMENTED · TESTED · LOCALLY VERIFIED · POSTGRES VERIFIED** on Windows in the D7 environment:

- 207 focused passes;
- 2,205 full-suite passes, with 43 allowed skips and no failures;
- 208 validation cases.

Linux CI and the main working environment are NOT VERIFIED.

This supersedes the 2026-12-15 instruction to keep row-only completion in a test switch. That switch is removed, and every completion now runs the dataset checks. New runs use `rules-v1.1`; keep `rules-v1` for history only. Keep `great-expectations==1.25.0` pinned. Great Expectations runs only in its isolated offline process and receives counts only. Preserve:

- claim fencing;
- the read-only ETL contract C8;
- completed-only readers;
- the 50,000-key limit.

Codex remains lead developer, and Claude performs independent reviews. Before Gate 5.5:

- decide which interpreter provides Great Expectations for the main working environment;
- integrate Gates 5.2–5.4 into Git;
- keep the E3 timing and memory measurements for Gate 5.5.

Gates 5.5 and 5.6, each Git action and each dependency change need separate owner authorization.

## 2026-12-20 — Gate 5.6 documentation and evidence review

The owner authorized Gate 5.6 work while the corrected Windows verification was running. See the [dated checkpoint](docs/PROJECT_STATE.md#volume-5-evidence-review) and [evidence index](docs/validation-gate-5.6-plan.md). The 16 December prerequisites describe that earlier date. The Gate 5.5 worktree is `D:\dataxai-volume-5-gate-5.5`. PR #28 covered the earlier gates only.

At the focused checkpoint, 343 owner-run tests passed including 320 validation cases. All three demo receipt checks matched. The historical full regression and original UCI figures must stay distinct from the corrected replay and full run. Record subsequent evidence in a dated entry. Keep archived evidence outside Git. The V2 launcher pins the correction files, including the Gate 5.5 plan. Preserve them during the run.

Use the [operating guide](docs/validation-operating-guide.md) and [read contract](docs/validation-volume-6-handoff.md). Preserve the C8 read boundary, completed-only readers, version pins, the 50,000-key cap, claim fencing and the private finding values. No downstream module may infer warehouse readiness from a Volume 5 flag.

M Arslan Ahmad remains sole author and decides acceptance and each Git action. The owner runs all tests and installation commands. Keep technical self-review separate from independent approval. Gate 5.6 documentation does not close Volume 5. Final evidence, the E3 decision, review, acceptance and integration remain open at this checkpoint. Leave existing roadmap work untouched without approval. Volume 6 requires a separate owner decision.

## 2026-12-21 — Volume 5 final review recommendation accepted

The owner's V2 run is **TESTED · LOCALLY VERIFIED · POSTGRES VERIFIED · UCI VERIFIED**:

- 343 focused passes;
- 2,641 full-suite passes out of 2,684 collected, with 0 failures, 0 errors and the 43 permitted Windows skips;
- 321 validation cases, including the full T19 case;
- the read-only R07 replay of 1,067,371 rows.

See the [dated record](docs/PROJECT_STATE.md#2026-12-21--volume-5-v2-evidence-and-final-independent-review).

The final independent review found no blocking defect. The owner accepted its recommendation on 2026-12-21, including E3 as a qualified memory upper bound. The new m8 row-key failure test is TESTED: its module passed 13 of 13 on Windows SQLite on 2026-12-21. The owner's candidate identity check matched, with no ETL change. **Volume 5 (Gates 5.1–5.6) is FORMALLY OWNER ACCEPTED on 2026-12-21** ("I accept Volume 5"), with the documented limitations m4, m6 and E3. Acceptance does not establish Git integration. Each Git action still needs separate owner authorization. Linux CI on the actual PR revision is NOT VERIFIED. Volume 6 remains closed.

## 2026-12-22 — Main workspace and Volume 5 integration

Volume 5 is merged through PR #29 at `df14a4d`, and Linux CI passed on the PR and on `main`. This supersedes the 2026-12-21 "NOT VERIFIED" CI statement. Volume 6 remains closed until the owner authorizes it. See the [dated record](docs/PROJECT_STATE.md#2026-12-22--volume-5-integration-and-single-workspace).

**Work in `D:\dataxai`.** It is the one main workspace. Worktree paths in earlier entries are historical, and most of those folders no longer exist.

- Start each task on a new branch from an up-to-date `main`. Create a temporary worktree only when work must run in parallel, and remove it after the merge with the owner's approval.
- Keep the `recovery/*` and `backup/*` branches and the existing stash. Some of that history is not in `main`.
- Keep the Docker Compose project name `dataxai`. The local `.env` sets `COMPOSE_PROJECT_NAME=dataxai`. Another name would start new, empty databases. Never run `docker compose down -v`.
- Do not rebuild the worker image as part of other work. Treat a rebuild as its own approved step and keep the previous image.
- When Django runs on Windows, `REDIS_URL` must use `127.0.0.1`. With `cache`, jobs wait for the recovery sweep instead of starting at once.
- Keep backups, evidence and logs in `D:\DataXAi-Archive`, outside Git.

## 2026-12-22 — Security Gates 1 to 3

The owner approved Security Gate 1 (secrets and database access), Gate 2 (login and upload limits) and Gate 3 (server-side sign-out). They are implemented on `fix/security-settings` and FORMALLY OWNER ACCEPTED on 2026-12-23. Git integration and rollout are pending. See the [dated record](docs/PROJECT_STATE.md#2026-12-22--security-gates-1-to-3) and [security settings](docs/security-settings.md).

- Never add a fallback value for a secret, and never commit a usable one. Add any published value to `config/secret_checks.py`.
- Keep the databases and Redis published on `127.0.0.1` only. Never use the dev settings on a network.
- Keep `LoginLimitBackend` as the only authentication backend. A second one would bypass the login limits.
- Apply the `token_blacklist` migrations before running code that includes Security Gate 3.

## 2026-12-24 — Security rollout and worker rebuild

Security Gates 1 to 3 are merged through PR #31 at `a7413cc`. Linux CI passed on the PR and on `main`. The rollout and the worker rebuild are finished and checked on the owner's computer. This supersedes the pending statements above, including the open browser token renewal item from Volume 10a. See the [dated record](docs/PROJECT_STATE.md#2026-12-24--security-rollout-and-worker-rebuild).

- Keep `dataxai-worker:before-security` until the owner approves its removal. It is the way back from the current image.
- Check free space on C: before rebuilding the worker. The last build made Docker's storage file about 6 GB bigger.
- Leave `tmp_check_seller` and `tmp_check_manager` switched off. They own two test submissions.

## 2026-12-25 — Validation API and screens accepted

The owner formally accepted the validation API and live screens (contract [`validation-api-v1`](docs/validation-api.md)) on 2026-12-25. They are merged through PR #33 at `1b54486`, and Linux CI passed on `main`. The rollout to the owner's computer is pending. See the [dated record](docs/PROJECT_STATE.md#2026-12-25--validation-api-and-screens-accepted).

- Only the Manager starts validation and sees flagged rows. The Admin sees totals only, and the Seller has no access. This extends the recorded R-B exception; the Admin superset stays in force elsewhere.
- Never send a customer ID to the browser. Never put cell values in logs or error messages.
- The API runs the accepted engine and `rules-v1.1` unchanged. A finished validation does not approve, repair or publish a sale.
- Validation runs only in the Docker worker, after waiting imports. Keep one worker process.
- Apply migration `validation.0003` before running this code on a real database, and rebuild the worker image as its own approved step.

Volume 6 remains closed until the owner authorizes it.

## 2026-12-25 — Standard Sales Format step S1.1 accepted

On 2026-12-24 the owner approved Stage 1 of the DataXAi Standard Sales Format (steps S1.1 to S1.5) and its decisions. On 2026-12-25 the owner formally accepted S1.1: the ETL reads CSV and XLSX files through a confirmed column mapping. It is **IMPLEMENTED · TESTED · LOCALLY VERIFIED · POSTGRES VERIFIED** on Windows; Linux CI is NOT VERIFIED. See the [dated record](docs/PROJECT_STATE.md#2026-12-25--standard-sales-format-step-s11-accepted) and the [contract](docs/import-mapping-contract.md). The work is uncommitted on `feat/etl-import-mapping`, and Git integration is pending.

- Keep unmapped files on `file-parser-v1` byte for byte. Mapped files use `file-parser-v2`, which stores the mapping, its version and its digest. A retry or recovery reads the mapping from its stored recipe.
- A confirmed mapping is never edited; a change creates a new version. The header must match exactly, including order.
- Mapping only renames, selects and rearranges columns. Unmapped columns are not staged, and no value is computed or changed.
- Logs, errors and the mapping's printed form may name Standard Format fields and give counts or positions. They never contain cell values or the shop's column names.
- Do not change `CANONICAL_COLUMNS`, SER-v1, `AliasMapper`, `row-key-v1`, `interpretation-v2` or contract C8. `rules-v1.1` stays.
- Step S1.2 (mapping records, preview, API and the `pk-retail` profile) starts only on the owner's "accepted, continue", on its own new branch after the owner approves it. Later steps keep their own gates.

## 2026-12-25 — Standard Sales Format step S1.2 accepted

The owner formally accepted S1.2 on 2026-12-25: mapping records, worker header inspection and preview, the API and the `pk-retail` profile. It is **IMPLEMENTED · TESTED · LOCALLY VERIFIED · POSTGRES VERIFIED** on Windows; Linux CI and the Docker worker are NOT VERIFIED, and it is not live. See the [dated record](docs/PROJECT_STATE.md#2026-12-25--standard-sales-format-step-s12-accepted). S1.1 and S1.2 are committed locally on `feat/etl-import-mapping`; the owner chose one branch with a commit per stage and one PR at the end, which supersedes the S1.1 note about a new branch for S1.2.

- Keep the R-B rule for mapping: only the Seller creates import sources, previews and confirms; the Manager approves by starting with the mapping digest; the Admin reads.
- The web process never opens an uploaded file. Inspection and preview run only as worker jobs, through the read-only `etl.import_preview` service.
- A preview keeps at most 20 rows of mapped columns, removed when processing starts. Never store unmapped columns.
- A `MappingVersion` is never changed. Only `pk-retail` takes a mapping; `pk-presentation` stays canonical. Add registry entries only after the existing ones.
- Lock only the submission row (`select_for_update(of=("self",))`) when the query joins a nullable relation; PostgreSQL refuses the join lock.
- Before going live (S1.3): back up the database, apply `submissions 0002` from the Docker worker, and rebuild the worker image, each as its own owner-approved step.

## 2026-12-26 — Standard Sales Format step S1.3 accepted

The owner formally accepted S1.3 on 2026-12-26: screens, the order sheet and a live run. The migrations `submissions 0002` and `validation 0003` are applied on the owner's database and the worker runs image `53e56ccec43c`; keep `dataxai-worker:before-import-mapping` until the owner approves its removal. See the [dated record](docs/PROJECT_STATE.md#2026-12-26--standard-sales-format-step-s13-accepted).

- Browser test fixtures must follow the backend's real response shapes, including `null` values; read the serializer or a real response before writing one.
- Never show customer ID values on screen. Keep the order sheet a heading row only, with no formatted cells below it.
- From 2026-12-25 the owner runs tests and rollout steps manually; give short PowerShell steps.
- S1.4 waits for a real shop file that needs it. S1.5 starts with a short design for the owner.

## 2026-12-26 — Standard Sales Format step S1.5 accepted

The owner formally accepted S1.5 on 2026-12-26: validation follows the shop's declared return convention under `rules-v1.2`, and `rules-v1.1` is retired. It is IMPLEMENTED and TESTED by Claude's quick checks only. PostgreSQL, the full suite and Linux CI are NOT VERIFIED; the owner relies on CI for the pull request. See the [dated record](docs/PROJECT_STATE.md#2026-12-26--standard-sales-format-step-s15-accepted).

- R06 is the only rule that reads the convention. Never treat a negative quantity as a fault for a `NEGATIVE_QUANTITY` shop, and never hold a row for R06.
- A mapped import's validation must pin its declared convention; template files keep `INVOICE_PREFIX_C`. A new word list or convention is a new rules version.
- S1.4 waits for a real shop file. Next is the single pull request for S1.1 to S1.5, then a worker rebuild, each with the owner's approval.

## 2026-12-29 — Standard Sales Format step S1.6 accepted

The owner formally accepted S1.6 on 2026-12-29: the sales channel, no customer IDs in previews and an explicit layout choice. It is IMPLEMENTED and TESTED by Claude's quick checks only. PostgreSQL, the full suite and Linux CI are NOT VERIFIED, and it is not live. See the [dated record](docs/PROJECT_STATE.md#2026-12-29--standard-sales-format-step-s16-accepted).

- The Seller declares the sales channel for each import source. Never guess it, and show a missing one as "Not stated".
- Never store or send `customer_id` values in a preview.
- Apply `submissions 0003` before running this code on a real database.
- Files made from UCI rows are "simulated layouts". Never call them real shop data, and never use them for forecasting.
- Do not add import features (section 12.5 of the contract) until a real shop file needs them. Volume 6 must repair or hold a returned status with a positive quantity.
- Next is one pull request for S1.1 to S1.6, then the rollout. Volume 6 stays closed until the owner authorizes it.

## 2026-12-29 — Format branch pushed and one code folder

`feat/etl-import-mapping` (S1.1 to S1.6) is on GitHub; its pull request, CI, merge and rollout are pending. `D:\dataxai` is the only checkout, and `D:\dataxai-validation` no longer exists. Never move or delete `D:\dataxai-runtime`: it holds the uploaded sales files that the website and the worker read. See the [dated record](docs/PROJECT_STATE.md#2026-12-29--format-branch-pushed-and-one-code-folder).

## 2026-12-30 — Standard Sales Format closed

S1.1, S1.2, S1.3, S1.5 and S1.6 are merged through PR #35 at `725359f`, passed Linux CI with PostgreSQL, and are live on the owner's computer. S1.4 stays deferred until a real shop file needs it. This supersedes the pending merge and rollout statements above. See the [dated record](docs/PROJECT_STATE.md#2026-12-30--standard-sales-format-merged-live-and-closed).

- The worker runs image `612f4febc8a4`. Keep `dataxai-worker:before-sales-channel` until the owner approves its removal.
- The three "UCI test" layouts and imports in the owner's database are test data. Never use them for forecasting or call them real shop data.
- A PostgreSQL test that validates an import made with a temporary version must use the `supported` fixture.
- Do not add import features. Next is a one-page Volume 6 plan for the owner; Volume 6 stays closed until the owner authorizes it.
