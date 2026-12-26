# Validation API and Screens: Contract `validation-api-v1`

Author: M Arslan Ahmad
Version: 1, 2026-12-24. Formally accepted by the owner on 2026-12-25.
Scope: starting the accepted Volume 5 validation engine from the browser and reading its results.
Integration: PR #33, merged into `main` at `1b54486`.

The engine, its rules (`rules-v1.1`) and its thresholds are unchanged. This work adds a request
queue, four endpoints and the live screens. It repairs nothing and publishes nothing.

## 1. Decisions

The owner approved these on 2026-12-24.

| Topic | Decision |
| --- | --- |
| Who starts validation | The Manager only. This extends the R-B exception in [`backend-api-integration.md`](backend-api-integration.md); the Admin superset rule stays in force everywhere else. |
| Who reads results | Manager and Admin. The Seller has no access in this version. |
| Original values | The Manager sees the value of a flagged cell as the file gave it. The Admin sees totals only. |
| Customer identity | The customer ID is never sent to the browser, for any role. |
| Trigger | A button. A sealed import is not validated automatically. |

## 2. Endpoints

Base path, authentication, timestamps, error envelope and paging follow `api-10a-v1`.

| ID | Method and URL | Purpose | Roles |
| --- | --- | --- | --- |
| V1 | GET `/api/validations/` | Imports with a sealed receipt and the state of their validation | Manager, Admin |
| V2 | GET `/api/submissions/{submission_id}/validation/` | State and result of one import | Manager, Admin |
| V3 | POST `/api/submissions/{submission_id}/validation/` | Ask for validation; empty body | Manager |
| V4 | GET `/api/submissions/{submission_id}/validation/findings/` | Flagged cells in file order; `check`, `page`, `page_size` | Manager |

A refused role gets 403 whatever the ID. An unknown ID gets 404.

V3 answers 202 with a `Location` header when it creates a request, and 200 with the current state
when one is already waiting, running or completed. Simultaneous clicks create one request.

| Status and code | Meaning |
| --- | --- |
| 409 `receipt_not_ready` | V3: the import has no sealed receipt |
| 409 `validation_not_ready` | V4: there is no completed validation |
| 409 `validation_report_outdated` | The result was made with a retired rules version; V3 can replace it |
| 409 `validation_report_unavailable` | The saved result failed its integrity check and is not shown |
| 400 `invalid` | V4: `check` is not a row check code |

## 3. Request states

`NOT_REQUESTED` → `QUEUED` → `RUNNING` → `SUCCEEDED` or `FAILED`

- `SUCCEEDED` means the checks finished. It says nothing about the quality of the data.
- A failed request can be started again. A completed result is reused while its rules are active.
- The worker reports every 30 seconds. After 120 seconds of silence V2 sets `stale`, and the sweep
  marks the request `FAILED` with `worker_lost`.
- If a stopped worker still holds the engine's 10-minute lease, a new request returns to the queue
  and waits for the lease to end. In the live check the retry started about 11 minutes after the stop.
- The engine's own claims and fencing still decide which worker may write a result.

`failure` holds a fixed code and message. Exception text stays in the server log.

## 4. Result

`report` is present only when `state` is `SUCCEEDED`. It holds the engine's committed summary, the
rules and thresholds versions, the source profile, the summary digest and up to 20 repeated-sale
examples for each confirmation type. The frontend subtracts held rows from checked rows; every
other number is shown as stored.

`batch_number` and `position` are zero-based staging coordinates. The screen shows the position
counted from 1 within its batch. It is not the Excel or CSV line number.

Repeated sales (R07) are counts and examples. They are not in V4, which lists the six field checks.

A value longer than 200 characters is cut and ends with `…`.

## 5. Running it

- Table: `validation_validationrequest`, migration `validation.0003`. Existing tables are unchanged.
- Tasks: `validation.process_request` and `validation.sweep` (every 30 seconds). With
  `SUBMISSIONS_DISPATCH=db_poll`, `run_submission_worker` runs waiting validations after imports.
- Apply the migration before starting web or worker code that includes this work.
- The worker image must contain this code. An older image does not know the new tasks.

## 6. Limits

- One validation runs per worker process at a time, and an import and a validation share the worker.
- The Seller cannot see results. There is no cancel, download or notification.
- Held rows stay where they are. Repair, quarantine and publication belong to Volume 6.

## 7. Evidence

Runs by Claude on Windows on 2026-12-24 and 2026-12-25, on the uncommitted change. Every database
was a throwaway container. The owner's `dataxai` database and worker image were not used or changed.
Logs: `D:\DataXAi-Archive\validation-api-2026-12-25`.

- **Full suite:** 2,789 tests, 2,746 passed, 43 skipped, 0 failed. Every skip is on the approved
  Windows list and the skip check passed. The suite ran in parts. The tests that need the source
  database or the standard ports ran in a Linux container on a private network; the rest ran on
  Windows.
- **Browser:** 83 Playwright tests passed, 5 of them new. They use fixture responses.
- **Lint:** Ruff, Black, isort, TypeScript and Prettier were clean. No migration drift.
- **Live run:** Django and the frontend on Windows, the existing worker image running this branch's
  code, and a separate PostgreSQL and Redis.

| Demo file | Rows | Flagged by R01 to R06 | Held | Repeats (R07) | Time |
| --- | --- | --- | --- | --- | --- |
| CSV | 73,432 | 1,195 | 967 | 341 | 2 min 26 s, while the test suite was running |
| Excel | 73,432 | 1,195 | 967 | 341 | 2 min 1 s, after the worker-stop recovery |

- **Worker stop:** the worker was killed 25 seconds into the Excel validation. The API reported it
  stale after 96 seconds and failed the request with `worker_lost` after 108. The Manager's retry
  was accepted, waited for the lease and completed with the same counts as the CSV.
- **Roles, live:** the Seller got 403 on reading and starting, the Admin got 403 on starting and on
  flagged rows, and a start before the receipt was sealed got 409.
- **Linux CI:** passed on `main` at `1b54486` on 2026-12-25, for the backend and the frontend.

**NOT VERIFIED:** a worker image rebuilt with this code, the migration on the real `dataxai`
database, and an independent review.

## Note added 2026-12-26 — `rules-v1.2` (import mapping S1.5)

New validations use `rules-v1.2`. It changes only R06: which rows count as returns follows the return convention confirmed with the import's mapping, and template files keep the `C` rule. Each run pins its `return_convention`. Results made with `rules-v1.1` now return 409 `validation_report_outdated`, and V3 can replace them. R06 findings can carry the reason `NO_RETURNS_DECLARED` or `STATUS_DISAGREES`. The API shape is unchanged. See [`validation-rules-v1.2-design.md`](validation-rules-v1.2-design.md).
