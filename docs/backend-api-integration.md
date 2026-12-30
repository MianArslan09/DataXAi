# Backend API Integration — Contract `api-10a-v1`

Author: M Arslan Ahmad
Version: Draft 2, 2026-12-10. Approved by the owner after independent review by the frontend integration thread.
Scope: Volume 10/10a backend API (`apps/submissions`) and its use by the Volume 11 frontend.
Basis: live code at `main` `1c006e5`. Branch `feat/backend-api-integration`.
Status: FORMALLY OWNER ACCEPTED on 2026-12-12. Backend merged through PR #25 (`2525505`); frontend and acceptance record in PR #26.

| Gate | State |
| --- | --- |
| B0 contract | Approved 2026-12-10 (Draft 2, R-B permissions) |
| B1 foundation | IMPLEMENTED, TESTED, LOCALLY VERIFIED (SQLite, owner run 2026-12-10); approved |
| W0 Docker worker | IMPLEMENTED, DOCKER VERIFIED (owner run 2026-12-11); runtime = Docker worker for `dataxai` |
| B2 submissions | IMPLEMENTED, TESTED, LOCALLY VERIFIED (SQLite, owner run 2026-12-11: 240 passed; ruff, black, isort clean); not POSTGRES VERIFIED; approved 2026-12-11 |
| DB0 database | Done 2026-12-12 by the owner: backup checked (`pg_restore --list`), `etl` 0002–0004 and `submissions` 0001 applied from the Docker worker; no planned migrations remain |
| B3 processing | IMPLEMENTED, TESTED, LOCALLY VERIFIED (SQLite, owner run 2026-12-12: 326 passed; full suite 2194 passed, 43 skipped, 3 source-database setup errors unrelated to B3; ruff, black, isort clean; no migration drift). Docker worker rebuilt: both tasks registered, beat started. Approved 2026-12-12. POSTGRES VERIFIED and DOCKER VERIFIED by the owner's API rehearsal 2026-12-12 (below) |
| ACT activation | Done 2026-12-12 by the owner from the Docker worker: `interpretation-v2` unused (0 attempts, 0 proofs), activated at 2026-12-12T06:35:11Z for `dataxai` on `db:5432`; record copied to the owner's backup folder. Accounts `seller_a`, `seller_b` (Seller), `manager` (Manager), `admin` (Admin) created |
| R1 backend (API) | Owner run 2026-12-12, Windows web + Docker worker + Docker PostgreSQL, via the API: `pk_presentation_v1.csv` and `.xlsx` each sealed with 73,432 source = staged rows, 2 batches (XLSX: one per sheet, 24,100 + 49,332), 72,863 SAFE, 569 UNRESOLVED, snapshot SHA-256 equal to the upload; snapshot from the read-only upload mount works. Permissions: Seller start 403, Admin upload 403, other Seller read 404, owner Seller read 200 |
| F1, F2 frontend | Codex reports F2 IMPLEMENTED and TESTED in contract-preview mode (typecheck clean, Prettier clean, 70 Playwright passed). Live-verified in the R1 browser rehearsal below. Committed as `df46ba8` (PR #26) |
| R1 with screens | Run 2026-12-12 in the browser (Vite live mode → Django → Docker worker); the owner typed passwords, Claude drove and read the screens. Seller uploaded `pk_presentation_v1.csv` with no start button; Manager started it and watched Queued → Running → Succeeded (SEALED), staged and interpreted counts shown separately, receipt counts hidden until sealing; sealed receipt 73,432 received, 73,432 staged, 72,863 SAFE, 569 UNRESOLVED. After a reload, Seller reopened the same receipt. Admin read everything, saw a read-only notice, had no upload or start button, and got Access denied on the upload page. `seller_b` saw 0 submissions and Not found for `seller_a`'s file. No console errors apart from that expected 404. Silent token renewal over 5 minutes NOT VERIFIED in the browser |
| Linux CI | PR #25: 3 of 3 checks passed (lint, test, Docker build). PR #26: 4 of 4 checks passing at `df46ba8`, before the documentation commit |
| Acceptance | FORMALLY OWNER ACCEPTED 2026-12-12 ("Approve; I accept 10a"); see [`PROJECT_STATE.md`](PROJECT_STATE.md#2026-12-12--volume-10a-accepted-sales-file-submissions-processing-and-receipts) |
| Integration | PR #25 merged the backend at `2525505`. [PR #26](https://github.com/MianArslan09/DataXAi/pull/26) merged the frontend and records at `756f766` on 2026-12-12. |

The contract identifier `api-10a-v1` is kept for compatibility. Development folders and branches use descriptive names (`feat/backend-api-integration`, and `feat/frontend-api-integration`, renamed from `codex/frontend-api-integration`).

## 0. Ground rules

- Base path `/api/`. JSON (UTF-8) except the upload, which is `multipart/form-data`. Field names are snake_case. Resource IDs are UUID strings; user IDs are integers.
- **Timestamps are UTC with `Z` and milliseconds**, for example `2026-12-11T05:12:03.412Z` (`core.serializer_fields.UTCDateTimeField`). The project `TIME_ZONE` stays `Asia/Karachi`.
- Authentication: `Authorization: Bearer <access>` with SimpleJWT (access 5 minutes, refresh 1 day). Since Security Gate 3, each renewal replaces the refresh token and signing out cancels it on the server. An access token that was already issued works until it expires.
- The frontend reaches Django through the Vite proxy (`/api` → `http://127.0.0.1:8000`). No CORS change. The web process runs natively on Windows and never calls the ETL.
- Every number the frontend shows comes from PostgreSQL through these endpoints. No count is computed, estimated or hardcoded by the frontend.
- The accepted ETL is used only through its public services (`bind_file_ingestion`, `complete_bound_ingestion`, `activation_time`). No ETL file or migration is changed. Volume 5 results are not part of v1.

## 1. Endpoints

| ID | Method | URL | Purpose | Gate |
| --- | --- | --- | --- | --- |
| A1 | POST | `/api/auth/token/` | Login (existing) | exists |
| A2 | POST | `/api/auth/token/refresh/` | Renew access (existing) | exists |
| A3 | GET | `/api/auth/me/` | Identity, plus `full_name` and `business` | B1 |
| A4 | GET | `/api/health/` | Health (existing) | exists |
| A5 | POST | `/api/auth/logout/` | Cancel a session; body `{"refresh"}`, answers 200 `{}` | Security Gate 3 |
| S1 | POST | `/api/submissions/` | Upload a file | B2 |
| S2 | GET | `/api/submissions/` | List submissions | B2 |
| S3 | GET | `/api/submissions/{submission_id}/` | Submission detail | B2 |
| E1 | POST | `/api/submissions/{submission_id}/execution/` | Start processing | B3 |
| E2 | GET | `/api/executions/{execution_id}/` | Status and progress | B3 |
| E3 | GET | `/api/executions/{execution_id}/receipt/` | Sealed completion receipt | B3 |

Deferred: E4 retry, cancel, file download, PostgreSQL-source submissions, column mapping, validation results, account management.

Column mapping was added on 2026-12-25 by step S1.2; see [Import mapping endpoints](#import-mapping-endpoints--s12-2026-12-25).

## 2. Permissions (owner decision R-B)

Roles: Seller = `business_analyst`, Manager = `data_engineer`, Admin = `admin`.

| Endpoint | Anonymous | Seller | Manager | Admin |
| --- | --- | --- | --- | --- |
| A3 | 401 | ✔ | ✔ | ✔ |
| S1 upload | 401 | ✔ | 403 | **403** |
| S2 list | 401 | own only | all | all |
| S3, E2, E3 | 401 | own, otherwise 404 | ✔ | ✔ |
| E1 start | 401 | 403 | ✔ | **403** |

- The role is checked first; a refused role gets 403 whatever the ID.
- Records outside the reader's scope return **404 `not_found`**, never 403.
- Inactive accounts are refused (401 from SimpleJWT; the role rules also require `is_active`).
- Single business: no business table, foreign key or filter.
- Code: `apps/submissions/permissions.py` (`CanUploadSubmission`, `CanStartProcessing`, `CanReadSubmissions`, `visible_submissions`, `visible_executions`). `core/permissions.py` is unchanged.

### 2.1 Recorded project-level exception: R-B

| Item | Record |
| --- | --- |
| Decision | R-B, approved by the owner on 2026-12-10 |
| Rule it narrows | `AGENTS.md` architecture boundary "Admin as the RBAC permission superset", implemented by `core.permissions.HasRole` |
| Requirement it follows | Thesis FR-05 (the Seller uploads) and NFR-13 (only the Manager runs processing, UC-04) |
| Exact scope | Two write actions only: uploading a submission (Seller only) and starting processing (Manager only). Admin keeps full read access to submissions, executions and receipts. |
| Everything else | Unchanged. Every other permission in the project keeps the Admin superset rule. `core.permissions` is not edited. |
| Reason | The thesis is the requirements baseline that examiners assess against. |
| Follow-up | Add the exception to `AGENTS.md` and the traceability matrix (RC-2, NFR-13) in the owner-approved documentation commit for this work. |

## 3. Identity (A3)

```json
{
  "id": 7,
  "username": "seller_a",
  "email": "",
  "role": "business_analyst",
  "is_active": true,
  "date_joined": "2026-12-11T04:00:00.000Z",
  "full_name": "seller_a",
  "business": { "id": "dataxai-demo-store", "name": "DataXAi Demo Store" }
}
```

`business` is returned for every role from `DATAXAI_BUSINESS_ID` and `DATAXAI_BUSINESS_NAME`. `full_name` is the account's full name, or the username. `date_joined` is now rendered in UTC; the other fields are unchanged.

## 4. Data model (`submissions/0001_initial`)

The migration depends on `etl/0004_ingestion_completion_proof` and the user model. It adds two tables and changes none.

**Submission:** `id` (UUID), `submitted_by` (FK user, PROTECT), `original_filename`, `source_reference` (the ETL label pattern), `source_kind` (`CSV`/`EXCEL`), `profile`, `size_bytes` (> 0), `content_sha256` (lowercase hex), `storage_path` (relative, never returned), `client_request_id` (UUID, null), `created_at`. Unique (`submitted_by`, `client_request_id`) when the key is set.

**Execution:** `id` (UUID), `submission` (one-to-one, PROTECT), `ingestion` (one-to-one `etl.StagingIngestion`, PROTECT), `execution_key` (unique; reused on every attempt), `transformation_version`, `profile`, `batch_size`, `requested_by`, `dispatch_mode` (`celery`/`db_poll`), `state`, `attempt_count`, `worker_token`, `requested_at`, `started_at`, `heartbeat_at`, `finished_at`, `failure_code`, `failure_category`, `failure_retryable`.

Lifecycle constraint `sub_execution_lifecycle`:

| State | Required |
| --- | --- |
| QUEUED | no worker token, not finished, no failure fields |
| RUNNING | worker token, `started_at` and `heartbeat_at` set, not finished, no failure fields |
| SUCCEEDED | `finished_at` set, no failure fields |
| FAILED, INTERRUPTED | `finished_at`, `failure_code`, `failure_category` and `failure_retryable` all set |

## 5. Upload (S1)

`multipart/form-data` with `file` (required, `.csv` or `.xlsx`) and `profile` (optional; only `pk-presentation`). Header `Idempotency-Key: <UUID>` is optional; the frontend sends one per upload action and reuses it on network retries.

1. Size: refused from `Content-Length` before reading and again while streaming above `SUBMISSIONS_MAX_UPLOAD_BYTES` (50 MiB): `413 file_too_large`.
2. Streamed to `<SUBMISSIONS_UPLOAD_ROOT>/.incoming/<random>` while SHA-256 is computed.
3. XLSX (ZIP directory only, the data is not opened): a valid ZIP with `[Content_Types].xml` and `xl/workbook.xml`; no encrypted entries; no `xl/vbaProject.bin`; at most 10,000 entries; at most 500 MiB uncompressed; each entry's ratio at most 200:1. Failures: `invalid_xlsx`, `xlsx_limits_exceeded`. The worker repeats these checks before binding.
4. Same key at the same time: the unique constraint lets one request win. The other compares `content_sha256`, `size_bytes`, `source_kind` and `profile`: equal → 200 with the original; different → `409 idempotency_key_reused`. The losing request deletes its temporary file.
5. The file moves to `<id>/<source_reference>` inside the transaction and is deleted again if the transaction fails. Orphans after a crash are listed by the owner-run command `manage.py cleanup_submission_uploads` (dry run by default; `--delete` removes only items older than `--min-age-minutes`, default 60; files of existing submissions are never deleted, a missing one is reported).
6. File names: base name only; characters outside `[A-Za-z0-9_. -]` become `_`; leading non-alphanumerics and trailing dots or spaces are removed; the extension is lowercased; at most 120 characters (the original name, up to 255, is kept for display); Windows reserved stems get the prefix `file_`; empty → `upload_<id8>.<ext>`. Exactly one file, in the `file` field.

Response 201 (200 for an idempotent repeat):

```json
{
  "id": "3f9c2b1e-5a7d-4c8e-9a51-1d2f0e6b7a90",
  "original_filename": "pk_presentation_retail.csv",
  "source_reference": "pk_presentation_retail.csv",
  "source_kind": "CSV",
  "profile": "pk-presentation",
  "size_bytes": 6123456,
  "content_sha256": "<64 lowercase hex>",
  "submitted_by": { "id": 7, "username": "seller_a", "role": "business_analyst" },
  "created_at": "2026-12-11T05:12:03.412Z",
  "processing_state": "NOT_REQUESTED",
  "execution": null
}
```

With an execution: `"execution": {"id", "state", "requested_at", "receipt_available"}`, and `processing_state` equals the effective execution state (§7.2).

## 6. List and detail (S2, S3)

Newest first; `page`, `page_size` (at most 100), optional `processing_state`. The existing pagination shape: `{"count", "next", "previous", "results"}`.

## 7. Processing (E1, E2)

### 7.1 Start (E1)

Body `{}`. **202** with `Location` for a new execution; **200** with the existing one otherwise (one execution per submission). The request creates the `StagingIngestion` (OPEN, `initiated_by` = the Manager) and the Execution (`QUEUED`) in one transaction and dispatches after commit. It never waits for processing.

### 7.2 Effective state (all of S2, S3, E2, E3)

One function computes it, from one query that joins the completion proof:

- sealed proof → `SUCCEEDED`, `receipt_available: true`, `finished_at = sealed_at`;
- row says `SUCCEEDED` without a sealed proof → `FAILED` with `receipt_missing` (INTEGRITY);
- otherwise → the stored state.

Reads never write. Only the worker sweep repairs a row.

### 7.3 Execution object (E1, E2)

```json
{
  "id": "…", "submission_id": "…", "ingestion_id": "…",
  "state": "RUNNING", "stale": false,
  "transformation_version": "interpretation-v2", "profile": "pk-presentation", "batch_size": 50000,
  "requested_by": { "id": 8, "username": "manager", "role": "data_engineer" },
  "requested_at": "…Z", "started_at": "…Z", "heartbeat_at": "…Z", "finished_at": null,
  "attempt_count": 1,
  "progress": {
    "phase": "PROCESSING",
    "batches_staged": 1, "rows_staged": 50000, "batches_interpreted": 1,
    "total_batches": null, "total_rows": null,
    "batches": [
      { "batch_number": 0, "source_name": "csv:pk_presentation_retail.csv", "sheet": null,
        "rows": 50000, "staged_at": "…Z", "interpreted": true, "interpreted_at": "…Z" }
    ]
  },
  "failure": null,
  "receipt_available": false
}
```

- `phase`: `WAITING`, `BINDING` (no proof yet), `PROCESSING` (proof, not sealed), `SEALED`, `STOPPED`.
- `rows_staged` and `batches_interpreted` are separate facts; SAFE and UNRESOLVED counts exist only after sealing (E3). `total_*` stay `null` until sealing; the backend never pre-counts a file.
- `interpreted_at` is the finish time of the successful interpretation run. The frontend never uses `staged_at` as a completion time.
- `stale` is true when RUNNING and `heartbeat_at` is older than 120 s. Display only.
- References: the execution `id` is the processing reference, `receipt_digest` the receipt reference, `ingestion_id` a technical ETL detail.

### 7.4 Lifecycle and recovery

```
QUEUED ──claim──▶ RUNNING ──sealed──▶ SUCCEEDED
                    ├──error────────▶ FAILED
                    └──sweep────────▶ INTERRUPTED ──sealed proof found──▶ SUCCEEDED
```

- **Claim:** `UPDATE … SET state='RUNNING', worker_token, started_at, heartbeat_at, attempt_count+1 WHERE id=… AND state='QUEUED'`. Zero rows → the worker does nothing.
- **Heartbeat** every 30 s, conditional on `state='RUNNING'` and the worker's own token. Zero rows → ownership lost; the worker writes nothing more and the ETL call ends under its own claim fencing.
- **Final writes** are conditional on the worker's token.
- **Lost dispatch:** a QUEUED execution older than `SUBMISSIONS_QUEUED_RECOVERY_SECONDS` (60 s) is picked up by the worker sweep. The conditional claim prevents double processing.
- **INTERRUPTED** is set only by the sweep with one conditional update: RUNNING, the token and heartbeat it read, heartbeat older than 120 s, and no sealed proof. If the stale execution's proof is already sealed (the worker stopped after sealing), the sweep sets SUCCEEDED instead.
- **Late-sealed receipts:** if the sweep finds a sealed proof for an INTERRUPTED or FAILED execution, it sets SUCCEEDED (clearing the failure fields) in one conditional update. Reads already report SUCCEEDED (§7.2).
- The sweep never touches ETL attempts, claims or staging. The ETL claim lifetime is 3,600 s (Gate 4-verified). It runs every 30 s from the beat embedded in the Docker worker (`celery worker -B` with a file scheduler in `/tmp`, so no beat tables); a sweep message older than 25 s expires unused. In `db_poll` mode each poller pass runs it first.

### 7.5 Failure categories (fail-closed)

| Category | Codes | Retryable |
| --- | --- | --- |
| CONTENT | `missing_columns`, `malformed_source`, `ambiguous_columns`, `type_conversion_error` | no |
| CONFIGURATION | `etl_not_activated`, `upload_missing`, `upload_changed`, `snapshot_unavailable` | no |
| INTEGRITY | `staging_integrity_error`, `attempt_integrity_error`, `serialization_error`, `staging_conflict`, `staging_ingestion_error`, `attempt_registration_error`, `attempt_failed`, `receipt_missing` | no |
| TRANSIENT | `attempt_conflict`, `database_unavailable`, `worker_lost` | yes (once E4 exists) |
| INTERNAL | `internal_error` and anything unmapped | no |

Each `message` is fixed text per code; raw exception text goes only to server logs. The worker repeats the XLSX checks before binding; a workbook that fails them is `malformed_source`. A batch whose interpretation failed reaches the worker as a staging integrity error; the failed ETL attempt of this execution then names it: `TYPE_CONVERSION_ERROR` → `type_conversion_error`, any other → `attempt_failed`.

## 8. Receipt (E3)

200 only when sealed, otherwise `409 receipt_not_ready`. A direct read of `etl.IngestionCompletionProof`:

```json
{
  "execution_id": "…", "submission_id": "…", "ingestion_id": "…",
  "source_kind": "CSV", "source_reference": "pk_presentation_retail.csv",
  "snapshot_sha256": "…", "snapshot_size_bytes": 6123456,
  "transformation_version": "interpretation-v2", "profile": "pk-presentation", "batch_size": 50000,
  "counts": {
    "source_rows": 73432, "staged_rows": 73432,
    "source_batches": 2, "staged_batches": 2, "successful_batches": 2,
    "safe_rows": 72863, "unresolved_rows": 569
  },
  "sealed_at": "…Z", "receipt_digest": "…", "manifest_digest": "…"
}
```

The example counts are the Gate 4-verified expectations for the demo CSV, used only to check rehearsals; they never appear in code. SAFE means the values converted and the dates were interpreted under `interpretation-v2`; it is not validation or warehouse loading. UNRESOLVED rows have at least one conversion or date issue and stay in staging. The database guarantees staged = source rows and SAFE + UNRESOLVED = staged.

## 9. Errors

Envelope `{"error": {"code", "message"}}` from the existing handler; `submissions.exceptions.submissions_exception_handler` guarantees exact codes and plain messages for these endpoints.

| HTTP | Code |
| --- | --- |
| 400 | `invalid`, `parse_error`, `unsupported_file_type`, `empty_file`, `unsupported_profile`, `invalid_idempotency_key`, `invalid_xlsx`, `xlsx_limits_exceeded` |
| 401 | `not_authenticated`, `token_not_valid`, `authentication_failed` |
| 403 | `permission_denied` |
| 404 | `not_found` |
| 405 | `method_not_allowed` |
| 409 | `idempotency_key_reused`, `receipt_not_ready` |
| 413 | `file_too_large` |
| 415 | `unsupported_media_type` |
| 429 | `login_limited` (A1, with `Retry-After`), `upload_limit_reached` (S1) |
| 503 | `uploads_not_configured` (the upload root is not set) |
| 507 | `storage_full` (S1, too little free disk space) |

**Addition, 2026-12-22 (Security Gates 2 and 3).** A5 and the 429 and 507 answers are new. A2 now also returns a new `refresh` token and cancels the old one, so clients must keep the new one. Other responses are unchanged. See [security settings](security-settings.md).

## 10. Worker runtime

- `run_execution(execution_id)`: claim → heartbeat → preflight (`activation_time()`, upload present, SHA-256 unchanged, XLSX checks) → `bind_file_ingestion` if no proof → `complete_bound_ingestion` → conditional final write.
- Dispatch: `celery` (Docker worker, Redis) or `db_poll` (`manage.py run_submission_worker`). Same API either way. The web process sends the job to Redis after the transaction commits (`retry=False`); if Redis is down the execution stays QUEUED and the sweep dispatches it again after 60 s. For Celery dispatch the web needs `REDIS_URL=redis://127.0.0.1:6379/0` and `SUBMISSIONS_DISPATCH=celery` in its `.env`.
- **The runtime is chosen once at W0, before activation, and never switched for the `dataxai` database.** Activation records are keyed by the database host (`db` in Docker, `localhost` on Windows), and the binding pins the Python, pandas, numpy and openpyxl versions.
- Docker hygiene before any build: `.dockerignore` excludes `.env` and private files; the image is checked for a `.env`.
- Docker worker (W0): the Compose `worker` service runs one job at a time (`--concurrency 1`). It uses `ETL_SNAPSHOT_ROOT=/data/snapshots` and `ETL_ACTIVATION_DIR=/data/activation` on the named volumes `etl_snapshots` and `etl_activation`, which the image creates owned by uid 1000 with mode 0700. It reads uploads from `SUBMISSIONS_UPLOAD_HOST_DIR`, mounted read-only at `/data/uploads`. Redis is published on `127.0.0.1:6379` only. Compose commands always name the existing project (`-p`) so the existing database volume is reused, and never start `web`, which would run `migrate` automatically.
- Reproducible worker image: Python is pinned to 3.12.10 and the packages in `requirements/docker-constraints.txt` to the versions of the owner's verified Windows environment. A rebuild therefore cannot change the parser versions the ETL records in each binding. Celery and kombu stay below 5.7 while `redis` is below 6, because 5.7 needs redis-py 6.1.

## 11. Settings

| Setting | Default |
| --- | --- |
| `DATAXAI_BUSINESS_ID` / `DATAXAI_BUSINESS_NAME` | `dataxai-demo-store` / `DataXAi Demo Store` |
| `SUBMISSIONS_UPLOAD_ROOT` | empty (uploads refused with 503) |
| `SUBMISSIONS_MAX_UPLOAD_BYTES` | 52,428,800 |
| `SUBMISSIONS_DAILY_MAX_UPLOADS` / `_DAILY_MAX_BYTES` | 50 / 1,073,741,824 per user in 24 hours |
| `SUBMISSIONS_MIN_FREE_BYTES` | 2,147,483,648 |
| `SUBMISSIONS_XLSX_MAX_ENTRIES` / `_MAX_UNCOMPRESSED_BYTES` / `_MAX_COMPRESSION_RATIO` | 10,000 / 524,288,000 / 200 |
| `SUBMISSIONS_DISPATCH` | `db_poll` |
| `SUBMISSIONS_CLAIM_TTL_SECONDS` | 3,600 |
| `SUBMISSIONS_HEARTBEAT_SECONDS` / `_STALE_AFTER_SECONDS` | 30 / 120 |
| `SUBMISSIONS_QUEUED_RECOVERY_SECONDS` | 60 |

`manage.py check` validates them (`submissions.E001`–`E007`). E007: the upload root is at most 80 characters, so `<root>\<id>\<name>` stays within the Windows 260-character path limit.

## 12. Database preparation (owner)

1. Back up `dataxai` with `pg_dump -Fc` outside the repository.
2. `migrate --plan` (read-only). On 2026-12-11 `showmigrations` in the Docker worker showed only `etl/0001` applied (`etl/0002`–`0004` and `submissions/0001` pending).
3. `migrate etl 0004`, then `migrate --plan` again.
4. After B1 is accepted: `migrate submissions 0001`.
5. Activate `interpretation-v2` once, from the chosen worker runtime.
6. Create four accounts: `seller_a`, `seller_b` (Sellers), `manager`, `admin`.
7. Rehearsal records stay; a restore happens only by the owner's explicit decision.

## 13. Gates

| Gate | Content |
| --- | --- |
| B1 | `submissions` app, models, migration, settings and checks, `/me` fields, R-B rules, UTC field, error classes |
| W0 | `.dockerignore`, worker image and volumes, Redis port; runtime decision (2 hours) |
| B2 | S1–S3, upload safety, idempotency, Seller isolation |
| B3 | E1–E3, worker, preflight, heartbeat, sweep, effective state, progress |
| F1 / F2 | Frontend adapter, then live wiring (frontend thread only) |
| R1 | Owner rehearsal with the demo CSV and XLSX |

## Frontend integration note — 15 December 2026

[PR #27](https://github.com/MianArslan09/DataXAi/pull/27) uses the existing `api-10a-v1` contract. This note describes the client only. Endpoint shapes, permissions and acceptance criteria are unchanged.

- **A3 and S2.** The interface displays the single configured business from the identity response. Dashboard totals use the list response's `count` for the signed-in role and requested state, independent of the number of rows on the current page.
- **E2.** The timeline displays execution progress. Rows staged and batches interpreted have different units. React displays timestamps in Pakistan Standard Time while the API continues to return UTC.
- **E3.** Before displaying the four final counts, [the client](../frontend/src/services/submissions.ts) checks for a successful execution with a receipt, a seal timestamp and digest, and matching submission, execution and ingestion IDs. The receipt reference is the full digest. Shortening it on screen leaves the copied value intact.

See the [15 December checkpoint](PROJECT_STATE.md#2026-12-15--sales-import-interface-and-single-business-scope) for the evidence and pending live checks.

## Import mapping endpoints — S1.2, 2026-12-25

Step S1.2 of the Standard Sales Format ([`import-mapping-contract.md`](import-mapping-contract.md) §10). Status: IMPLEMENTED, TESTED, LOCALLY VERIFIED and POSTGRES VERIFIED on Windows on 2026-12-25; FORMALLY OWNER ACCEPTED on 2026-12-25, including these additions to `api-10a-v1`; not live in the Docker worker. See the [project-state record](PROJECT_STATE.md#2026-12-25--standard-sales-format-step-s12-accepted). Everything above stays valid. These additions are backward compatible: a submission without an import source behaves exactly as before.

**ETL services.** The worker now also uses a fourth group of public, read-only ETL services: `inspect_file`, `preview_file` and `count_prefix_c_orders` in `etl.import_preview`. They write nothing to the database.

| ID | Method | URL | Who | Purpose |
| --- | --- | --- | --- | --- |
| M1 | GET | `/api/import-sources/` and `/api/import-sources/{source_id}/` | Seller, Manager, Admin | List or read import sources, each with its latest confirmed version |
| M2 | POST | `/api/import-sources/` | Seller | Create one: `{"name", "source_kind", "profile"}`; profile defaults to `pk-retail` |
| S1 | POST | `/api/submissions/` | Seller | New optional form field `import_source`. The file type must match the source; the profile comes from the source. Queues the inspection job |
| M3 | GET | `/api/submissions/{id}/inspection/` | Readers | The header, suggestions and matches read by the worker |
| M4 | POST | `/api/submissions/{id}/preview/` | Seller (own) | Ask for a preview: `{"columns": [{"column", "field"}], "not_supplied", "product_code_from_name", "sheet_names"}`. Answers 202 |
| M5 | GET | `/api/submissions/{id}/preview/` | Readers | The latest preview job and its result |
| M6 | POST, GET | `/api/submissions/{id}/mapping/` | POST Seller (own); GET readers | Confirm the latest preview, or read the confirmed mapping |
| E1 | POST | `/api/submissions/{id}/execution/` | Manager | For a sourced submission the body must carry `{"mapping_digest"}` equal to the confirmed mapping. Starting removes the preview's sample rows |

**New response fields.** S2 and S3 add `import_source`, `mapping_state` (`NOT_NEEDED`, `NEEDS_MAPPING` or `CONFIRMED`), `mapping` (id, version, digest, confirmed time) and `selected_sheets`. Jobs carry `kind`, `state`, times, `failure` (the §7.5 shape) and `result`.

**New error codes.** 400: `invalid_import_source`, `unknown_import_source`, `import_source_kind_mismatch`, `invalid_mapping_request`, `invalid_sheet_selection`, `mapping_<reason>` (the reasons in `import-mapping-contract.md` §3.1), `customer_id_looks_like_phone`, `invalid_confirmation`, `heading_row_unsupported`, `unit_price_not_confirmed`, `invalid_return_convention`, `profile_facts_mismatch`, `order_id_prefix_c`, `mapping_not_expected`. 409: `import_source_exists`, `inspection_not_ready`, `inspection_failed`, `preview_not_ready`, `preview_outdated`, `preview_unreadable`, `mapping_digest_mismatch`, `mapping_not_confirmed`, `processing_started`. The message of `unsupported_profile` is now "The profile is not supported."

**New failure codes (§7.5).** CONTENT, not retryable: `mapping_mismatch` (the file does not match its confirmed mapping) and `order_id_prefix_c` (order numbers start with `C` but the shop did not declare that convention).

**Worker.** Jobs run under both Celery (`submissions.process_job`, sent after commit) and polling (`run_submission_worker` runs the oldest queued job before the oldest execution). The sweep fails a job running longer than `SUBMISSIONS_JOB_TIMEOUT_SECONDS` (default 600) with `worker_lost`, and sends queued jobs again like executions.

**Rollout, not done yet.** Apply `submissions 0002` from the Docker worker after a backup, and rebuild the worker image so that it registers `submissions.process_job`. Both are separate owner-approved steps in S1.3.

**Rollout done, 2026-12-25 and 2026-12-26 (S1.3).** The database was backed up first. The worker image was rebuilt and the migrations `submissions 0002` and `validation 0003` were applied from the Docker worker. The worker registers `submissions.process_job`, `validation.process_request` and `validation.sweep`. A mapped file was processed live; see [`import-mapping-contract.md`](import-mapping-contract.md) §11.3.

**Additions of step S1.6, 2026-12-27** ([`import-mapping-contract.md`](import-mapping-contract.md) §12; owner accepted on 2026-12-29, not live).

- M2 now requires `sales_channel`: `POS`, `WHATSAPP`, `INSTAGRAM` or `OTHER`. A missing or unknown value gives `invalid_import_source`.
- `sales_channel` is returned with every import source (M1, M2), in `import_source` (S2, S3) and in the confirmed mapping's `source` (M6). It is `null` for a source created before this step.
- M5 no longer returns `customer_id` in a preview row's `values`.
- Rollout: apply `submissions 0003` before running this code on a real database.

**Rollout of S1.6 done, 2026-12-29.** The database was backed up, the worker image was rebuilt and `submissions 0003` was applied from the Docker worker. See the [dated record](PROJECT_STATE.md#2026-12-30--standard-sales-format-merged-live-and-closed).
