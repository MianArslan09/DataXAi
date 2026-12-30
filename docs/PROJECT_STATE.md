# DataXAi — Project State

Persistent checkpoint, updated at the end of every volume. Append below; don't delete history.

## Historical Snapshot — 2026-10-04

This section records live repository observations made on 2026-10-04. It is retained as history and superseded by the latest dated checkpoint at the end of this file. Its status statements do not describe the current checkout.

### Repository
- Branch at inspection: `main`, tracking `origin/main`.
- HEAD at inspection: `56fc002` (`fix(scripts): E402 lint error introduced by the sys.path fix`).
- Before these documentation edits, Git status showed the new/untracked `AGENTS.md`, `.github/copilot-instructions.md`, `dataxaienv/`, and `docs/handbook/PROJECT_ROADMAP.md`; the first two and handbook roadmap were empty. `docs/PROJECT_ROADMAP.md` did not exist.
- `dataxaienv/Scripts/python.exe` exists in the live tree. Python version, Django/pytest imports, and dependency health were not checked during this documentation update.

### Implementation Observed
- The live `apps/etl/` inventory contains the source abstraction (`CsvSource`, `ExcelSource`, `PostgresSource`, and the `SourceBatch` contract), ETL tests, and `PipelineRun` model/migration.
- No ETL transform module appears in the live ETL file inventory. Volume 4.3 remains the next intended ETL milestone, subject to the bootstrap verification gate and its pending business-rule decisions.
- Existing app implementations must be confirmed from current source before claiming their status; this snapshot is not a full application audit.

### Verification Performed for This Snapshot
- Read repository overview, existing project-state history, existing agent guidance/roadmap files, live ETL file inventory, and Git state.
- No tests, migrations, Django checks, package installs, or application runtime checks were performed as part of this documentation update.
- Overall Django/bootstrap health: **NOT VERIFIED** in this update.
- Test suite: **NOT VERIFIED** in this update.
- Docker runtime: **NOT VERIFIED** in this update.
- PostgreSQL and UCI end-to-end behavior: historical checkpoint claims remain below; not re-run in this update.

## Historical Checkpoint Log

The following checkpoint entries are preserved from prior project history. Their results describe those earlier sessions and are not current verification unless independently repeated and recorded above.

---

## Checkpoint: Pre-Volume 4 Audit (post–Volume 3)

**Repo:** 21 commits, working tree clean, restored-and-reverified from `DataXAi_Volume_03_Repo.zip` this session (sandbox does not persist across sessions — rebuild venv with `pip install -r requirements/dev.txt` after unzipping).

### Implemented (real models, migrations, passing tests)
| App | Models | What's tested |
|---|---|---|
| `accounts` | `User` (custom, `role` field) | token obtain/refresh, `/me/` |
| `core` | `TimeStampedModel` (abstract), `AuditLogEntry` | RBAC matrix (3 roles), exception handler, health check |
| `etl` | `PipelineRun` | model defaults, `SET_NULL` on user delete — **no pipeline logic yet** |
| `healing` | `QuarantineRecord` | `resolve()`, double-resolution guard |
| `warehouse` | `Customer`, `Product`, `OrderLine` | constraints (price ≥0, qty can be negative, unique customer id) |

DRF: JWT auth (SimpleJWT), RBAC permission classes (`core.permissions`), consistent error envelope (`core.exceptions.custom_exception_handler`), shared pagination class. Docker Compose: 6 services (`db`,`cache`,`web`,`worker`,`beat`,`nginx`), YAML-valid.

### Placeholder (app registered, empty `models.py`, no logic)
`clv`, `dashboard`, `detection`, `forecasting`, `nlp`, `validation`.

### Verification status
| Check | Status |
|---|---|
| `manage.py check` / `makemigrations --check` / `pytest` | ✅ 29/29 passing, re-run this session |
| `ruff` / `black` / `isort` | ✅ clean |
| `docker compose config` (YAML) | ✅ valid |
| `docker compose build` / `up` / in-container health check | ❌ **NOT VERIFIED** — no Docker daemon in this sandbox (same limitation noted since Volume 2). Needs running on a machine with Docker. |
| `requirements/ml.txt` (pandas, SQLAlchemy, GE, prophet, xgboost, btyd) | ❌ **NOT VERIFIED** — declared, never installed. First real test is Volume 4. |
| Real UCI Online Retail II data flowing through the pipeline | ❌ **NOT VERIFIED** — sandbox network allowlist blocks `archive.ics.uci.edu`; needs the file uploaded or fetched outside this sandbox. |

### Known open design decision (blocking Volume 4's source layer)
Proposal Table 4/M1 pairs SQLAlchemy with "CSV + PostgreSQL" sources. Two readings: SQLAlchemy hits the *same* app DB Django's ORM already owns (redundant), or it hits a *separate* upstream/source DB (matches Figure 1, which draws "PostgreSQL Source" as an External Source outside the pipeline core, and is the only reading where adding SQLAlchemy is justified at all). **Recommendation: separate source DB**, via a new `SOURCE_DATABASE_URL` setting — proceeding on this basis unless corrected.

### Technical debt / deferred
- `forecasting`/`clv` schemas intentionally undesigned until Volumes 8–9 (real field shapes depend on model output).
- No Postgres integration tests yet (all DB tests run against SQLite via `config.settings.test`) — Volume 4 needs at least one test against real Postgres for the source-DB read path.

### Next volume prerequisites (Volume 4 — ETL Engine)
1. Resolve the source-DB decision above (proceeding with recommendation absent objection).
2. Install + smoke-test `pandas`, `SQLAlchemy` for real.
3. A small CSV fixture resembling UCI Online Retail II's columns (generated in-repo, not the full dataset).

---

## Checkpoint: Volume 4, Milestone 4.1 (ETL Prerequisites)

**Status: 4.1 COMPLETE. 4.2 not started — awaiting approval per the controlled milestone process.**

### Real UCI Online Retail II dataset — inspected characteristics (not fabricated)
Source: `online_retail_II.xlsx` (43.5MB), sheets `Year 2009-2010` (525,461 rows) + `Year 2010-2011` (541,910 rows) = **1,067,371 rows combined**.

| Characteristic | Finding |
|---|---|
| Columns | `Invoice, StockCode, Description, Quantity, InvoiceDate, Price, Customer ID, Country` (8 cols) |
| Dtypes | Invoice=object, StockCode=object, Quantity=int64, InvoiceDate=datetime64[ns] (no tz), Price=float64, Customer ID=float64, Country=object |
| Missing values | Description 4,382 (0.41%); Customer ID 243,007 (22.77%); all else 0 |
| Duplicates | 34,335 fully-duplicate rows (3.22%) |
| Date range | 2009-12-01 07:45 → 2011-12-09 12:50 |
| Quantity | min=-80,995, max=80,995, mean=9.94; 22,950 negative (2.15%); 0 zero |
| Price | min=-53,594.36, max=38,970.00, mean=4.65; **5 negative** (all `StockCode "B"`/"Adjust bad debt"); 6,202 zero (0.58%) |
| Cancellations | 19,494 `Invoice` values start with `C` (1.83%); 19,493 have negative qty; **1 anomaly has positive qty** (`C496350`) |
| Non-cancellation negative qty | 3,457 rows — negative `Quantity` but NOT `C`-prefixed (manual stock adjustments, distinct from customer cancellations) |
| CustomerID | 5,942 distinct non-null customers |
| StockCode | 5,305 distinct values; 11 administrative/non-product codes mixed in (`POST`, `DOT`, `M`, `D`, `S`, `ADJUST`, `PADS`, `CRUK`, `B`, `GIFT`, + `BANK CHARGES`/`gift_0001_*`), ~5,587 rows (0.52%) total |
| Country | 43 distinct; United Kingdom = 981,330 rows (91.9%) |
| Memory (loaded) | ~249MB as a pandas DataFrame (object dtypes) |
| Read performance | 74.7s to read both sheets via `pandas.read_excel(engine="openpyxl")` on this sandbox — real, measured, not estimated |

**Design-relevant findings flagged for Volume 4.3 (transform/business rules) — not decided or implemented yet:**
- Administrative StockCodes (POST/D/M/etc.) are not real products; loading them as `Product` rows would pollute the catalog. Needs a decision in 4.3.
- The 5 negative-price "Adjust bad debt" rows and the 1 positive-qty cancellation anomaly are edge cases the transform layer must explicitly handle, not silently coerce.

### Files created
- `apps/etl/tests/fixtures/online_retail_ii_sample.csv` — 18 rows, extracted directly from the real dataset (not synthetic), covering every characteristic above. Companion `fixtures/README.md` documents each row.
- `data/online_retail_II.xlsx` — the real dataset, copied in locally, **gitignored, not committed** (confirmed via `git check-ignore`).

### Files modified
- `requirements/ml.txt` — added `openpyxl>=3.1,<4` (new dependency; justified: real dataset ships as `.xlsx`, `pandas.read_excel` needs it). `pandas`/`SQLAlchemy` were already declared (Volume 2); now actually installed and import-verified for the first time.
- `config/settings/base.py` — added `SOURCE_DATABASE_URL` (external/upstream source, SQLAlchemy-managed, separate from `DATABASE_URL`) and `ETL_DATA_DIR`.
- `.env.example`, `README.md` — documented the `DATABASE_URL` vs `SOURCE_DATABASE_URL` distinction and dataset placement.

### Dependencies
| Package | Status |
|---|---|
| `pandas==2.3.3` | INSTALLED, VERIFIED (import + version check passed) |
| `SQLAlchemy==2.0.51` | INSTALLED, VERIFIED |
| `openpyxl==3.1.5` | INSTALLED, VERIFIED — **new**, justified above |
| `psycopg[binary]==3.3.4` | already installed (Volume 2), re-confirmed |

### Verification
| Check | Result |
|---|---|
| `manage.py check` | LOCALLY VERIFIED — 0 issues |
| `manage.py makemigrations --check --dry-run` | LOCALLY VERIFIED — no changes detected |
| `pytest` | LOCALLY VERIFIED — 29/29 passing (unchanged from Volume 3 — 4.1 touched no application logic) |
| `ruff` / `black --check` / `isort --check-only` | LOCALLY VERIFIED — clean |
| `docker compose config` (YAML) | LOCALLY VERIFIED — valid |
| `docker compose build` / `up` | **NOT VERIFIED** — no Docker daemon in this sandbox, unchanged since Volume 2 |
| Real dataset → warehouse load | **NOT VERIFIED** — no loading code exists yet; that's 4.2–4.4 |
| `SOURCE_DATABASE_URL` live connection | **NOT VERIFIED** — no source DB stood up yet; deferred to 4.2 |
| UCI VERIFIED | **NO** — dataset was inspected (real, measured), but not yet run through any pipeline (pipeline doesn't exist yet) |

### Deferred (explicitly, not silently)
- Docker `source_db` service — belongs to 4.2 (when the PostgreSQL source class actually needs something to connect to), not 4.1 (pure configuration).
- Resolution of the administrative-StockCode / anomaly-row handling — belongs to 4.3 (business rules).
- All actual source/transform/load code — 4.2, 4.3, 4.4 respectively.

### Volume 4.2 prerequisites
1. Approval to proceed.
2. Source interface/protocol design (CSV + PostgreSQL implementations).
3. `source_db` docker-compose service (deferred from 4.1, needed here).

---

## Checkpoint: Volume 4, Milestone 4.2 (Source Abstraction)

**Status: 4.2 COMPLETE. 4.3 not started — awaiting approval.**

### What was built
`apps/etl/sources/{contract,csv_source,excel_source,postgres_source}.py` + `apps/etl/exceptions.py` (5 new exception classes, all subclassing `core.exceptions.DataXAiError` — no parallel error system). Canonical contract: every source is a context manager yielding `SourceBatch(data: DataFrame[CANONICAL_COLUMNS], ...)`. Transform (4.3) will consume this without knowing which source produced it — proven, not asserted, by `test_sources_contract.py`.

### Files created
`apps/etl/exceptions.py`; `apps/etl/sources/{__init__,contract,csv_source,excel_source,postgres_source}.py`; `apps/etl/tests/test_sources_{csv,excel,postgres,contract}.py`; `apps/etl/tests/fixtures/{online_retail_ii_sample.xlsx,malformed.csv,missing_columns.csv}`; `scripts/verify_excel_source_real_data.py`.

### Files modified
`docker-compose.yml` (+`source_db` service, +`source_postgres_data` volume — deferred from 4.1, needed now); `.github/workflows/ci.yml` (+`source_postgres` service container, seeds `raw_transactions`, sets `TEST_SOURCE_DATABASE_URL`).

### Real UCI dataset verification (UCI VERIFIED = YES, for ExcelSource)
Ran `scripts/verify_excel_source_real_data.py` against the actual `data/online_retail_II.xlsx` (not the fixture). **Run twice, in two different sandbox sessions** (state doesn't persist between sessions - see repo-restore note at top of this file) - reporting both, since they differ and hiding that would be dishonest:

| Metric | Session 1 | Session 2 (this session) |
|---|---|---|
| Rows extracted | 1,067,371 | **1,067,371** (identical - correctness is stable) |
| Batches | 22 | 22 |
| Elapsed | 182.4s | **258.7s** |
| Peak memory (tracemalloc) | 68.0 MB | **68.0 MB** (identical) |

Row counts and memory are exactly reproducible; wall-clock time varies with this sandbox's underlying CPU/IO conditions between sessions, not with the code. Treat elapsed time as "~3-4 minutes, varies," not a precise constant.

**Bug found and fixed this session:** running the script directly (`python scripts/verify_excel_source_real_data.py`) failed with `ModuleNotFoundError: No module named 'config'` — Python puts the *script's* directory (`scripts/`) on `sys.path`, not the repo root, so `config` and the `apps/` import trick were never reachable. Fixed by explicitly inserting the repo root and `apps/` onto `sys.path` at the top of the script, before `django.setup()`. This only affects this standalone script, run outside `manage.py`/`pytest` (both of which already handle this correctly) - no application code was affected, confirmed by the full regression suite still passing 50/50 after the fix.

**Honest trade-off discovered, not hidden:** this streaming approach is slower than Volume 4.1's naive `pandas.read_excel()` benchmark (~3-4 min vs 74.7s) but uses dramatically less memory (68MB vs ~249MB). The streaming `openpyxl.iter_rows()` approach was chosen deliberately for the 8GB-RAM target hardware in the proposal's hardware requirements (§5.1) — memory was prioritized over raw speed. If a future volume needs faster bulk loads on beefier hardware, `pandas.read_excel()` directly is the documented alternative, at the stated memory cost.

### Postgres verification
Real (not mocked) local Postgres 16.14 installed in this sandbox for testing; `raw_transactions` table seeded from the same 18 real fixture rows as CSV/Excel. All `PostgresSource` tests — including a genuine connection-failure case (wrong port) — run against this real server.
**LOCALLY VERIFIED** = yes (this sandbox's Postgres). **CI wiring added** (a `source_postgres` service container + seed step in `ci.yml`) but **actual GitHub Actions execution is NOT VERIFIED** — this sandbox cannot trigger a real CI run; needs confirming on an actual push.
One real hiccup during this session: the local Postgres server process stopped mid-session (data survived, `service postgresql start` brought it back) — noted here in case it recurs; not a code defect.

### Verification summary
| Check | Result |
|---|---|
| `manage.py check` / `makemigrations --check` | LOCALLY VERIFIED |
| `pytest` (full regression, Volumes 1–4.2) | LOCALLY VERIFIED — **50/50 passing** (29 pre-existing + 21 new; some Postgres tests skip cleanly, not falsely-pass, if no Postgres is reachable) |
| `ruff` / `black --check` / `isort --check-only` | LOCALLY VERIFIED — clean across `apps/`, `config/`, `scripts/` |
| `docker compose config` (YAML) | LOCALLY VERIFIED |
| `docker compose build` / `up` | **NOT VERIFIED** — no Docker daemon in this sandbox, unchanged since Volume 2 |
| CI workflow (`source_postgres` wiring) | **NOT VERIFIED** — YAML-valid, never actually run on GitHub |
| PostgresSource against real Postgres | **POSTGRES VERIFIED** (local sandbox instance) |
| ExcelSource against the real UCI file | **UCI VERIFIED** (see table above) |
| CsvSource against real-scale data | **NOT VERIFIED** at real scale — only the 18-row fixture + malformed/missing-column edge cases. Lower risk than Excel (pandas' native `chunksize` is well-established library behavior, not custom code), but not proven at 1M-row scale. Deferred as a nice-to-have, not a blocker. |

### Known limitation (documented, not hidden)
`PostgresSource` assumes the source table already matches `CANONICAL_COLUMNS`. Real arbitrary-schema upstream systems would need per-deployment column mapping — out of scope for this FYP, noted as future work.

### Dependencies
No new packages beyond Volume 4.1 (`pandas`, `SQLAlchemy`, `openpyxl`, `psycopg` — all already declared and installed). Unrelated finding while reinstalling `requirements/ml.txt` this session: `btyd>=0.2` does not resolve on PyPI (only an alpha `0.1a1` exists, Python-version-restricted). **Not a 4.2 blocker** — flagged here for Volume 9.

### Volume 4.3 prerequisites
1. Approval to proceed.
2. `CANONICAL_COLUMNS` (raw source names) → warehouse field names (`invoice_no`, `stock_code`, ...) alias map design.
3. Resolution of the administrative-StockCode (`POST`/`D`/`M`/etc.) and anomaly-row (negative price, positive-qty cancellation) handling, flagged in 4.1, still undecided.

---

## Historical Bootstrap Checkpoint — 2026-10-04

**Date:** 2026-10-04
**Repository:** `D:\DataXAi`

This section records the bootstrap/environment checkpoint reported for the checkout on 2026-10-04. It is preserved as historical evidence and is superseded by the latest dated checkpoint below.

## Git

- Alignment baseline reported: branch `main`, remote `origin` → `https://github.com/MianArslan09/DataXAi.git`, local `main` tracking `origin/main`, working tree clean after Git alignment.
- At the start of this documentation task, status showed existing context-file edits, `dataxaienv/`, and `docs/handbook/PROJECT_ROADMAP.md` as untracked. The final status check for this task lists `docs/PROJECT_STATE.md` as modified and `AGENTS.md`, `.github/copilot-instructions.md`, `docs/PROJECT_ROADMAP.md`, and `dataxaienv/` as untracked; `docs/handbook/PROJECT_ROADMAP.md` no longer appears in that final output. Do not discard these paths.

## Environment

- Environment: `D:\DataXAi\dataxaienv` (recreated; reported for this checkpoint).
- Python: `3.12.10`.
- pip: `26.2.1`.
- `requirements/dev.txt` installation: completed successfully (reported).

## Current Verification

- `python manage.py check`: **LOCALLY VERIFIED** — “System check identified no issues (0 silenced).”
- `python manage.py makemigrations --check --dry-run`: **NOT VERIFIED** in the current environment.
- Full current pytest run after environment recreation: **NOT VERIFIED**.
- Current re-verification is in progress; do not infer any additional test counts or results.
- Volume 4.2 remains historical checkpoint evidence; re-verify it against the live checkout as needed.
- Volume 4.3 implementation has **NOT started**.

---

# Current Live Checkpoint — 2026-10-11: Volume 4.3.1

This checkpoint records the live repository and verification evidence reviewed on 2026-10-11. Older dated snapshots and milestone history above are retained as historical records and are not current status.

## Repository baseline

- Repository: `D:\DataXAi`; branch: `main`.
- HEAD: `136c6db` (`feat(etl): implement transform layer and alias mapping`), also at `origin/main` during this audit.
- Preceding source-database host-port change: `d90dc51` (`fix(docker): expose source database for local ETL tests`).
- Existing local changes were preserved: modified `.gitignore` and `docs/PROJECT_STATE.md`; untracked `.github/copilot-instructions.md`, `AGENTS.md`, and `docs/PROJECT_ROADMAP.md`.
- The untracked `DataXAi Volume Tracker.xlsx` was found during this audit and updated in place; its existing sheet, table, formatting, and data-validation structure were preserved. The workbook contains no formulas.
- No application source, test, dependency, Docker, environment, or database files were changed during this documentation reconciliation.

## Volume 4.3.1 implementation

The following files are present in Git from commit `136c6db`:

- `apps/etl/transforms/__init__.py`
- `apps/etl/transforms/contract.py`
- `apps/etl/transforms/alias_mapper.py`
- `apps/etl/tests/test_transforms_contract.py`
- `apps/etl/tests/test_transforms_alias.py`

The data flow is:

`CSV / Excel / PostgreSQL -> SourceBatch -> AliasMapper -> TransformedBatch`

`SourceBatch` carries the source's raw canonical columns and extraction metadata. `AliasMapper` selects the eight required raw columns in `CANONICAL_COLUMNS` order, renames them using the immutable `ALIAS_MAP`, drops unexpected extra columns, and returns a `TransformedBatch` carrying the source name, batch number, and extraction timestamp. Missing required raw columns raise the existing `MissingColumnsError`; the mapper rechecks them because a batch's DataFrame can be mutated after construction.

Tests verify that mapping preserves row order, index, values, dtypes, row count, and batch metadata and does not mutate the input DataFrame. The mapper's output has exactly the target columns in deterministic order. `TransformedBatch` itself enforces the presence of every target column while allowing a superset for later stages to add derived fields.

Volume 4.3.1 is structural mapping only. Type coercion, date parsing/normalization, data validation, filtering, healing, and loading are separate responsibilities and are not implemented by this substep. The fixture tests also verify that this mapping does not remove or decide the status of duplicate rows, administrative stock codes, negative prices, null values, or cancellation anomalies.

## Latest local verification evidence

The ETL test runs used the existing Windows `dataxaienv` and a process-local `TEST_SOURCE_DATABASE_URL` pointing to `postgresql+psycopg://dataxai_source:dataxai_source@localhost:5433/dataxai_source`, with `PGCONNECT_TIMEOUT=3`. These overrides were not persisted as environment changes.

| Check | Result |
|---|---|
| Focused PostgreSQL/source/transform suite | **28 passed**; included real PostgresSource tests and PostgreSQL-to-transform comparison |
| Full `pytest -q -rs` suite | **89 passed, 0 skipped** |
| `ruff check apps config` | Passed |
| `black --check apps config` | Passed; 109 files unchanged |
| `isort --check-only apps config` | Exit code 0; 11 files skipped by isort configuration |
| `python manage.py check` | Passed; no system-check issues |
| `docker compose config --quiet` | Passed |
| `python manage.py makemigrations --check --dry-run` | Reported no model changes, but emitted a warning because host-side application-database authentication failed; migration-history consistency is **NOT VERIFIED** |

The source PostgreSQL service was healthy on host port `5433`. Its `dataxai_source` database contained `raw_transactions` with 18 fixture rows and the expected eight source columns. The PostgreSQL tests were therefore run against the source database, not the application database.

## Historical Application Database Caveat at the 4.3.1 Checkpoint

This records the state at the time of the Volume 4.3.1 checkpoint. The 2026-10-11 database-recovery follow-up below supersedes this caveat for the current local environment.

The separate application PostgreSQL service is `db` on host port `5432`. Its `dataxai` database and `dataxai` role exist inside the container, but the application database had no `django_migrations` table when inspected. A Windows host connection to `localhost:5432` reached PostgreSQL but failed password authentication for `dataxai`. A host-side Django migration-history check therefore did not complete. The successful `manage.py check` and “No changes detected” model-drift result did not establish application database migration state or production readiness at that earlier checkpoint.

## Milestone status and handoff

- **4.3.1 — Implemented and locally verified; awaiting project-owner review and acceptance.** Passing tests are implementation evidence, not owner acceptance.
- **4.3.1a — Planned, not started.** Scope: duplicate canonical-column protection and dedicated tests.
- **4.3.2 — Planned, not started.** Scope: type coercion. Do not begin until 4.3.1 and 4.3.1a are integrated, locally verified, reviewed, and explicitly accepted.
- Later transformation steps, ETL loading, PipelineRun orchestration, and the full Volume 4 end-to-end checkpoint remain planned. Volume 4 is not complete.
- Full UCI-dataset transformation and application-database migration-history verification were not performed in this checkpoint.

## Development diary: transform-layer checkpoint

The transform layer is needed to separate source-specific extraction from downstream processing. CSV, Excel, and PostgreSQL adapters produce the same `SourceBatch` contract, so downstream code can consume a stable representation without knowing the source implementation. `TransformedBatch` is the next contract: it retains lineage metadata while exposing warehouse-oriented field names.

For 4.3.1, the approved design is a deterministic alias map from the eight raw UCI names to warehouse field names. The mapper selects the canonical inputs in their defined order, discards unrelated extra columns, rejects missing required fields with the existing ETL exception, and changes names only. The tests demonstrate source-independent behavior across CSV, Excel, and the reachable PostgreSQL fixture, along with preservation of rows, values, dtypes, index, and metadata and no mutation of the input frame.

Type conversion, date normalization, validation, business-rule resolution, healing, and database loading are outside this substep. In particular, negative quantity remains valid business data; negative unit price is a fault for the appropriate later stage. Tests demonstrate software behavior on the checked fixtures; they are not research-paper evidence or thesis conclusions.

The source-database debugging lesson was to distinguish the application database (`db`, port 5432) from the ETL source database (`source_db`, port 5433), and to set a host-reachable test URL when running pytest from Windows. The source integration tests now pass. At this checkpoint the application database still had an authentication/migration-history caveat; the later dated follow-up records its recovery for the current local environment. The next gate is project-owner review and acceptance of 4.3.1; only after that should 4.3.1a be considered. Keep 4.3.2 blocked until both preceding substeps pass review and local verification.

---

## Follow-up Checkpoint — 2026-10-11: Application Database Recovery

This dated follow-up records the successful recovery of the local application PostgreSQL database after the authentication and missing-migration-history issue documented in the preceding checkpoint. It supersedes that earlier caveat for the current local environment only; the earlier observation remains preserved as historical evidence.

**Status: LOCALLY VERIFIED** for local application database bootstrap and migration state only.

The relevant existing milestone is **Volume 3 — Database Design, Authentication, Authorization & Core Backend Infrastructure**. The Volume 3 handbook describes creating and migrating the application's database schema. Volume 2 provides the environment and Docker database service, but this recovery concerns application schema migrations and therefore is recorded under Volume 3. It is separate from ETL Volume 4.3.1.

### Verified recovery evidence supplied for this checkpoint

- The application PostgreSQL Compose service `db` was healthy on host port `5432`.
- The target database and role were both `dataxai`.
- Before migration, the `public` schema contained zero tables.
- A read-only migration plan listed the initial Django migrations.
- `python manage.py migrate` completed successfully; every migration in the reported plan ended in `OK`.
- `python manage.py showmigrations` showed all listed migrations as applied (`[X]`).
- `python manage.py check` reported no system-check issues.
- A final PostgreSQL query reported 22 tables in the `public` schema.
- Effective Django database settings used database `dataxai`, user `dataxai`, host `localhost`, and port `5432`.

The prior host-side password-authentication failure and absence of `django_migrations` were true observations at the earlier checkpoint, before recovery. The migration-history caveat is now superseded for this local database by the successful migration and `showmigrations` evidence above.

This evidence verifies local database bootstrap and migration state only. It does not establish successful end-to-end application workflows, production readiness, or resolution of unrelated issues. As of October 11, 2026, Volume 4.3.1 remains implemented and locally verified, awaiting project-owner review and acceptance; 4.3.1a and 4.3.2 remain planned and not started.

---

## Current Milestone Status — 2026-10-16

This update supersedes the 2026-10-11 milestone status above while preserving that dated snapshot as history.

- **4.3.1 — Alias mapping: IMPLEMENTED and LOCALLY VERIFIED.** Current-main implementation commit: `c406b19`. The repository records implementation and verification; formal owner acceptance is not established by the current documentation.
- **4.3.1a — Duplicate canonical-column protection: IMPLEMENTED, COMMITTED, and LOCALLY VERIFIED.** Current-main commit: `35f0e8d`, which adds `AmbiguousColumnsError`, rejects duplicate required source labels, and adds focused ambiguity tests. Formal owner acceptance is not separately recorded in the current documentation.
- **4.3.2 — Type coercion: NEXT PLANNED MILESTONE; NOT IMPLEMENTED.** Preserve the existing prerequisite gate requiring 4.3.1 and 4.3.1a to be reviewed and explicitly accepted before starting.

This status update does not claim fresh test execution, end-to-end ETL completion, or production readiness.

---

## Current Live Checkpoint — 2026-10-18: Volume 4.3.2 (Type Conversion)

This update records the implementation and live verification of Volume 4.3.2 (Type Conversion) and supersedes the 2026-10-16 milestone status above while preserving all prior dated snapshots and historical entries as project history.

### Repository Baseline
- Repository: `D:\dataxai`; branch: `main`.
- Base HEAD at start of milestone: `b532892` (`docs: reconcile ETL milestone status`).
- Working tree at checkpoint: uncommitted implementation, test, verification, and documentation changes preserved for owner review (not staged or committed).

### Prerequisite Acceptance Status
- **Volume 4.3.1 (Transform contract and alias mapping):** IMPLEMENTED at commit `c406b19`, LOCALLY VERIFIED, and **EXPLICITLY OWNER ACCEPTED**.
- **Volume 4.3.1a (Duplicate canonical-column protection):** IMPLEMENTED at commit `35f0e8d`, LOCALLY VERIFIED, and **EXPLICITLY OWNER ACCEPTED**.

### Volume 4.3.2 Implementation Summary
- `apps/etl/exceptions.py`: Added `TypeConversionError` subclassing `ETLError` (and `core.exceptions.DataXAiError`). Carries diagnostic context without unbounded data leaks: `source_name`, `batch_number`, `column`, `row_index`, truncated representation of `bad_value` (up to 200 chars), reason string, and explicit exception chaining via `cause`.
- `apps/etl/transforms/type_converter.py`: Added `TypeConverter` class operating on `TransformedBatch` inputs (post-`AliasMapper`) yielding a new `TransformedBatch` with typed columns.
  - `invoice_no`: Nullable string (`pd.StringDtype()`), integral float IDs converted without trailing `.0`, leading zeros preserved.
  - `stock_code`: Nullable string (`pd.StringDtype()`), administrative codes (`POST`, `D`, `M`, etc.) preserved.
  - `description`: Nullable string (`pd.StringDtype()`), whitespace preserved, null values retained as `pd.NA`.
  - `quantity`: Nullable integer (`pd.Int64Dtype()`), rejects fractional/non-finite values, negative quantities preserved as valid business returns/cancellations.
  - `invoice_date`: `datetime64[ns]`, deterministic parsing of native datetime/timestamp objects and the `YYYY-MM-DD HH:MM:SS` string format, rejects ambiguous formats, no timezone assigned or converted.
  - `unit_price`: `object` column containing exact `decimal.Decimal` instances. Converted from float via `str()` to prevent new binary floating-point error; validates scale (`decimal_places <= 4`) and precision (`max_digits <= 12`) matching `warehouse.OrderLine.unit_price`; rejects non-finite values and overflow without rounding; preserves negative prices at this stage.
  - `external_customer_id`: Nullable string (`pd.StringDtype()`), numeric IDs like `13085.0` converted to `"13085"` without `.0`, textual IDs with leading zeros preserved, missing values preserved as `pd.NA` (never literal string `"nan"` or `"None"`).
  - `country`: Nullable string (`pd.StringDtype()`), nulls preserved.
  - Batch invariants: Input immutability preserved (deep copy), row count, row order, DataFrame index, canonical column order (`TARGET_COLUMNS`), and source batch metadata (`source_name`, `batch_number`, `extracted_at`) preserved. Fails atomically on invalid non-null value without returning partial batches.
- `apps/etl/transforms/__init__.py`: Exported `TypeConverter`.
- `apps/etl/tests/test_transforms_type_converter.py`: Comprehensive test suite containing 82 unit and integration tests across all eight columns, edge cases, error reporting, batch behavior, and fixture pipelines.
- `scripts/verify_type_converter_real_data.py`: Full UCI dataset streaming verification script.

### Verification Evidence Supplied

| Verification Check | Scope | Result | Details |
|---|---|---|---|
| Focused type converter suite | `apps/etl/tests/test_transforms_type_converter.py` | **82 passed** | Unit tests for all 8 target columns, null retention, error reporting, input immutability, determinism, and 18-row fixture pipelines |
| Full pytest test suite | All registered test modules across apps | **170 passed, 7 skipped** | 88 pre-existing + 82 new tests passed. 7 Postgres integration tests cleanly skipped due to no local PostgreSQL server on port 5432 |
| Ruff linter | `apps/`, `config/` | **PASSED** | Clean across all packages (including `B905` strict zip checks) |
| Black formatter | `apps/`, `config/` | **PASSED** | 112 files left unchanged |
| isort import sorter | `apps/`, `config/` | **PASSED** | Imports cleanly sorted; 11 files skipped by configuration |
| Django system check | `python manage.py check` | **PASSED** | 0 issues identified (0 silenced) |
| Docker Compose configuration | `docker compose config --quiet` | **PASSED** | Compose configuration valid |
| Git whitespace check | `git diff --check` | **PASSED** | Zero trailing whitespace or merge conflict markers |
| Real UCI dataset acceptance | `data/online_retail_II.xlsx` (1,067,371 rows) | **PASSED** | Full streaming pipeline `ExcelSource -> AliasMapper -> TypeConverter`. 22 batches, 1,067,371 rows accounted for, 0 conversion errors. 22,950 negative quantities preserved; 5 negative prices preserved; 243,007 null customer IDs preserved; 4,382 null descriptions preserved. Peak memory: 97.6 MB. Real-data script completed with both final PASS messages after setting `PYTHONIOENCODING=utf-8` |

### Architectural Boundary Discipline
- Volume 4.3.2 strictly performs type conversion.
- No Great Expectations validation, Pydantic row validation, auto-healing, quarantine/DLQ, anomaly detection, forecasting, CLV, or NLP logic has been introduced into the ETL transform layer.
- Negative quantities remain valid business data. Negative unit prices are preserved as data-quality faults for downstream validation to handle.

### Milestone Status and Development Gate
- **4.3.1 — Alias mapping:** IMPLEMENTED, LOCALLY VERIFIED, and OWNER ACCEPTED.
- **4.3.1a — Duplicate canonical-column protection:** IMPLEMENTED, COMMITTED, LOCALLY VERIFIED, and OWNER ACCEPTED.
- **4.3.2 — Type coercion:** **IMPLEMENTED and LOCALLY VERIFIED.** Pending project-owner review and formal acceptance.
- Volume 4.3.2 is **NOT marked formally accepted**. Do not advance to Volume 4.3.3 until the owner reviews the diff and explicitly authorizes the next step.

### Correctness Review Follow-up - 2026-10-18

This follow-up records corrections to the uncommitted Volume 4.3.2 implementation. The preceding 82-test / 170-test and full UCI workbook results describe the earlier implementation; they are preserved as prior evidence, not fresh verification of these corrections.

**IMPLEMENTED:**
- Quantity strings now use exact Decimal parsing instead of a float intermediate. Fractional values cannot silently become integers, valid Int64 limits are preserved, and out-of-range values raise contextual `TypeConversionError` before pandas array construction.
- Price conversion removes only insignificant trailing zeros using the Decimal tuple, without applying Decimal context rounding. Exactly representable values such as `1.23000` and zero with redundant scale are accepted; genuinely excessive scale and magnitude remain rejected. Negative quantities and negative prices remain preserved for their designated downstream handling.
- Date conversion checks nanosecond representability per row and reports out-of-range or timezone-aware inputs through `TypeConversionError`; it does not assign or convert timezones. Integer/date array construction also wraps pandas cast exceptions, identifies the original failing row/value where available, and chains the original exception. If only the combined array fails, the message explicitly records that no individual failing row was identified. Diagnostic messages retain the bounded offending-value representation.
- The real-data verifier now returns exit code 1 for missing input, row-accounting mismatch, or conversion errors, and propagates its result through `sys.exit(main())`. PASS/FAIL text is ASCII; paths and error details are escaped for encoding portability.
- Added 40 regression cases across `apps/etl/tests/test_transforms_type_converter.py` and the new `apps/etl/tests/test_verify_type_converter_real_data.py`. Script tests use the existing 18-row fixture and temporary copies, not the full workbook.

**LOCALLY VERIFIED** using the existing Windows `dataxaienv`:

| Check | Current result |
|---|---|
| Focused converter and verifier tests | **122 passed** |
| Full pytest suite | **210 passed, 7 skipped**; all skips were PostgreSQL integration tests because the configured source database at localhost:5432 was unreachable |
| Ruff | `ruff check apps config scripts/verify_type_converter_real_data.py` completed successfully |
| Black | `black --check` completed successfully for all four changed Python files, checked individually |
| isort | `isort --check-only` completed successfully for all four changed Python files |
| Windows output/exit behavior | Strict cp1252 streams cover success, row mismatch, and Unicode error details; actual subprocesses with `PYTHONIOENCODING` removed exit 1 for missing input and row mismatch |
| Git whitespace | `git diff --check` completed successfully |

The full-suite command used a process-local `PGCONNECT_TIMEOUT=3`; pytest temporary files were directed into `.pytest_cache/` because its default temporary directory was unavailable. No dependencies were installed or changed.

**NOT VERIFIED** after these corrections: full 1,067,371-row UCI workbook run, live PostgreSQL behavior, Docker runtime, Django system checks, and migrations. Earlier checkpoints remain historical evidence for those scopes.

All pre-existing uncommitted changes remain preserved. Nothing was staged, committed, or pushed. Volume 4.3.2 remains pending owner review and formal acceptance; Volume 4.3.3 has not begun.

### Final Targeted Defect Resolution - 2026-10-18

This follow-up supersedes the preceding verification limitations only where new evidence is recorded below. All earlier checkpoints remain historical evidence. It concerns Volume 4.3.2 only and does not establish owner acceptance.

**IMPLEMENTED:**
- `_is_null()` explicitly distinguishes Decimal signaling NaN from quiet NaN before calling pandas. Signaling NaN raises `TypeConversionError` with source, batch, target column, index, and offending-value context across all eight columns, including text fields. Ordinary nulls and quiet Decimal/NumPy NaN retain their established null semantics. No broad exception suppression was added.
- Python floating prices use `str()`; NumPy floating prices use `np.format_float_scientific(..., unique=True, trim="-")` at their original dtype. Price-column iteration uses the pandas array to avoid widening float32 before conversion. The shortest round-trip text defines decimal intent; original source precision already lost in a floating scalar cannot be recovered. Meaningful digits beyond scale 4 or integral precision 8 remain rejected, without rounding. Infinities remain rejected; quiet NaN remains null.
- Compatible Decimal instances retain their supplied representation and identity, including `Decimal("10.0000")`. Only insignificant trailing zeros required to achieve exact scale compatibility are removed, without applying Decimal context rounding. Negative quantities and negative prices remain preserved.
- The real-data verifier now reports extracted input rows/batches separately from converted output totals and checks negative-quantity, negative-price, null-customer, and null-description counts against each actual source batch. Preservation failures terminate verification unsuccessfully.
- Added regressions for signaling/quiet Decimal NaN in every column, input immutability, float32/float64 typed and object columns, meaningful extra digits, non-finite prices, precision boundaries, Decimal representation retention, and verifier preservation failures. Added a real PostgreSQL -> AliasMapper -> TypeConverter comparison with the existing CSV fixture and per-batch invariants.

**LOCALLY VERIFIED / POSTGRES VERIFIED:**

| Check | Final result |
|---|---|
| Focused TypeConverter and verifier tests | **186 passed, 0 skipped**; process exit code **0** |
| Complete pytest suite | **281 passed, 0 skipped**; process exit code **0** |
| Dedicated PostgreSQL integration suite | **8 passed, 0 skipped**; process exit code **0**, including the new source-to-converter comparison |
| Ruff | `ruff check .` completed with exit code **0** |
| Black | Configured check over **117 repository Python source files** completed with exit code **0** |
| isort | Configured check over the same source files completed with exit code **0** |
| Git whitespace | `git diff --check` completed with exit code **0** |

Tests used the existing `dataxaienv` and the repository's existing CI `TEST_SOURCE_DATABASE_URL`, supplied only to the verification process for source PostgreSQL on `localhost:5433`, with `PGCONNECT_TIMEOUT=3`. The source database was read successfully and contained the existing 18-row `raw_transactions` fixture. Localhost access was blocked in the sandbox, so the database-backed suites ran in the authorized local environment. No fixture reseeding, infrastructure changes, credential changes, or persistent environment changes were performed. Earlier seven-test skip reports did not establish stopped containers: the test helper defaults to the application database port 5432, catches all connection failures as skips, and does not read Django's `SOURCE_DATABASE_URL` setting.

Quality-check file discovery excluded ignored virtual-environment/test-cache copies and applied the existing migration exclusion. No quality configuration or dependencies were changed.

**UCI VERIFIED:** The full `data/online_retail_II.xlsx` workbook was streamed once through `ExcelSource -> AliasMapper -> TypeConverter` after the final code and regression checks passed. Both sheets were processed. The process completed with both ASCII PASS messages under the default Windows output encoding, with `PYTHONIOENCODING` explicitly unset for that process.

| Real-dataset check | Actual final result |
|---|---|
| Extracted input rows / converted output rows | **1,067,371 / 1,067,371** |
| Input batches / output batches | **22 / 22** |
| Conversion errors | **0** |
| Negative quantities preserved | **22,950** |
| Negative prices preserved | **5** |
| Null customer IDs preserved | **243,007** |
| Null descriptions preserved | **4,382** |
| Script-measured elapsed time / tracemalloc peak | **540.4 seconds / 97.6 MB**; traced Python allocations, not total process memory |
| Direct process exit code | **0**, captured immediately from PowerShell `$LASTEXITCODE` and returned by the calling command |

Each source batch's four preservation counts were asserted against its converted output. The successful run therefore verifies the current implementation, not merely the prior historical UCI checkpoint. It establishes extraction/mapping/conversion only; no warehouse load or later milestone was run.

**Existing configuration risk:** A read-only probe using the application's existing `.env` `SOURCE_DATABASE_URL` credentials against the host-mapped source port failed authentication. The existing CI test credentials connected successfully. `.env` and all database credentials remain unchanged; passing source integration tests do not verify the application's differently configured connection.

Files changed in this pass: `apps/etl/transforms/type_converter.py`, `apps/etl/tests/test_transforms_type_converter.py`, `apps/etl/tests/test_verify_type_converter_real_data.py`, `scripts/verify_type_converter_real_data.py`, and this checkpoint file. All other pre-existing changes remain preserved. Nothing is staged, committed, or pushed. Volume 4.3.2 remains pending owner review and formal acceptance; Volume 4.3.3 has not begun.

---

## Final Owner Acceptance Record - 2026-10-18: Volume 4.3.2 (Type Conversion)

The project owner explicitly FORMALLY ACCEPTED Volume 4.3.2 (Type Conversion) on 2026-10-18. Current milestone status: **IMPLEMENTED, LOCALLY VERIFIED, and FORMALLY OWNER ACCEPTED**.

This dated record supersedes earlier statements that 4.3.2 was awaiting owner review or formal acceptance. All previous checkpoints, including their verification results and limitations at the time, remain preserved as historical evidence. Acceptance is based on the owner's explicit instruction, not inferred from passing tests.

### Final Verification Evidence Accepted

| Check | Recorded final evidence |
|---|---|
| Focused TypeConverter and verifier tests | **186 passed, 0 skipped** |
| Complete pytest suite | **281 passed, 0 skipped** |
| PostgreSQL integration suite | **8 passed, 0 skipped**, using the existing source database on `localhost:5433` |
| Full UCI Retail II verification | **1,067,371 input rows and 1,067,371 output rows**, **22 input/output batches**, **0 conversion errors**, direct process exit code **0** |

The final UCI run also preserved 22,950 negative quantities, 5 negative prices, 243,007 null customer IDs, and 4,382 null descriptions, with Windows-compatible output and no `PYTHONIOENCODING` override. Detailed execution and quality-check evidence remains in the preceding final targeted defect-resolution checkpoint. These are recorded results from that verification pass; no tests or dataset verification were rerun for this documentation-only acceptance update.

### Separate Open Configuration Risk

The application's existing `.env` `SOURCE_DATABASE_URL` credentials failed authentication against the host-mapped source database. The successful PostgreSQL tests used the existing CI `TEST_SOURCE_DATABASE_URL` on `localhost:5433`. The application-configured connection remains unverified and the authentication issue remains open; credentials and `.env` are unchanged. This separate configuration risk does not revoke or expand the owner's acceptance of Volume 4.3.2.

### Scope and Next Development Gate

Volume 4.3.2 type conversion is complete and formally accepted. The full ETL pipeline remains incomplete: later transformation work, loading, PipelineRun orchestration, and full end-to-end pipeline verification are not established by this acceptance.

**Volume 4.3.3 remains closed until the project owner explicitly authorizes it.** Formal acceptance of 4.3.2 does not authorize implementation of 4.3.3 or any later milestone.

This acceptance update changes only `docs/PROJECT_STATE.md`, `docs/PROJECT_ROADMAP.md`, `AGENTS.md`, and `.github/copilot-instructions.md`. Implementation, tests, configuration, dependencies, and the Excel volume tracker remain untouched. Existing modified and untracked work remains preserved; nothing is staged, committed, or pushed.

---

## Cancellation-Enrichment Review - 2026-10-20: Volume 4.3.3 Substep

Volume 4.3.3 covers the broader **Dates and Business Rules** work. The project owner explicitly approved implementation of **BR-001 through BR-004 cancellation-marker enrichment only**. This authorization supersedes earlier closed-gate wording only for that substep; it is not formal acceptance of the implementation.

**Status:** Cancellation enrichment is **IMPLEMENTED, TESTED, and LOCALLY VERIFIED** within the scope of the owner-provided execution evidence below. Formal substep acceptance remains pending owner confirmation. The entire Volume 4.3.3 milestone is neither complete nor formally accepted. Explicit date/timezone normalization remains pending design and implementation.

### Resumed Repository Baseline and Audit

- Branch `main`, HEAD `5aa0bb8` (`fix(ci): defer incompatible BTYD dependency`), following accepted type-conversion commit `86ab08a`.
- Existing changes at resume: modified `apps/etl/transforms/__init__.py`; untracked `apps/etl/transforms/business_rules.py`, `apps/etl/tests/test_transforms_business_rules.py`, and `DataXAi_4.3.3_Code_Review.txt`. All were preserved. The text file contains source/test excerpts; the independent review conclusion below is attributed to the owner's report.
- `git diff --check` completed with exit code 0 before documentation changes.
- The resumed source audit found no blocking contract violations. No implementation or test changes were necessary, and no test suite or dataset verification was rerun during this documentation reconciliation.

### Implemented Contract and Preservation

- `BusinessRules.apply(TransformedBatch) -> TransformedBatch` follows `AliasMapper -> TypeConverter`. The existing Transform protocol, AliasMapper, TypeConverter, warehouse schema, and exception hierarchy are unchanged.
- **BR-001:** Known nonblank strings use strict uppercase `C` prefix matching. No trimming, case conversion, quantity inference, or source-value rewriting occurs.
- **BR-002:** Null, empty, and whitespace-only invoice identifiers retain their rows and receive `pd.NA` in a pandas nullable `boolean` column. Ordinary null sentinels and quiet NaN remain unknown; signaling Decimal NaN is rejected contextually.
- **BR-003:** An existing `is_cancellation` column raises `AmbiguousColumnsError` before enrichment can overwrite it.
- **BR-004:** Unexpected non-null invoice types raise `ETLError` with source, batch, column, row index, and a value representation bounded to 200 characters. No implicit conversion occurs.
- Required target-column presence and duplicate `invoice_no` columns are checked at the point of use. Missing and ambiguous schemas reuse existing ETL exceptions.
- A new DataFrame receives exactly one appended field, assigned positionally to preserve duplicate indexes. Original columns, values, dtypes, Decimal representations, datetime values, row order/count, indexes, and source/batch/extraction metadata are preserved. Empty batches and deterministic equivalent inputs are covered. Failures return no partial result.
- CSV and Excel fixture tests exercise the full source -> alias -> type conversion -> enrichment sequence: 18 retained rows, 5 true markers, 13 false, 0 unknown, and the repeated record retained. Tests also preserve negative quantities/prices, missing customer IDs/descriptions, administrative codes, extra columns, and input immutability.
- No validation-engine rules, healing, quarantine, loading, date/timezone normalization, return/refund classification, or analytics logic was introduced.

### Owner-Provided Local Verification Evidence

The project owner reported the following checks after the usage-limit interruption. These are **user-provided local execution results**, not fresh executions by the resumed agent.

| Check | Reported result | Exit code |
|---|---|---|
| Focused BusinessRules suite | **47 passed** | **0** |
| Full pytest suite | **320 passed, 8 skipped**, elapsed **542.36 seconds** | **0** |
| Ruff on the three affected Python files | Passed | **0** |
| Black on the three affected Python files | Passed | **0** |
| isort on the three affected Python files | Passed | **0** |
| Independent source review | Completed; no blocking contract violations reported | Not applicable |

Earlier agent-run results remain distinct: the final focused run had 47 passed, and the ETL regression run had 295 passed, 8 skipped, both exit code 0. An attempted local rerun of the ETL suite was not executed because automatic approval review could not complete after a usage limit was reached. That review failure was not a determination that the action was unsafe. No PostgreSQL success is inferred from either skipped run.

### Eight PostgreSQL Skips and Verification Limits

The existing skip gates cover these eight tests:

| Module / class | Test |
|---|---|
| `test_sources_postgres.py::TestPostgresSource` | `test_valid_query_yields_batches_with_canonical_columns` |
| Same class | `test_batching_respects_batch_size` |
| Same class | `test_connection_lifecycle_engine_and_connection_cleaned_up` |
| Same class | `test_connection_failure_raises_source_connection_error` |
| Same class | `test_extract_without_context_manager_raises` |
| `test_sources_contract.py::TestCrossSourceContract` | `test_all_three_sources_produce_the_same_shape` |
| `test_transforms_alias.py::TestTransformIsSourceAgnostic` | `test_postgres_batches_yield_the_same_shape_and_keys_as_csv_and_excel` |
| `test_transforms_type_converter.py::TestIntegrationWithFixtures` | `test_postgres_converter_matches_csv_fixture_and_preserves_batches` |

`_postgres_available()` attempts `SELECT 1` and catches every connection exception as unavailable. Tests read process variable `TEST_SOURCE_DATABASE_URL`; absent that variable, their fallback uses localhost:5432, while the established CI source-test configuration uses localhost:5433. They do not use Django's application `SOURCE_DATABASE_URL`. Two source error/lifecycle tests are also skipped because the gate is applied to their entire class.

The skip count alone does not establish stopped containers, authentication failure, or sandbox denial in the owner's run. Its precise connection failure and current database availability were not independently probed during this resumed audit. All eight gates concern existing source/alias/type-conversion coverage; none skips a new BusinessRules test. Direct PostgreSQL -> BusinessRules integration remains NOT VERIFIED. CSV/Excel and typed-batch evidence is sufficient for owner review of this source-independent substep, without claiming PostgreSQL or full-pipeline completion.

If the existing source database and fixture are available, a focused rerun of the eight tests is justified to close the environment coverage gap. From the repository root, with the existing CI-equivalent `TEST_SOURCE_DATABASE_URL` already supplied to the process for localhost:5433, the minimal selection is:

```powershell
$env:PGCONNECT_TIMEOUT = '3'
.\dataxaienv\Scripts\python.exe -m pytest `
  apps/etl/tests/test_sources_postgres.py `
  apps/etl/tests/test_sources_contract.py `
  apps/etl/tests/test_transforms_alias.py `
  apps/etl/tests/test_transforms_type_converter.py `
  -k 'TestPostgresSource or test_all_three_sources_produce_the_same_shape or test_postgres' `
  -q -rN --tb=short
$testExitCode = $LASTEXITCODE
Write-Output "Exit code: $testExitCode"
```

This proposed command was not executed here. `-rN` avoids printing skip reasons that embed the configured connection URL. Review passed/skipped counts as well as exit code: eight skips can still produce exit code 0. No credential, database-content, Docker, CI, or `.env` changes are authorized by this proposal. The separate previously recorded application `SOURCE_DATABASE_URL` authentication risk remains open.

### Remaining Gates

- Formal owner acceptance of cancellation enrichment is pending.
- Unknown staged markers still require an explicit downstream policy before loading into non-nullable `OrderLine.is_cancellation`; this substep does not load records or substitute `False`.
- Explicit date/timezone normalization policy, design, and implementation remain pending. TypeConverter date behavior is unchanged.
- The million-row UCI enrichment checkpoint was not run and requires separate owner authorization. Historical 4.3.2 UCI verification does not verify the new enrichment.
- This resumed pass updates only `docs/PROJECT_STATE.md` and `docs/PROJECT_ROADMAP.md`, preserving historical checkpoints and existing working-tree files. The Excel tracker is unchanged. Nothing is staged, committed, or pushed; no later milestone is authorized.

## Dates and Business Rules Implementation - 2026-10-20: Volume 4.3.3

This checkpoint supersedes the preceding pending-date gate without rewriting its
historical evidence. The owner explicitly authorized DT-001 through DT-007 and,
in the resumed-task instruction, confirmed that BR-001 through BR-004 cancellation
enrichment has already been formally owner accepted. The date implementation and
the complete Volume 4.3.3 are **not formally owner accepted** by this record.

### Baseline and preserved work

- Branch `main`, HEAD `5aa0bb8` (`fix(ci): defer incompatible BTYD dependency`),
  following accepted type-conversion commit `86ab08a`; unchanged throughout.
- Initial tracked modifications: transform exports, this state document, and the
  roadmap. Existing untracked files: `business_rules.py`, its 47-test module, and
  `DataXAi_4.3.3_Code_Review.txt`.
- Existing cancellation implementation/tests and review text were preserved;
  their SHA-256 hashes remained unchanged. Accepted alias mapper, converter,
  source implementations, Transform protocol, settings, dependencies, migrations,
  credentials, and Excel tracker were not modified.
- The older AGENTS/Copilot gate says 4.3.3 needs explicit owner authorization.
  The current request supplies that authorization; it does not authorize 4.4.

### Implementation and contract

Status: **IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED** for this
transformation scope. See [DATE_NORMALIZATION.md](DATE_NORMALIZATION.md) for the
complete supported grammar, interfaces, profile policy, and limitations.

New public interface:

```python
DateNormalizer(profile: SourceDateProfile | None = None)
DateNormalizer.apply(batch: TransformedBatch) -> DateInterpretationResult
```

The result exposes safe typed/enriched records, unresolved original alias-mapped
records, positional path membership, structured issues, original date evidence,
timezone status/provenance, source profile, and verifiable row accounting.
`DateEvidence.iso_value()` supplies deterministic ISO serialization.

| Contract | Implementation and evidence |
| --- | --- |
| DT-001 | Immutable source profile; bounded automatic recognition; ambiguous slash dates require explicit date-order provenance. No country, filename, locale, or Django-timezone inference; no learned cross-batch convention. |
| DT-002 | Explicit offsets and trusted IANA source zones yield UTC-aware instants; unknown source zones retain naive clocks with `TIMEZONE_UNKNOWN`. Exact Karachi/offset/day-boundary tests. |
| DT-003 | Strict year-first/ISO, slash DMY/MDY, native Python/pandas/NumPy and Excel datetime input; 1–9 fractional digits. Explicit date-only, conflict, range, and unsupported-format handling. |
| DT-004 | Missing/invalid/ambiguous/unsupported dates and DST folds/gaps retain rows and issues. Invalid configuration/schema is atomic. Existing non-date conversion errors remain atomic on both paths. |
| DT-005 | Original date, local clock, UTC instant, status/origin, shared profile provenance, source, batch, positional identity, and original index label remain accessible. Duplicate-index tests use positions, not labels. |
| DT-006 | Disjoint safe/unresolved paths exactly cover input positions, with preserved metadata/order/indexes. Private naive UTC-clock bridge prevents offset reinterpretation; converter behavior remains unchanged. |
| DT-007 | Typed frozen profile/evidence/issue/result contracts; explicit `check_accounting`; missing dates generate `MISSING_DATE` and never enter the safe path. |
| BR-001–BR-004 | Existing component reused after conversion for eligible safe rows; unchanged strict uppercase-C/unknown-marker/collision/typed-input behavior. All 47 existing BusinessRules tests pass. |

The final safe `invoice_date` column deliberately uses object dtype containing
typed Timestamp scalars, supporting both UTC-aware and timezone-unknown rows.
The private converter bridge is never returned as the final date-aware batch.
Unresolved rows retain original fields and receive no implied repair or load
readiness. Negative quantities/prices, missing identifiers, and duplicates are
not cleaned. Extra columns are carried around the converter's field selection.

During development, a regression exposed a native aware datetime constructed
inside a DST gap; preserving its supplied wall clock before pandas conversion
fixed controlled issue classification. Exact minimum nanosecond text needed
full-precision construction rather than truncation to microseconds first.
Neither fix changes an accepted module. A new synthetic integration assertion
was corrected to the sources' established zero-based batch numbering.

### Verification attribution and PostgreSQL skip investigation

Historical owner-provided resumed-task evidence: 146 focused tests passed,
one skipped, 5.52 seconds, exit 0; Ruff/Black/isort and Git whitespace checks
passed (Black reported seven files unchanged). This is attributed to the owner,
not presented as an agent execution or a substitute for final-state verification.

The focused skipped test is
`test_transforms_dates.py::test_postgres_date_pipeline_matches_csv_without_guessing_zone`.
It uses the existing `requires_postgres` gate from `test_sources_postgres.py`.
That gate performs `SELECT 1`, catches connection exceptions, and skips on failure.
Its default URL points at localhost:5432; the established CI source-test URL is
localhost:5433 and must be provided through `TEST_SOURCE_DATABASE_URL`.
The owner's exact connection exception is not recoverable from the skip count.

In this session, the sandbox probe of the correct source connection failed with
Windows socket denial 10013. The authorized execution outside that restriction
used the existing CI source-test configuration in process memory, without
printing secrets or changing `.env`, credentials, fixture data, or infrastructure.
All nine PostgreSQL-gated tests then passed, including date normalization and
cancellation enrichment. The application `SOURCE_DATABASE_URL` authentication
risk is separate and remains unresolved.

Final agent-executed checks against the completed Python implementation:

| Check | Actual result | Exit |
| --- | --- | --- |
| Focused date, date-verifier, BusinessRules, TypeConverter, and existing verifier regressions | 342 passed, 0 skipped; 21.44 s | 0 |
| Complete pytest suite | 437 passed, 0 skipped; 31.49 s | 0 |
| Focused PostgreSQL source/alias/converter/date integration | 9 passed, 291 deselected; 10.31 s | 0 |
| Ruff, repository Python files | All checks passed; 124 files in scope | 0 |
| Black check | 124 files would remain unchanged | 0 |
| isort check | Passed for the same 124 files | 0 |
| `git diff --check` | No whitespace errors after documentation reconciliation | 0 |

The dedicated PostgreSQL run preceded two additional synthetic CSV/Excel tests;
the subsequent focused and full runs include those tests and all PostgreSQL
gates. The final new date suite contains 100 tests and its verifier suite nine.
The full application suite uses the existing SQLite test settings; PostgreSQL
verification specifically concerns the external source integration.

An initial PostgreSQL command used an incorrect alias-test filename and exited 4
without running tests; the corrected command passed. Preliminary sandbox runs
had PostgreSQL skips; these are not counted as passes. No skips remain in the
final configured focused/full runs.

Executed pytest arguments (using `dataxaienv\Scripts\python.exe -m pytest`):

```powershell
# Existing CI TEST_SOURCE_DATABASE_URL supplied to this process; PGCONNECT_TIMEOUT=3.
# Source credentials were read from the existing CI configuration, never printed.
.\dataxaienv\Scripts\python.exe -m pytest `
  apps/etl/tests/test_transforms_dates.py `
  apps/etl/tests/test_verify_dates_real_data.py `
  apps/etl/tests/test_transforms_business_rules.py `
  apps/etl/tests/test_transforms_type_converter.py `
  apps/etl/tests/test_verify_type_converter_real_data.py `
  -q -rN -o addopts='' --basetemp=.pytest_cache/dt433-focused-verified

.\dataxaienv\Scripts\python.exe -m pytest `
  apps/etl/tests/test_sources_postgres.py `
  apps/etl/tests/test_sources_contract.py `
  apps/etl/tests/test_transforms_alias.py `
  apps/etl/tests/test_transforms_type_converter.py `
  apps/etl/tests/test_transforms_dates.py `
  -k 'postgres or all_three_sources' -q -rN -o addopts='' `
  --basetemp=.pytest_cache/dt433-postgres

.\dataxaienv\Scripts\python.exe -m pytest -q -rN --tb=short `
  --basetemp=.pytest_cache/dt433-full
```

Commands ran through a Python subprocess wrapper that supplied the existing
CI test URL and redacted it from captured output. Each return code was captured
and printed. `-rN` prevents the existing skip reason from printing a URL.
Quality checks used the unique Python paths returned by
`git ls-files --cached --others --exclude-standard -- '*.py'`, excluding
`/migrations/` per project configuration:
`python -m ruff check <paths>`, `python -m black --check --workers 1 <paths>`,
and `python -m isort --check-only <paths>`. The installed ignored environment
was not scanned or changed.

### Full UCI Retail II transformation verification

Status: **UCI VERIFIED**, transformation-only, using the available ignored
`data/online_retail_II.xlsx` (45,622,278 bytes), with no source timezone profile.
The earlier scan's terminal session became unavailable during interruption;
its last captured progress was batch 7, and no final result/exit code was
available. A read-only process check confirmed it was no longer running.
That incomplete checkpoint was rerun once with retained output; it is not
counted as a successful prior scan.

Executed:

```powershell
.\dataxaienv\Scripts\python.exe scripts/verify_dates_real_data.py |
  Tee-Object -FilePath .pytest_cache/dt433-uci-resumed.log
$verificationExitCode = $LASTEXITCODE
"UCI verification exit code: $verificationExitCode" |
  Tee-Object -FilePath .pytest_cache/dt433-uci-resumed.log -Append
exit $verificationExitCode
```

Actual completed output: `PASS: accounting and preservation verified`;
**process exit code 0**, elapsed **167.513 seconds**.

| Measurement | Observed count |
| --- | ---: |
| Extracted rows | 1,067,371 |
| Input/output batches | 22 / 22 |
| Safe-date rows | 1,067,371 |
| Unresolved-date rows | 0 |
| Date issues, all categories | 0 |
| UTC-normalized timestamps | 0 |
| Timezone-unknown naive timestamps | 1,067,371 |
| Cancellation True | 19,494 |
| Cancellation False | 1,047,877 |
| Cancellation unknown | 0 |
| Negative quantities preserved | 22,950 |
| Negative prices preserved | 5 |
| Missing customer identifiers preserved | 243,007 |
| Missing invoice identifiers | 0 |
| Missing descriptions preserved | 4,382 |
| Conversion/verification errors | 0 |

The verifier checked per-batch input immutability, exact positional partition,
metadata/index preservation, original date evidence, output timestamp/status
consistency, independent strict-prefix cancellation markers, and preservation
counts. Default expected row/batch accounting passed. It retained only bounded
batches, not the full workbook as a DataFrame. The real workbook contained no
unresolved dates in this run; synthetic tests establish the unresolved path.

The verifier did not enable `--trace-memory`: its JSON correctly reports no
Python-traced allocation peak and no internally measured process RSS. A separate
read-only Windows process-counter sample late in the run observed the actual
Python worker at **267,411,456 bytes working set** (about 255 MiB), with
**300,220,416 bytes peak working set up to that sample** (about 286 MiB).
This is an OS working-set observation, not a Python allocation measurement or
a claimed final-run peak. The small virtual-environment launcher was separate.
The output uses ASCII PASS/FAIL and passed a strict Windows cp1252 regression
without requiring `PYTHONIOENCODING`.

### Final scope, limitations, and next action

Files added for date work:

- `apps/etl/transforms/date_contract.py`: immutable configuration, issues,
  evidence, statuses, positional lineage, and result/accounting contract.
- `apps/etl/transforms/date_normalizer.py`: controlled parsing/localization,
  two-path partition, private converter bridge, and existing BusinessRules reuse.
- `apps/etl/tests/test_transforms_dates.py`: 100 focused date/integration cases.
- `apps/etl/tests/test_verify_dates_real_data.py`: nine verifier regressions,
  including failure exits, corruption detection, and Windows-compatible output.
- `scripts/verify_dates_real_data.py`: bounded transformation-only verification.
- `docs/DATE_NORMALIZATION.md`: public contract and source-boundary limitations.

Existing files updated: `apps/etl/transforms/__init__.py` for additive exports,
`docs/PROJECT_STATE.md` for preserved historical and new execution evidence, and
`docs/PROJECT_ROADMAP.md` for the current gate. Existing cancellation files and
the owner's review text remain untouched and untracked, as initially found.
Verification logs and pytest artifacts are confined to ignored `.pytest_cache`.

No unresolved blocking defect was found in the approved transformation scope.
Technical implementation is ready for owner acceptance review, with these
explicit limits:

- Source timezone remains unknown for UCI; safe interpretation is not warehouse
  readiness. Loading unknown timezones/nullable cancellation markers needs its
  own approved policy. No Volume 4.4 work was performed.
- Native midnight datetimes cannot reveal whether an upstream Excel reader
  discarded date-only cell metadata. This adapter never invents midnight from
  date-only values it actually receives; source precision evidence may need a
  future source-contract extension if that distinction is required.
- Positional lineage is stable within the extraction's source and batch, not
  a persistent cross-run identifier. No database persistence was added.
- IANA timezone interpretation depends on installed timezone data; profiles
  require source evidence rather than assumptions. No dependency was changed.
- Frozen result contracts contain mutable DataFrames, matching existing batch
  architecture; consumers must preserve them or recheck accounting.
- Application `SOURCE_DATABASE_URL` authentication remains a separate open risk.
  Successful source-test PostgreSQL runs do not resolve that configuration.

BR-001 through BR-004 are owner accepted as confirmed in the current instruction.
DT-001 through DT-007 are implemented and verified as recorded above; formal
acceptance of the date work and entire Volume 4.3.3 remains pending owner review.
No staging, commit, push, deployment, Excel-tracker edit, or later milestone is
authorized or performed. Next action: owner review and acceptance decision.


## Formal Owner Acceptance - 2026-10-21: Volume 4.3.3

The project owner formally accepted **Volume 4.3.3 — Dates and Business Rules**
on **2026-10-21**, covering **DT-001 through DT-007** and **BR-001 through BR-004**.
Status: **IMPLEMENTED, LOCALLY VERIFIED, and FORMALLY OWNER ACCEPTED**.
Implementation commit: **`6df1e1b`** (`feat(etl): implement dates and business rules (4.3.3)`),
on branch **`feat/etl-4.3.3`**. The commit and branch were inspected during this
reconciliation; no merge or push is implied by this record.

This is a record of the owner's completed acceptance, not another acceptance
review. It supersedes the current gates expressed by earlier pending-acceptance
statements. All previous checkpoints remain unchanged as historical evidence.

### Previously Recorded Verification Evidence

The preserved 2026-10-20 implementation checkpoint records:

- Focused transformation/verifier regressions: **342 passed, 0 skipped**, exit 0.
- Full pytest suite: **437 passed, 0 skipped**, exit 0.
- Dedicated PostgreSQL integration: **9 passed**, exit 0.
- Ruff, Black, and isort: passed across **124 repository Python files**, exit 0.
- Full UCI Retail II transformation verification: **1,067,371 rows across 22
  batches**, all on the safe-date path; **0 unresolved rows, 0 date issues,
  0 conversion/verification errors**, exit **0**, elapsed **167.513 seconds**.
- UCI timezone status: **1,067,371 timezone-unknown naive timestamps**, **0 UTC
  normalized**; no source timezone was invented. Cancellation counts: **19,494
  true**, **1,047,877 false**, **0 unknown**. The checkpoint retains the detailed
  preservation counts and memory-measurement limitations.

These are existing execution results, not fresh verification performed for this
acceptance record. No tests, quality-tool suites, or UCI dataset scan were rerun.
This documentation-only reconciliation uses `git diff --check` for whitespace
verification and does not change implementation or tests.

### Remaining Boundaries

Acceptance completes the approved Dates and Business Rules milestone, not the
full ETL pipeline. Unknown source timezones and nullable cancellation markers
still need an explicitly approved downstream loading policy. Previously recorded
source-precision and lineage limitations remain applicable. The separate
application `SOURCE_DATABASE_URL` authentication risk remains open; successful
source-test PostgreSQL verification does not resolve it.

Volume 4.4 and all later milestones remain closed until explicit owner
authorization. This reconciliation updates only `docs/PROJECT_STATE.md`,
`docs/PROJECT_ROADMAP.md`, `AGENTS.md`, and `.github/copilot-instructions.md`.
It does not stage, commit, push, switch branches, merge, or edit the Excel tracker.


## Source PostgreSQL Configuration Stabilization - 2026-10-22

Authorized configuration maintenance after accepted Volume 4.3.3; no Volume 4.4
loading or accepted transformation logic was changed. Baseline was clean on
`feat/etl-4.3.3`, HEAD `9cb8184` (formal acceptance documentation).

The recurring skip cause was the test helper's independent port-5432 fallback,
which bypassed application source configuration. The local application source
URL also used Docker addressing and a password inconsistent with the running
source role. Healthy containers alone did not validate these client settings.

`config/source_database.py` now builds a SQLAlchemy URL from source-only component
settings, encoding password special characters. A nonempty explicit source URL
remains authoritative. Tests use a decouple-resolved explicit test URL or the
configured application source URL, never the application database fallback.
Invalid explicit test URLs fail with a sanitized message; operational connection
failures still skip with a credential-free reason. Probe engines are disposed
and connections have a three-second timeout.

The ignored local `.env` received only six source keys: host, port, database,
user, the verified existing password, and an empty URL override. Unrelated values
were preserved. No password rotation was performed. Compose now requires that
same password explicitly, and sets source_db:5432 for web/worker/beat, overriding
Windows source addressing. Local defaults use 127.0.0.1:5433. See
[SOURCE_DATABASE_CONFIGURATION.md](SOURCE_DATABASE_CONFIGURATION.md) for
precedence, examples, and operational limits.

### Actual verification

Verification child processes removed inherited SOURCE_* and
TEST_SOURCE_DATABASE_URL overrides without changing the owner's shell state.
Database probes and integration tests ran outside the socket-restricted sandbox.

| Check | Result | Exit |
| --- | --- | --- |
| Windows application database connection | SELECT 1 succeeded | 0 |
| Windows configured source connection | public.raw_transactions: 18 rows | 0 |
| Compose syntax/resolved settings | JSON parsed privately; all three clients match source host/port/password | 0 |
| Docker-network source connection | TCP via source_db:5432, authenticated psql query returned 18 rows | 0 |
| Configuration regressions | 11 passed; 0.85 s | 0 |
| All PostgreSQL integration gates | 9 passed, 293 deselected; 13.33 s; no skips | 0 |
| Full regression, explicit config.settings.test | 448 passed, no skips; 29.03 s | 0 |
| manage.py check | No issues, 0 silenced | 0 |
| Ruff / Black / isort | Five changed Python files passed | 0 |

Test commands used the installed `dataxaienv` Python:

```powershell
python -m pytest apps/etl/tests/test_source_configuration.py -q -o addopts='' --basetemp=.pytest_cache/source-config
python -m pytest apps/etl/tests/test_sources_postgres.py apps/etl/tests/test_sources_contract.py apps/etl/tests/test_transforms_alias.py apps/etl/tests/test_transforms_type_converter.py apps/etl/tests/test_transforms_dates.py -k 'postgres or all_three_sources' -q -rN -o addopts='' --basetemp=.pytest_cache/source-config-pg
python -m pytest --ds=config.settings.test -q -rN --tb=short --basetemp=.pytest_cache/source-config-regression
python manage.py check
```

The first full run also passed 448 tests (45.29 s), but inherited development
settings; it is distinguished from the final explicitly configured test run.
An initial Docker probe failed because Windows text-mode stdin supplied CRLF to
its password reader; binary stdin corrected the probe, without changing any
credential. No test failed or remained skipped in the final verification.

Only db and source_db were running. Docker DNS/authentication and resolved client
configuration were verified, but application container startup is NOT VERIFIED.
No web/worker/beat service was started or recreated; web startup includes migrations.
Existing container environments do not automatically refresh after configuration
changes. No source data was reseeded, altered, or removed, and no application
migration command, role alteration, volume reset, or destructive Docker command
was issued. Pytest manages its own test database independently.

The earlier Windows application-source authentication risk is resolved for the
verified local configuration. Historical risk statements above remain evidence
of earlier checkpoints. Compose now requires an explicit password for new setups;
changing it does not rotate credentials in an existing volume. The UCI source
timezone/loading-policy gates remain unrelated and unchanged.

Secret-bearing resolved Compose output was captured privately; the resolved
source URL was absent from added repository content, and `.env` remains ignored
and untracked. No source password is added to tracked code or documentation.
No stage, commit, push, merge, or branch switch was performed. Owner review of
this configuration-maintenance change remains pending.


## Shared Password Syntax Compatibility Correction - 2026-10-22

Final scoped correction to the uncommitted source-configuration stabilization.
Branch and HEAD remain `feat/etl-4.3.3` / `9cb8184`. Existing stabilization changes
were preserved. The real `.env`, source credentials, runtime configuration helper,
Compose service definitions, and accepted ETL logic were not changed in this pass.

Actual python-decouple and Docker Compose 5.5.1 parser comparisons using synthetic
credentials confirmed that Compose-style escaped apostrophes are decoded by
Compose but retained with their backslash by python-decouple. Double-quoted
escapes and unquoted interpolation/comments also differ. A trailing backslash
before a closing single quote causes a Compose parse error.

The documented shared-file representation is now a single-line, single-quoted
literal without apostrophes or a trailing backslash, and without trailing comments.
Verified matching cases include double quotes, dollar signs and literal variable
expressions, hash signs, leading/interior/trailing spaces, ordinary internal
backslashes, doubled literal backslashes, and URL-special characters. No escaping
or password rewriting is added. SQLAlchemy URL.create remains unchanged.

For values outside that shared-file subset, documentation specifies an exact raw
SOURCE_POSTGRES_PASSWORD process override for both Python and Compose, with a
credential-prompt example that avoids a literal password in shell history. Tests
verify apostrophes, combined quotes/dollar/hash/spaces, and trailing backslashes
through that alternative. Multiline/NUL values are outside the verified contract.

Files edited in this corrective pass: `.env.example`,
`docs/SOURCE_DATABASE_CONFIGURATION.md`,
`apps/etl/tests/test_source_configuration.py`, and this append-only state record.
Fifteen parser/override regression cases were added to the existing eleven.
Compose comparisons use temporary synthetic files and `config --environment`;
no service is started and no real credentials are read by those tests. Rendered
Compose JSON escapes dollar signs, so it is not used to compare raw password values.

Actual verification with the installed dataxaienv Python:

```powershell
python -m pytest apps/etl/tests/test_source_configuration.py --ds=config.settings.test -q -o addopts='' --basetemp=.pytest_cache/password-compat
python -m pytest apps/etl/tests/test_sources_postgres.py apps/etl/tests/test_sources_contract.py apps/etl/tests/test_transforms_alias.py apps/etl/tests/test_transforms_type_converter.py apps/etl/tests/test_transforms_dates.py --ds=config.settings.test -k 'postgres or all_three_sources' -q -rN -o addopts='' --basetemp=.pytest_cache/password-pg
python manage.py check --settings=config.settings.dev
python -m ruff check apps/etl/tests/test_source_configuration.py
python -m black --check apps/etl/tests/test_source_configuration.py
python -m isort --check-only apps/etl/tests/test_source_configuration.py
```

- Configuration regressions: **26 passed, zero skipped**, 7.41 s, exit 0.
- PostgreSQL integration: **9 passed, zero skipped**, 293 deselected, 13.66 s, exit 0.
- Django check: no issues, zero silenced, exit 0.
- Ruff, Black and isort: passed, exit 0; Git whitespace check passed.
- Database verification child processes cleared inherited source/test-URL
  overrides, leaving the owner's shell unchanged. Synthetic parser tests isolate
  their source/Compose environment and deliberately exercise override precedence.

No runtime configuration behavior changed, so the complete suite was not repeated.
The preceding 448-pass full-suite result remains historical evidence, not a new
execution. Compose CLI-dependent parser tests skip if Docker CLI is absent; none
skipped here. Application-container startup remains unverified as previously
recorded. No password rotation, database reset, source fixture changes, stage,
commit, push, merge, or branch switch was performed. The full stabilization
change is ready for owner review; acceptance of this maintenance remains pending.


## SourceBatch Serialization Contract (SER-v1) - Formal Owner Acceptance Record, 2026-10-24

### Owner Decision and Repository Baseline

The project owner explicitly confirms formal acceptance of **Volume 4.4.1** after
reviewing its implementation, verification evidence, and documented limitations.
This is an owner decision, separate from automated test success. **2026-10-24 is
this record's date**, not an inferred date for the earlier acceptance decision;
that exact earlier date was not supplied.

Status: **IMPLEMENTED, TESTED, LOCALLY VERIFIED according to the recorded evidence,
and FORMALLY OWNER ACCEPTED** within the bounded SER-v1 scope.

Live inspection for this documentation reconciliation found a clean working tree
on `feat/etl-4.4.1-serialization`, HEAD **`ab4567a`**. That implementation commit
contains `apps/etl/serialization.py`, `apps/etl/tests/test_serialization.py`, and
the additive `SerializationError` in `apps/etl/exceptions.py`.
[PR #3](https://github.com/MianArslan09/DataXAi/pull/3) is open according to the
owner's current instruction; no merge is claimed. Configuration PR #2 is already
merged into main, corroborated by ancestor merge commit `c8943b0` in local history.

### Accepted Public Contract and Fidelity

The public API uses the existing `etl.sources.contract.SourceBatch`:

```python
encode_source_batch(batch: SourceBatch) -> dict
decode_source_batch(payload: dict) -> SourceBatch
fingerprint_source_batch(batch: SourceBatch) -> str
```

The wire format is `dataxai.source-batch`, integer version `1`, using ordinary
JSON-compatible primitives and explicit scalar tags. It preserves the representation
available at the SourceBatch boundary, not original CSV/Excel file bytes.

- Positional records retain zero-based row positions, row order/count, index labels,
  duplicate rows and duplicate string column labels. All eight canonical source
  columns must be present; additional supported columns are permitted.
- Supported dtypes, axis names (None or strings), RangeIndex start/stop/step,
  supported single-level Index/DatetimeIndex labels, and the duplicate-label flag
  are retained. Runtime scalar types in object columns remain distinct from dtype
  metadata. Empty batches and duplicate indexes are covered.
- Exact Python strings, booleans, integers and binary64 floats; supported NumPy
  booleans, signed/unsigned 8/16/32/64-bit integers (including intc/uintc) and
  binary16/32/64 floats; Decimal sign/digits/exponent; None, pd.NA, pd.NaT and
  supported floating NaNs are retained. Tests cover signed zero, NaN payloads,
  signaling NaNs, Decimal scale/special values, and nullable Float64 visible NaN
  versus masked NA.
- Python date/datetime, pandas Timestamp at s/ms/us/ns resolution, and NumPy
  datetime64 at Y/M/W/D/h/m/s/ms/us/ns with multiplier 1 are supported where faithfully
  reconstructable. Naive/aware semantics, supported precision, offset/timezone
  identity and fold are preserved; no timezone is inferred for naive values.
- Supported frame dtypes are object, native-endian NumPy Boolean/integer/floating
  types above, datetime64[s/ms/us/ns] including supported timezone dtypes, and
  nullable pandas Int64/Float64/boolean/string[python].
- source_name, batch_number and extracted_at are reconstructed without mutating
  caller input. Structural, scalar and dtype compatibility checks reject malformed,
  unsupported or noncanonical payloads through SerializationError. Encoding also
  reconstructs once to reject representations this runtime cannot preserve.
- SHA-256 hashes canonical UTF-8 JSON with sorted keys, compact separators,
  ensure_ascii=False and allow_nan=False. Typed content, schema, supported index
  structure and source_name participate; batch_number and extracted_at are excluded.
  The fingerprint does not replace logical ingestion/batch identity.

### Recorded Verification Evidence (Not Rerun for This Record)

The owner supplied the following local and GitHub evidence for acceptance:

| Evidence | Recorded result |
| --- | --- |
| Local focused serialization tests | 237 passed |
| Local Ruff | Passed |
| Local Black check | Passed on the three changed Python files |
| Local isort | Passed |
| Local staged whitespace check | Passed |
| GitHub Actions Run #17, ID 40003492128 | Succeeded: lint, 700 tests passed, 99% reported coverage, Docker build |

[GitHub Actions Run #17](https://github.com/MianArslan09/DataXAi/actions/runs/40003492128)
is referenced as owner-provided execution evidence; its logs were not independently
fetched during this reconciliation. The 99% figure is reported aggregate coverage,
not proof of complete serializer-path coverage. A successful Docker build is not
application-container runtime or end-to-end pipeline verification.

The earlier implementation-session report in this conversation separately recorded
237 focused tests, 675 ETL tests and 700 full-suite tests passed, each with zero
failures/skips and exit 0. Its dedicated PostgreSQL serializer check recorded
1 passed, 236 deselected, zero skipped, exit 0. CSV, Excel and actual PostgreSQL
fixture round-trips each retained all 18 records. These are historical local
execution results, not new executions or a fresh database-health claim.

### Limitations and Remaining Gates

SER-v1 is a bounded SourceBatch serialization boundary. It does not implement
PostgreSQL staging, warehouse loading/publication, transformation, validation,
healing, orchestration, retries, worker recovery, or end-to-end pipeline execution.
The full **Volume 4.4 Load Layer remains incomplete**.

Unsupported representations include arbitrary/custom Python objects and subclasses,
nested objects, custom tzinfo, longdouble, complex/timedelta/period/categorical and
other unlisted dtypes/extensions (including nullable Int32), MultiIndex, non-string
columns, nonnative-endian column arrays, nonempty DataFrame attrs and DatetimeIndex
frequency metadata. There is no arbitrary Python/pandas object-serialization promise.
IANA reconstruction requires compatible installed timezone rules. A receiver that
collapses a distinct NumPy platform type/alias rejects it instead of silently
coercing it. Cross-platform interchange beyond the reported tests is not verified.
The reconstruction check adds batch-bounded CPU/memory overhead; no full-million-row
SER-v1 performance or end-to-end ingestion benchmark is claimed.

Unknown source timezones and nullable cancellation markers still require an
approved downstream loading policy. Earlier configuration-risk statements remain
historical: the 2026-10-22 checkpoint resolved the authentication risk for the
verified local configuration, and configuration PR #2 is merged. That does not
establish application-container startup or a new connectivity check today.

This checkpoint supersedes prior pending acceptance of 4.4.1 and blanket statements
that all Volume 4.4 work is closed **only for the accepted 4.4.1 scope**. All prior
checkpoints, including their pending-acceptance and configuration-maintenance
statements, are retained as historical evidence. **Volume 4.4.2 and all later
subphases/milestones remain closed until explicit owner authorization.**

This reconciliation changes only PROJECT_STATE.md, PROJECT_ROADMAP.md, AGENTS.md
and .github/copilot-instructions.md. Verification is limited to documentation/Git
review and git diff --check; no application tests, quality suites, database actions
or dataset scans are rerun. No staging, commit, push, merge, branch switch, code/test
change or Excel tracker edit is performed. Await the owner's next instruction.

## Volume 4.4.2 — Staging Schema: Formal Owner Acceptance, 2026-10-27

<!-- DATA X AI CHECKPOINT 2026-10-27 V4.4.2 OWNER ACCEPTED -->

**Owner decision:** The project owner explicitly accepted the current Volume 4.4.2 implementation on 2026-10-27 and requested documentation reconciliation using `DataXAi_4.4.2_Docs_PR_4.4.3_Design_Handoff.zip`. This is FORMALLY OWNER ACCEPTED schema work. Acceptance is an owner decision, separate from execution evidence, and does not imply deployment, merge, a functional staging loader or completion of Volume 4.

**Live Git snapshot at this documentation update:** Branch `feat/etl-4.4.2-staging-schema`, HEAD `c39da8d`; `apps/etl/models.py` modified and the migration and two staging test modules untracked, with nothing staged. The existing untracked `dataxai-4.4.2-final-review.zip` is preserved. HEAD is the earlier documentation baseline, not a 4.4.2 implementation commit. The owner intends to create a PR and merge after reviewing these updates; no 4.4.2 commit, PR, CI result or merge is claimed here.

### Accepted Implementation and Storage Contract

Status: **IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED according to the prior execution evidence below, and FORMALLY OWNER ACCEPTED.**

- Five models in `apps/etl/models.py`: `StagingIngestion`, `StagingBatch`, `StagingRecord`, `TransformationAttempt`, and `TransformationRecordResult`. Existing `PipelineRun` behavior is preserved.
- Reversible migration `apps/etl/migrations/0002_staging_schema.py`; focused tests in `apps/etl/tests/test_staging_models.py` and `apps/etl/tests/test_staging_constraints.py`.
- Unique constraints on `(ingestion, batch_number)`, `(batch, row_position)`, `(batch, attempt_key)` and `(attempt, staged_record)`. PostgreSQL composite foreign keys enforce that each result's attempt and staged record belong to its batch, backed by unique `(id, batch_id)` pairs. State, nonnegative count/position, hash, bounded metadata and storage-shape checks protect the schema; no lifecycle service is implemented.
- Authoritative SER-v1 headers, original positional record objects and source names use reversible escaped JSON text instead of JSONB. Python-facing values remain dictionaries or strings. Source names are stored as JSON string literals. Supported embedded `U+0000` in source values, metadata, column/index labels and axis names survives reconstruction without changing the SER-v1 fingerprint.
- PostgreSQL checks JSON syntax and top-level shape without conversion to JSONB. The storage reader rejects ambiguous duplicate JSON keys. Complete SER-v1 semantic validation remains with the accepted decoder after reconstruction; the accepted serializer, extractors and transformations were not modified.

### Prior Verification Evidence — Not Rerun for Documentation

The preceding implementation session executed the following checks against the corrected storage implementation. These are recorded prior results, not new executions on 2026-10-27:

| Check | Recorded result | Exit code |
| --- | --- | --- |
| Focused staging tests | 110 passed; zero failures/skips; 18.70 s | 0 |
| Full project suite, run once after correction | 810 passed; zero failures/skips; 57.76 s | 0 |
| Django system check with `config.settings.test` | No issues | 0 |
| Migration-drift check | No changes detected | 0 |
| Ruff, Black and isort on the four scoped Python files | Passed after correcting one migration help-text line wrap | 0 |
| Git whitespace check | Passed | 0 |

Genuine PostgreSQL tests covered NUL round trips, exact reconstruction and fingerprints, malformed stored payload rejection, uniqueness and composite batch integrity, and migration reversal/reapplication in a newly created disposable test database. A `PipelineRun` sentinel survived reversal. Existing application/source databases were not migrated. The supplied handoff additionally reports an independent source-only review finding no blocking defect; that statement is attributed to the handoff and is not a second database test execution.

### Boundaries and Next Gate

Operational and derived JSON fields retain JSONB character restrictions. JSON-path lookups are unavailable on the escaped text fields. Full SER-v1 header/record consistency, fingerprint verification and cross-record accounting require the future persistence service; Django `full_clean()` is not automatically called by bulk inserts. No loader, idempotent persistence/retry service, transformation execution/finalization, worker recovery, Celery orchestration, PipelineRun integration, validation, healing, quarantine or warehouse publication is implemented by 4.4.2. Real-UCI staging throughput and end-to-end loading are NOT VERIFIED. Volume 4.4 and the full ETL pipeline remain incomplete; unknown timezone and nullable cancellation loading policies remain outstanding.

The supplied 4.4.3 handoff proposes raw staging persistence design: explicit ingestion identity, atomic per-batch writes, positional/count reconciliation, bounded bulk insertion, and idempotency scoped to ingestion plus batch number. It is reference material for the next owner-directed discussion. This documentation request does not start that design task or authorize 4.4.3 implementation; later milestones require explicit owner authorization and review of their scoped contracts.

The handoff reports PR #3 as merged; remote merge status was not independently checked during this update. Earlier PR-open statements remain historical snapshots. This acceptance checkpoint supersedes earlier blanket statements that 4.4.2 is closed or pending, solely for the accepted 4.4.2 scope. All earlier checkpoints remain intact.

This reconciliation changes only the four project instruction/state/roadmap documents. No tests, migrations, dataset scans, Git staging/commit/push/PR/merge operations, implementation edits or Excel tracker changes were performed for this documentation task.

## Volume 4.4.3 — Atomic Raw Staging Persistence: Formal Owner Acceptance, 2026-10-30

<!-- DATA X AI CHECKPOINT 2026-10-30 V4.4.3 OWNER ACCEPTED -->

**Owner decision:** The project owner FORMALLY ACCEPTED Volume 4.4.3 on 2026-10-30, including final hardening and the limitations below. Status: **IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED according to recorded evidence, and FORMALLY OWNER ACCEPTED.** Acceptance is an explicit owner decision, separate from automated verification and independent source review.

**Git snapshot:** Branch `feat/etl-4.4.3-raw-staging`, HEAD `f61fc7f`. Local Git history verifies that Volume 4.4.2 was merged through PR #4 on 2026-10-27 at `f61fc7f`. The 4.4.3 changes remain uncommitted: modified `apps/etl/exceptions.py`, untracked `apps/etl/staging.py` and `apps/etl/tests/test_staging_persistence.py`. No 4.4.3 commit, push, PR, CI success or merge is claimed.

### Accepted Implementation

- New `etl.staging.stage_source_batch()` service, three scoped exceptions extending the established ETL exception hierarchy, and PostgreSQL persistence regression tests.
- Stable logical identity `(ingestion_id, batch_number)` and contiguous zero-based batch numbering. Source-content fingerprints verify content; they do not replace identity.
- Atomic batch-header and record persistence on the application PostgreSQL connection, parent-ingestion locking through Django/PostgreSQL transactions, and bounded bulk inserts of at most 1,000 records per operation.
- Idempotent retries return verified existing batches; conflicting retries are rejected without mutation. Replay checks stored metadata, record positions, counts, complete reconstructed SER-v1 content and fingerprints. Original committed headers and extraction timestamps are retained rather than overwritten by retries.
- Legitimate duplicate source transactions, supported Unicode, `U+0000`, Decimal values and original source metadata are preserved.
- Accepted 4.4.1 serialization, 4.4.2 models/migrations, extractors and transformations are unchanged.

### Recorded Verification and Review Provenance

The following are **Codex-reported execution evidence from the implementation and hardening sessions**, not fresh test executions on the acceptance date or during this documentation update.

| Phase / check | Recorded evidence |
| --- | --- |
| Initial focused PostgreSQL persistence tests | 21 passed |
| Existing staging regression tests | 110 passed |
| Initial complete project suite | 831 passed; zero failures/skips; exit 0 |
| Initial Django system and migration-drift checks | Passed |
| Initial Ruff, Black, isort and whitespace checks | Passed |
| Initial PostgreSQL transaction/concurrency checks | Concurrent submissions and injected rollback behavior verified in the supplied execution report |
| Final hardening PostgreSQL persistence tests | 23 passed; zero failures/skips; 12.58 seconds; exit 0 |
| Final hardening Ruff, Black, isort and whitespace checks | Passed; exit 0 |
| Final hardening AST comparison | Reported unchanged production service logic and existing tests |

The two final tests verify rollback of a successful nested service call when the outer transaction fails, and distinct logical batches for identical content under different valid sequential batch numbers. **The complete 831-test suite was not rerun after hardening** and remains prior verification evidence.

Independent source review was completed before the two final hardening tests. No independent execution or source review of those final tests is claimed. Implementation completion, executed tests, reported local/PostgreSQL verification, independent source review and the owner's 2026-10-30 acceptance are separate facts. Historical October 27 evidence is not the formal acceptance date.

### Accepted Limitations and Next Gate

1. An identical retry must reuse the original ingestion UUID and batch number.
2. Identical content under a different valid batch number is a distinct logical batch. Fingerprints must not suppress legitimate duplicate data.
3. PostgreSQL re-extraction without stable ordering and a consistent source snapshot may change batch grouping. The persistence service rejects conflicting retries; it cannot guarantee deterministic cross-session re-extraction. `PostgresSource` ordering is unchanged.
4. A surrounding Django transaction controls ultimate durability. A successful nested service call is atomic but does not independently commit; an outer rollback removes its persisted effects.
5. Reliable cross-session checkpoint recovery and upstream replay orchestration remain future responsibilities.
6. Transformation-attempt execution, healing, quarantine, ingestion finalization, PipelineRun integration, warehouse publication and downstream exactly-once persisted effects are not implemented by 4.4.3.
7. No million-row staging throughput benchmark or complete end-to-end ETL verification is claimed.

These are accepted scope boundaries, not unresolved 4.4.3 defects. Volume 4.4 and the full ETL pipeline remain incomplete. Unknown source timezones and nullable cancellation markers still require approved downstream loading policies.

This checkpoint supersedes earlier statements that 4.4.3 was unauthorized or only proposed; those statements remain unchanged as historical records. Accepted 4.4.1 and 4.4.2 statuses are preserved. **Volume 4.4.4 is only the next proposed design gate; it is not implemented or automatically authorized.** Explicit owner authorization is required before that or any later milestone begins.

This reconciliation edits only the four authorized Markdown documents. No application tests, database actions or dataset scans were rerun. Implementation, tests, configuration, migrations, archives and the Excel tracker were not modified. Git integration remains for the owner; no staging, commit, push, PR or merge was performed.

## Volume 4.4.4 — SourceBatch Reconstruction and Replay: FORMALLY OWNER ACCEPTED — 2026-10-31

<!-- DATA X AI CHECKPOINT 2026-10-31 V4.4.4 OWNER ACCEPTED -->

**Owner decision:** The project owner formally accepted Volume 4.4.4 on October 31, 2026, following implementation, reported PostgreSQL verification and independent source review with no identified blocking defects. Status: **IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED according to recorded evidence, INDEPENDENTLY REVIEWED, and FORMALLY OWNER ACCEPTED.** Implementation, test execution, verification provenance, independent review and owner acceptance are distinct facts.

**Git snapshot:** Branch `feat/etl-4.4.4-reconstruction`, HEAD `52da230`. The three implementation/test changes remain uncommitted: modified `apps/etl/exceptions.py`, untracked `apps/etl/staging_reader.py` and `apps/etl/tests/test_staging_reader.py`. No 4.4.4 commit, push, PR, merge or GitHub CI verification is claimed. Local Git history confirms accepted 4.4.1 merged through PR #3 at `af24048` on 2026-10-24, accepted 4.4.2 through PR #4 at `f61fc7f` on 2026-10-27, and accepted 4.4.3 through PR #5 at `52da230` on 2026-10-30.

### Accepted Reconstruction Contract

- `apps/etl/staging_reader.py` provides the Python service function `load_source_batch(*, ingestion_id: UUID, batch_number: int) -> SourceBatch`. It is not a DRF HTTP endpoint; no API route was added.
- The service requires the application PostgreSQL database, validates UUID/nonnegative integer identity (rejecting Boolean batch numbers), and looks up exactly `(ingestion_id, batch_number)`. OPEN, COMPLETE and ABORTED ingestions can be read.
- Stored header metadata is checked against relational source name, batch number, row count and serializer version; embedded header records are rejected. Ordered database records and encoded positions must be contiguous from zero, with exact row counts. The complete SER-v1 payload is reconstructed through the accepted decoder and its content fingerprint verified before return.
- Supported DataFrame values, dtypes, indexes, duplicate records, Decimal scale, timestamps, Unicode, `U+0000` and original source metadata are preserved. Repeated reads return fresh equivalent batches without transforming, normalizing, deduplicating or repairing data.
- PostgreSQL retrieval uses iterator chunks of 1,000 rows. Read-only behavior was checked: no INSERT, UPDATE, DELETE or row-level write locks.
- `StagingBatchNotFoundError` was added to the established ETL exception hierarchy for missing batches. Invalid identity or corrupted/inconsistent storage raises `StagingIntegrityError`; anticipated stored-field/serialization errors are translated without exposing raw source values. Unexpected database/programming failures propagate.
- Focused tests were added in `apps/etl/tests/test_staging_reader.py`. The accepted 4.4.3 writer, SER-v1 serializer, staging schema and migrations remain unchanged.

### Recorded Verification and Independent Review

The following results are **Codex-reported local execution evidence from the implementation session**, not fresh executions during this documentation reconciliation:

| Check | Recorded result | Exit code |
| --- | --- | --- |
| New PostgreSQL reader tests | 29 passed; 9.71 seconds | 0 |
| Existing persistence regressions | 23 passed; 7.96 seconds | 0 |
| Existing schema regressions | 110 passed; 13.19 seconds | 0 |
| Full project suite, run once | 862 passed; 66.73 seconds | 0 |
| Failures/skips/deselections in the successful test runs | 0 | — |
| Django system check | Passed; no issues | 0 |
| Migration-drift check | Passed; no changes detected | 0 |
| Ruff, Black, isort and whitespace checks | Passed | 0 |

The initial sandboxed reader attempt encountered 29 PostgreSQL setup errors (exit 1); the subsequent run outside the sandbox passed. The sandboxed Black worker stalled and was interrupted; its subsequent run outside the sandbox passed. Neither unsuccessful attempt is represented as successful verification or silently skipped coverage. PostgreSQL-required test configuration prevented required staging checks from silently skipping; tests used the existing disposable-database infrastructure.

Independent source review of the submitted implementation identified no blocking defects, as reported by the owner. Tests were not independently rerun during that review. The independent review and the owner's acceptance are separate from the Codex-reported test results. No pytest, Django, database, dataset or quality-suite execution was repeated for this documentation-only task; verification here is limited to documentation/Git review, whitespace and preservation checks.

### Accepted Architectural Limitations and Next Gate

1. Reconstruction materializes one complete SourceBatch in memory. Bounded database retrieval is not a constant-memory reconstruction guarantee or entire-ingestion streaming.
2. Read consistency assumes committed staging records remain immutable under the accepted writer contract; out-of-band concurrent edits are outside that guarantee.
3. SER-v1 content fingerprints exclude `extracted_at` and batch number. Valid timestamp-only modifications are not cryptographically detected. Batch number is checked separately against relational identity; this milestone does not change the hashing contract.
4. This is a Python service, not an HTTP API endpoint.
5. No upstream source reconnection, automatic retry orchestration, Celery scheduling, ingestion finalization, healing, quarantine, warehouse publication or downstream transformation execution was added.
6. Complete end-to-end ETL and real-dataset reconstruction throughput were not verified as part of 4.4.4.

These are accepted limitations, not newly discovered implementation defects. Full Volume 4.4 and end-to-end ETL remain incomplete; unknown source timezones and nullable cancellation markers still require approved downstream loading policies.

This checkpoint supersedes historical statements that 4.4.4 was only proposed or unauthorized. Earlier checkpoints remain unchanged. Volumes 4.4.1, 4.4.2 and 4.4.3 remain formally accepted and merged. **Volume 4.4.5 is the next architecture/design gate: not implemented, not tested and not formally accepted.** Explicit owner authorization is required before beginning it or later milestones.

Only the four authorized Markdown documents were edited for this reconciliation. Implementation files, tests, configuration, migrations and Excel workbooks were not modified. The expected `dataxai-4.4.4-review.zip` was absent at inspection and was not created, removed or changed. No staging, commit, push, PR, merge or branch switch was performed; Git integration remains a separate owner-directed task.

## 2026-11-02 — Volume 4.4.5: Implementation and Verification Completed; Owner Acceptance Pending

<!-- DATA X AI CHECKPOINT 2026-11-02 V4.4.5 REVIEWED PENDING ACCEPTANCE -->

**IMPLEMENTED — TESTED — LOCALLY VERIFIED — POSTGRES VERIFIED — INDEPENDENTLY REVIEWED — OWNER ACCEPTANCE PENDING.**

The owner authorized implementation and this documentation reconciliation, but explicit formal acceptance of Volume 4.4.5 has not been recorded. Verification and independent review do not constitute acceptance. This checkpoint supersedes historical statements that 4.4.5 was proposed, unauthorized or not implemented; those records, including the 4.4.4 acceptance checkpoint, remain unchanged.

### Implementation and approved storage decision

`apps/etl/transformation_attempts.py` exposes keyword-only Python services `register_attempt()`, `start_attempt()`, `complete_attempt()` and `fail_attempt()`. These reuse the existing `TransformationAttempt`, `TransformationRecordResult`, `StagingBatch` and `StagingRecord` models and the application PostgreSQL connection, never the upstream source connection. No models or migrations were added.

Logical attempt identity is `(batch_id, attempt_key)`, using a genuine UUID key and an existing ingestion-scoped staged batch. A bounded, validated `SourceDateProfile` and transformation version define configuration identity. Configuration schema `interpretation-config-v1` is hashed using SHA-256 over UTF-8 JSON with sorted keys, compact separators, `ensure_ascii=False` and `allow_nan=False`. Stored configuration and hash are revalidated on reuse. Identical registrations reuse the attempt; conflicts cannot overwrite it. Registration handles the named unique-constraint race inside a savepoint.

Lifecycle transitions are REGISTERED to RUNNING to SUCCEEDED, or REGISTERED/RUNNING to FAILED. Repeated starts preserve timestamps; terminal states are protected. Reserved claim fields are preserved without implementing a leasing protocol. Failure recording accepts controlled bounded diagnostics and never fabricates per-row interpretation outcomes.

The owner approved **Option 2 — Outcome-and-Evidence-Only Persistence**. Each result links the batch, attempt and exact original StagingRecord, with SAFE or UNRESOLVED outcome and bounded `date-outcome-v1` evidence: timezone status, controlled timezone origin and issue code. `result_payload` remains **SQL NULL**, including on replay verification. No full transformed DataFrames, raw values, arbitrary reasons or second transformed-value serializer are persisted. SAFE means successful interpretation under the selected contract, not business validation, healing or warehouse readiness.

Completion consumes an already computed `DateInterpretationResult`, rechecks accounting, source metadata, profile, exact index representation and positional coverage, and resolves original staged-record IDs by zero-based row position rather than duplicate-capable index labels. It verifies the raw staged batch through the accepted reader. One PostgreSQL atomic transaction and an attempt-level row lock protect bounded inserts of at most 1,000 results per group, ledger verification and final status/count updates. Staged count equals safe plus unresolved count equals persisted result count. Identical completion retries verify the actual committed ledger without writes; conflicting/corrupt ledgers are rejected. Original staging records remain unchanged.

### Post-review hardening

- **A — Exact index representation:** pandas equality could accept Decimal scale and signed-zero changes and reject a supported valid DatetimeIndex representation. The service now reuses accepted SER-v1 index/scalar encodings. Regression coverage includes Decimal scale, positive/negative zero, RangeIndex, object, nullable, datetime, duplicate-label and supported integer indexes. Source-row labels follow the accepted DateNormalizer index-iteration convention.
- **B — Genuine first-registration race:** independent PostgreSQL connections both observe an absent attempt before competing to insert. Identical requests share one committed identity; conflicting configurations cannot overwrite the winner. Production registration logic required no change.
- **C — SQL NULL versus JSONB null:** explicit database nullness verification rejects JSONB literal `null`, which Django can also expose as Python `None`. This preserves Option 2's SQL NULL requirement.

### Recorded verification and review provenance

These are owner-provided/Codex-reported local execution results from implementation and hardening, **not tests freshly executed during documentation maintenance**. The first row is owner-executed evidence; subsequent rows are Codex-reported execution evidence.

| Verification stage | Result | Duration | Exit |
| --- | --- | --- | --- |
| Initial owner-executed focused tests | 79 passed | 15.46 seconds | Successful |
| New hardening regressions before corrections | 10 failed, 9 passed, 79 deselected | 10.65 seconds | 1 |
| New regressions after corrections | 19 passed, 79 deselected | 9.88 seconds | 0 |
| Final focused attempt module | 98 passed | 19.98 seconds | 0 |
| Related staging/transformation regressions | 483 passed | 30.31 seconds | 0 |
| Final complete project suite | 960 passed | 82.84 seconds | 0 |

Successful final runs had zero failures and zero skips. Final PostgreSQL-required runs used `DATAXAI_REQUIRE_STAGING_POSTGRES=1` and `PGCONNECT_TIMEOUT=3` with the established disposable database fixtures. Django system check, migration-drift check, Ruff, Black, isort and Git whitespace checks passed (reported exit 0). The complete suite ran once after stabilization.

An earlier environment-blocked run reported **372 passed, 2 skipped and 109 setup errors** while Docker and the existing database containers were stopped. After restoring the existing Docker/PostgreSQL environment without configuration or volume changes, related regressions and the full suite passed. This setup failure remains part of the execution history and is not classified as a confirmed application regression or successful PostgreSQL verification.

The owner reports that independent source review of the final submitted implementation identified no acceptance-blocking defects within the approved scope. This was source inspection, not independent PostgreSQL test execution. No additional implementation or infrastructure was recommended for 4.4.5. Review, execution evidence and formal owner acceptance remain separate decisions.

### Architectural boundaries and next permitted action

1. The service validates submitted interpretation structure, provenance and accounting; it does not independently rerun the transformation engine or prove semantic correctness.
2. `DateInterpretationResult` carries no ingestion UUID. Exact execution-to-ingestion binding remains a later orchestration responsibility; persisted record IDs are resolved from the selected attempt's batch.
3. Full transformed values are not durably materialized by this milestone.
4. One batch may be materialized in memory; constant-memory operation is not claimed.
5. An outer Django transaction controls ultimate commit durability.
6. Exact index checks reuse private SER-v1 helpers and need compatibility coverage if the serializer evolves.
7. No Celery orchestration, automatic recovery, quarantine, healing, anomaly detection, warehouse publication or HTTP API was implemented.
8. Full Volume 4.4 and end-to-end ETL remain incomplete. These are approved scope boundaries, not missing 4.4.5 implementation.

**Live Git snapshot:** `feat/etl-4.4.5-attempt-persistence`, HEAD `fe7209e11918b45d47713fcbdf23fc9d0da262ee`, the accepted 4.4.4 PR #6 merge baseline. Volume 4.4.4 was owner accepted on 2026-10-31. Before this reconciliation, `apps/etl/exceptions.py` was modified; the service, its test module and `dataxai-4.4.5-final-review.zip` were untracked. This documentation task additionally modifies only the four authorized milestone/agent Markdown files. Implementation and documentation remain uncommitted; no 4.4.5 push, PR, merge or CI success is verified.

**Next permitted action:** owner acceptance review and an explicit acceptance decision. Git integration will be handled separately under owner instruction. Volume 4.4.6 and later work remain closed until explicit authorization. This reconciliation does not confer acceptance or permission to advance. No tests were rerun for this documentation-only task.

## 2026-11-04 — Volume 4.4.6: Formal Owner Acceptance

<!-- DATA X AI CHECKPOINT 2026-11-04 V4.4.6 OWNER ACCEPTED -->

**FORMALLY OWNER ACCEPTED — 2026-11-04.** The owner explicitly accepted Volume 4.4.6 after implementation, PostgreSQL verification, configuration-integrity hardening and independent source review with no acceptance-blocking defects. Status: IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED according to recorded execution evidence, and FORMALLY OWNER ACCEPTED. Source review is distinct from independent test execution; no independent test rerun is claimed.

Volume 4.4.5 was formally accepted and merged through PR #7 (`cb20b6a`). This checkpoint supersedes earlier pending-acceptance and closed-gate statements for 4.4.5/4.4.6; those historical entries remain unchanged.

The accepted 4.4.6 scope comprises PostgreSQL claim acquisition, renewal, expired-claim recovery, ownership-generation fencing and safe completion/failure integration. Shared `attempt_config.py` validates configuration integrity on the locked attempt before claims change. Existing persistence and source-lineage guarantees are preserved. No new database models, migrations, Redis locks, Celery orchestration or warehouse loading were introduced.

**Earlier Codex-reported execution evidence:** 159 focused tests, 483 related regressions and 1,021 full-suite tests passed, with zero failures/skips in final runs. Django system, migration-drift, Ruff, Black, isort and whitespace checks passed. These are prior implementation/hardening results, not fresh executions during this documentation update. Owner acceptance is a separate explicit decision.

**Accepted limitations:** recovery is explicitly invoked; legacy unclaimed RUNNING attempts are not automatically recovered; fencing protects cooperating service writers; exactly-once computation is not guaranteed. Full Volume 4.4 and end-to-end ETL remain incomplete.

**Git and next gate:** current branch is `feat/etl-4.4.6-recovery-fencing`; 4.4.6 Git integration remains pending. No 4.4.6 PR or merge completion is claimed. Git/PR integration will be handled separately by the owner. Volume 4.4.7 remains a future gated milestone requiring explicit authorization. This task edits only the four milestone/agent documents and runs no application tests or code-quality suites.

## 2026-11-05 — Volume 4.4.7: Real UCI/PostgreSQL Loading & Performance Verification — Formal Owner Acceptance

<!-- DATA X AI CHECKPOINT 2026-11-05 V4.4.7 OWNER ACCEPTED -->

**FORMALLY OWNER ACCEPTED — 2026-11-05.** The owner explicitly accepted Volume 4.4.7 after completed implementation and owner-executed verification. Status: IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED and UCI VERIFIED for the scoped verification harness; technical verification PASSED. Formal acceptance is an owner decision, separate from test evidence and Git integration. This checkpoint supersedes earlier statements that 4.4.7 was a future/unimplemented gate, without changing historical records or accepting other milestones.

### Accepted scope and evidence provenance

`scripts/verify_staging_real_data.py` exercises the accepted sequential flow: `ExcelSource -> stage_source_batch -> load_source_batch -> AliasMapper -> DateNormalizer(SourceDateProfile()) -> register_attempt -> claim_attempt -> complete_attempt`, followed by PostgreSQL reconciliation. Transformation uses reconstructed persisted batches, including their original metadata. Stable ingestion/batch and attempt identities support verified retries; fresh extraction timestamps do not invalidate matching content. No source timezone is inferred. The runner requires explicit write authorization and matching expected database name/host/port, rejects normal application/source database targets, and does not provision, migrate, clean or finalize ingestions. It reports stage timings and replaces sanitized JSON reports atomically.

`apps/etl/tests/test_verify_staging_real_data.py` covers fixture accounting, replay, interruption/resume, claim states, target guards, mixed SAFE/UNRESOLVED interpretation, corruption and sanitized failures. Accepted SER-v1, raw staging, positional lineage, recovery, idempotency and claim-fencing contracts remain unchanged. This is verification of raw staging and interpretation-outcome persistence, not clean warehouse publication or a new production orchestration layer.

All execution results below are **OWNER-EXECUTED evidence supplied for this acceptance**. During this documentation task, the implementation/tests and these existing local JSON reports were inspected read-only; matching report fields corroborate the supplied benchmark results:

- `staging-447-fixture-d3fb5aff-6e90-4861-96f0-5dbde289dc80.json`
- `staging-447-pilot-c47fca48-c723-41ee-8aa7-373c23ded68e.json`
- `staging-447-full-c47fca48-c723-41ee-8aa7-373c23ded68e.json`

These files remain local evidence, not proposed source-control additions. Tests, database queries, migrations and benchmarks were **not rerun** during documentation maintenance. The final exit code and separate PostgreSQL reconciliation below are owner-reported execution evidence, not fresh executions or fields independently established by reading JSON.

### Owner-executed quality and isolated-database verification

| Check | Reported result |
| --- | --- |
| Full project regression | 1,044 passed |
| Focused PostgreSQL tests | 23 passed |
| Ruff, Black, isort | Passed |
| Django system check | 0 issues |
| Migration drift | None detected |
| Benchmark database preparation | Existing ETL migrations applied successfully |

The separately provisioned PostgreSQL database was `dataxai_benchmark_447` at `127.0.0.1:5432`, distinct from the application and upstream source databases. No database credentials are recorded here.

### Fixture, pilot and full benchmark

The real input was **UCI Online Retail II**, both original workbook sheets, with configured batch size **50,000**, transformation version `uci-dates-v1` and the default unconfigured `SourceDateProfile` (no inferred date order or timezone).

- Source file SHA-256: `bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980`.
- Real-data ingestion UUID: `c47fca48-c723-41ee-8aa7-373c23ded68e`.

| Measurement | Small fixture | Real-data pilot | Full dataset, resume execution |
| --- | --- | --- | --- |
| Status | PASSED | PILOT_PASSED | PASSED |
| Verified batches | 2 | 1 | 22/22 |
| Source rows | 18 | 50,000 | 1,067,371 |
| Staged rows | 18 | 50,000 | 1,067,371 |
| Reconstructed rows | 18 | 50,000 | 1,067,371 |
| Persisted outcome rows | 18 | 50,000 | 1,067,371 |
| SAFE date outcomes | 18 | 50,000 | 1,067,371 |
| UNRESOLVED date outcomes | 0 | 0 | 0 |
| Complete configured dataset verified | true (fixture only) | false | true |
| Elapsed seconds | Not used as a performance baseline | 1,910.0201 | 6,025.6266 |
| Python-traced peak bytes | Not used as a performance baseline | 630,185,357; tracing enabled | NOT MEASURED |
| Whole-database size delta, bytes | Not used as a performance baseline | 47,693,824 | 970,440,704 |

The pilot's PostgreSQL attempt SUCCEEDED. The full run verified/reused batch 0 and its successful attempt; batches 1–21 and their attempts were new. The owner independently reconciled PostgreSQL totals of **22 staged batches, 1,067,371 staged records and 1,067,371 outcome rows**. The final runner exit code was **0**. Every full-report batch is VERIFIED, with no date issues; all 1,067,371 dates have `TIMEZONE_UNKNOWN`, not falsely assigned UTC.

**Interpretation of performance:** 6,025.6266 seconds measures the **resume execution**, including verification of already persisted batch 0. It is not a clean, fresh-ingestion time for the entire dataset. `1,067,371 / 6,025.6266` is approximately **177.14 reconciled rows/second**, using the runner's reported overall elapsed time, including file hashing and verification; it is not pure insertion throughput. The traced pilot and untraced resume execution are different measurement conditions and do not establish an optimization speedup.

**Interpretation of SAFE:** successful date interpretation under the current contract does not establish complete business-rule validation, cleanliness, repair or warehouse readiness. Unknown timezone is compatible with SAFE; downstream loading policies remain separate. Report totals describe fully reconciled batches, and a failed/incomplete execution can already have committed raw records; database-backed resume remains authoritative.

### Accepted limitations and proposed investigation

Processing remains performance-intensive: staging, reconstruction, integrity verification and outcome persistence have significant overhead. Batch **9** recorded approximately **369.1 seconds** for source verification (`369.0686684` in the report); its root cause is **unconfirmed**. Resume may rescan the workbook. One batch may occupy multiple in-memory representations; constant-memory operation is not claimed.

The full run measured neither Python-traced peak memory nor actual peak process RSS. The pilot's traced allocation peak is not process RSS. Database growth is a whole-database measurement, including other storage activity, not exact per-table or per-ingestion storage. No full automated healing, quarantine, anomaly detection, analytics/warehouse publication, API orchestration or complete production ETL workflow was added. Full Volume 4.4 and end-to-end ETL remain incomplete.

A post-acceptance investigation of stage overhead and the batch-9 anomaly is **PROPOSED**, not implemented or authorized optimization work. Any later proposal must preserve accepted SER-v1, raw staging, lineage, recovery, idempotency and fencing guarantees and obtain separate owner authorization.

### Git status and next permitted activity

At reconciliation, branch `feat/etl-4.4.7-staging-verification` is at `358677f` (the Volume 4.4.6 PR #8 merge). The two 4.4.7 Python files remain untracked, alongside existing review ZIPs and benchmark JSON/log evidence. **Volume 4.4.7 Git integration is pending / NOT YET CONFIRMED**; no implementation commit, push, PR, GitHub CI result or merge is claimed. This supersedes the earlier 4.4.6-integration-pending statement only as current status; the dated historical record is retained.

Next activity is controlled documentation review and separately owner-directed Git/PR integration. Benchmark databases, datasets, JSON reports, logs and ZIPs are not source-control additions. No later milestone or optimization implementation is authorized. This task changes only milestone Markdown and the two brief agent-gate reconciliations; source code, tests, infrastructure, evidence and the Excel tracker remain untouched.

## 2026-11-08 — Performance optimization Gates 1–5 closed and owner accepted

**Detailed technical evidence:** [Performance Gates 1-5 closure and acceptance record](performance/GATES_1_5_CLOSURE_2026-11-08.md).

This checkpoint supersedes the November 5 development gate. Local Git history verifies Volume 4.4.7 is **GIT INTEGRATED** through PR #9 at `44c3d60`, following implementation `712c355` and acceptance documentation `828c11d`. The owner accepted 4.4.7 on November 5. Its UCI/PostgreSQL resume run reconciled 1,067,371 rows across 22 batches in 6,025.63 seconds, including reuse of batch zero. Fresh full-dataset throughput and the cause of the batch 9 timing outlier remain unverified.

### Gate evidence and provenance

All five performance gates are **IMPLEMENTED, TESTED, LOCALLY VERIFIED and OWNER ACCEPTED**. Implementation descriptions below reflect the live code. Test results are historical local execution reports supplied by the owner or recorded by Codex. Formal acceptance comes from the owner. No execution was repeated for this documentation checkpoint.

| Gate | Implemented scope | Recorded verification |
|---|---|---|
| 1 | Added opt-in bounded metrics and allowlisted call counting to the staging verifier. Stage and SQL timings overlap; calls mode adds diagnostic overhead. | Owner reported 36 focused PostgreSQL and 1,057 full-suite passes. Smoke evidence established separate fresh and replay workloads. |
| 2 | The raw writer captures one validated SER-v1 payload and fingerprints that same snapshot before staging. | Focused serializer, persistence and profiler checks; 1,060 full-suite passes. The 48-run paired comparison recorded median elapsed reductions of 11.37%–18.54%. Owner accepted November 7. |
| 3 | Reader and writer replay digest the stored payload only after strict decoding and whole-payload reconstruction equality. Completion still retrieves staging independently. | Owner reported 342 focused, 269 integration and 1,074 full-suite passes. Core encodes/decodes fell from 12/7 to 8/5 fresh and 15/9 to 9/6 on replay. The 48-run Gate 2 comparison recorded median reductions of 16.51%–27.09%. |
| 4 | Database-free probes measured construction, storage conversion, index selection and fingerprint costs. At the scalar check, equal exact dictionaries with exclusively built-in string keys and values can match directly. Every other case executes the canonical JSON comparison. | 32 profiler and 1,125 full-suite passes reported. JSON calls per 5k fingerprint fell from 170,007 to 100,007. Across 48 PostgreSQL runs, reductions from version medians were 9.52%, 11.24%, 4.23% and 19.20% for 1k fresh/replay and 5k fresh/replay respectively. Owner accepted the 5k fresh exception: median paired saving 0.472 s, below 1.810 s. |
| 5 | Reused the same guard after pandas dtype construction in `_decode()`. Each cell is regenerated and checked; an unproven match falls back to canonical JSON in the original operand order. | Codex reported 313 focused passes with three PostgreSQL cases deselected. Owner reported 632 PostgreSQL integration passes (111.43 s), 1,148 full-suite passes (402.36 s), and successful Ruff, Black, isort and whitespace checks. The pinned 5k fingerprint used 30,007 JSON calls and retained the accepted digest. **Formally owner accepted November 8.** |

### Gate 5 paired PostgreSQL results and qualifications

The database-free Gate 5 comparison produced 24 child reports. The PostgreSQL comparison produced 48. Read-only inspection of the saved PostgreSQL reports confirmed that each bounded pilot reconciled source, staged, reconstructed and outcome rows. Trial zero was excluded; all 20 measured pairs favored Gate 5. The percentage compares independent version medians. The paired saving is the median of five within-pair differences.

| Rows and mode | Gate 4 median (s) | Gate 5 median (s) | Reduction from medians | Median paired saving (s) |
|---|---:|---:|---:|---:|
| 1,000 fresh | 4.068 | 3.492 | 14.14% | 0.395 |
| 1,000 replay | 3.757 | 3.140 | 16.42% | 0.432 |
| 5,000 fresh | 16.726 | 13.254 | 20.76% | 1.645 |
| 5,000 replay | 14.845 | 12.516 | 15.69% | 2.374 |

- **5k fresh:** 1.645 s exceeded Gate 5’s proposed 0.936 s threshold but fell below the older 1.810 s historical variability reference. The owner explicitly accepted this qualification.
- **5k replay: proposed threshold NOT MET; separate owner acknowledgment PENDING.** The observed 2.374 s exceeded the older 1.339 s reference but fell below Gate 5’s proposed 3.166 s threshold. The November 8 acceptance stands. The fresh qualification does not grant a replay waiver.

CPU medians decreased in all four workloads. SQL counts matched within each workload (43 and 51 fresh at 1k and 5k respectively, 27 on replay). Peak working-set medians increased slightly on replay and decreased on fresh runs. SQL wrapper time excludes parts of fetching and commit. These are five-pair local comparisons on bounded workbook batches; full-scale optimized throughput, unresolved-heavy workloads and production contention remain **NOT VERIFIED**.

The local evidence archive contains the comparisons under `Gate2/gate2-20261107T044002Z-b2689756`, `Gate3/gate3-20261108T040239Z-9ea5ab2d`, `Gate4/gate4-20261108T072658Z-f2e8714c`, `Gate5/gate5-20261108T155055Z-ecfbaee4` and `Gate5/gate5-pg-20261108T163258Z-175c9b96`. Gate 1 evidence is attributed to prior execution reports and its preserved patch. The Gate 5 PostgreSQL paired and summary CSV checksums match the supplied closure report.

### Contracts, integration and next action

SER-v1 preserves supported scalar, dtype, axis and row representations. Its content digest excludes batch number and extraction time; ingestion UUID and batch number identify a logical batch. Atomic staging, verified idempotent replay, independent persisted reads, positional lineage, rollback, explicitly invoked recovery and claim-generation fencing remain in force. SAFE denotes successful date interpretation. Validation, anomaly detection, healing, quarantine and analytics remain separate responsibilities; Volume 4.4 and the full ETL workflow remain incomplete.

At reconciliation, Gates 1–5 remain **Git integration PENDING** on `codex/etl-bounded-profiling` at `44c3d60`, with unstaged implementation changes and local evidence. No performance-series PR, CI result, merge or deployment is asserted. The ignored repository workbook `DataXAi Volume Tracker.xlsx` matches the owner’s dated reconciled copy byte for byte. Continue using the existing repository workbook as the tracking reference.

**Next action:** owner documentation review and separate acknowledgment of the replay-threshold deviation. Git/PR integration planning requires separate owner direction. Gate 6, Volume 4.5 and further optimization or benchmarking remain unauthorized.

## 2026-11-10 — Volume 4.5.2: Single-Batch PipelineRun Integration — Formal Owner Acceptance

<!-- DATAXAI CHECKPOINT 2026-11-10 V4.5.2 OWNER ACCEPTED -->

**Status:** IMPLEMENTED — TESTED — LOCALLY VERIFIED — POSTGRESQL VERIFIED — INDEPENDENTLY REVIEWED — FORMALLY OWNER ACCEPTED.

**Checkpoint date:** 2026-11-10. Formal acceptance was reported by the project owner; the original decision timestamp is not independently established by this checkpoint.

### Accepted implementation

Volume 4.5.2 integrates synchronous single-batch PipelineRun execution with existing staging, transformation attempts, result-ledger persistence and PostgreSQL claim-generation fencing.

The implementation introduces:

- `stage_and_run_batch()` for staging and executing a supplied batch.
- `run_staged_batch()` for executing or reconciling an existing staged batch.
- A nullable, protected one-to-one PipelineRun-to-TransformationAttempt relationship.
- Transactionally coordinated attempt completion and terminal PipelineRun projection.
- Controlled type-conversion failure handling and verified terminal replay.
- Integrity checks for staged row counts, positions, attempt state, ownership and managed-run accounting.
- Django Admin protection for attempt-managed runs.
- PostgreSQL regression coverage and migration-reversal verification.

`TransformationAttempt` remains the authoritative lifecycle and result-ledger record. `PipelineRun` provides the linked status and accounting projection.

### Owner-reported verification evidence

| Verification | Recorded result |
|---|---|
| Final full regression | 1,137 passed, 42 conditional skips, exit 0 |
| Historical Gate 2–4 compatibility | 42 passed in separate execution |
| Final hardening | 3 passed |
| Django system check | Passed |
| Migration drift | Passed |
| Ruff | Passed |
| Targeted Black | Passed |
| isort | Passed |
| Git whitespace checks | Passed |
| Independent architecture and code review | Passed; no reported acceptance blockers |

The 42 conditional skips in the full regression were not executed in that run. Their separate successful compatibility execution is recorded independently.

These are owner-reported local verification results, not GitHub Actions CI evidence.

### Integrity and architecture boundaries

Existing SER-v1 serialization, source metadata, positional lineage, independently persisted staging reconstruction, attempt identity, immutable source records, transactional result-ledger guarantees, idempotent replay, recovery and claim-generation fencing remain protected by the accepted implementation.

Historical PipelineRun records remain compatible because the new attempt relationship is nullable.

Migration reversal drops the association without deleting runs or attempts. Reapplying the migration does not automatically reconstruct those associations.

Successful date interpretation must not be confused with business validation, automated repair, quarantine or warehouse publication.

PipelineRun healing and quarantine counters remain zero within this milestone.

The synchronous coordinator may exceed its claim lease. Recovery is explicit; uncontrolled execution failures are not automatically converted into terminal failed records.

Volume 4.5.2 does not implement multi-batch iteration, source-completeness authority, ingestion-wide finalization, Celery orchestration, API execution, anomaly detection, automated healing, quarantine or warehouse publication.

### Git integration

Implementation branch: `feat/etl-4.5.2-pipeline-run`.

Baseline: PR #10 merge commit `d7ae559ea51681ab6f36cec3053ad20ee78b1896`.

Implementation scope: six reviewed Python files, including one migration and regression tests.

Git integration is pending at this acceptance checkpoint. No Volume 4.5.2 PR, GitHub Actions result or merge is asserted here.

Seven historical untracked evidence files remain excluded from version control.

### Milestone boundary

Volume 4.5.2 is formally owner-accepted.

Git integration and CI verification remain separate checkpoints.

This checkpoint supersedes earlier milestone-status statements while preserving their historical records.

Volume 4.5.3a and 4.5.3b require separate approved planning and milestone gates. No implementation of either phase is authorized by this integration record.

The full ETL pipeline and downstream DataXAi platform remain incomplete.

## 2026-11-10 — Volume 4.5.3a: Formal Owner Acceptance

<!-- DATAXAI CHECKPOINT 2026-11-10 V4.5.3A OWNER ACCEPTED -->

**Milestone:** Volume 4.5.3a — Sequential Multi-Batch Coordination and Staged-Range Continuation.

**Status:** IMPLEMENTED, LOCALLY VERIFIED, INDEPENDENTLY REVIEWED, FORMALLY OWNER ACCEPTED.

### Accepted implementation

Implementation commit: `a9be83e06da798e8bd02db13d1d68f6082c44bf1`.

The implementation introduces two Python files:

- `apps/etl/ingestion_runs.py`
- `apps/etl/tests/test_ingestion_runs.py`

The coordinator exposes `run_ingestion()` for sequential live-source traversal and `resume_staged_range()` for execution of an explicit inclusive range of existing staged batches.

An immutable `IngestionExecutionSummary` records execution identity, successful batches, successful rows, SAFE and UNRESOLVED row counts, controlled failed-run identity, and traversal exhaustion.

Individual batches delegate to the accepted Volume 4.5.2 `stage_and_run_batch()` and `run_staged_batch()` services.

The existing architecture remains responsible for SER-v1, staging integrity, source lineage, transformation attempts, transactional results, idempotent replay, and PostgreSQL claim-generation fencing.

### Verification evidence and provenance

| Verification | Result | Provenance |
|---|---|---|
| Full repository regression | 1,161 passed; 42 conditional skips; zero failures; exit 0; 175.30 seconds | Owner-reported local execution |
| Focused coordinator tests | 24 passed | Codex-reported local execution |
| Existing single-batch regression | 31 passed | Codex-reported local execution |
| Ruff, Black, isort | Passed | Implementation verification report |
| Git whitespace check | Passed | Implementation verification report |
| Independent architectural review | No acceptance-blocking finding reported | Owner-reported review |

These results were reported during milestone verification; they were not rerun by this documentation updater.

The 42 conditional skips were not executed in the final 4.5.3a full suite. They concern historical compatibility baselines separately verified during Volume 4.5.2.

### Accepted invariants and limitations

- Live extraction requires a fresh OPEN ingestion, a matching unopened supported source, and one designated producer.
- Batch identities and source identities must follow the established contracts.
- Earlier successfully committed batches survive later failures or interruptions.
- A returned FAILED run stops sequential processing.
- Unexpected conflicts, integrity errors, and source failures propagate rather than being silently treated as success.
- Staged-range replay operates only on previously staged batches and does not reopen or resume the upstream extraction source.
- The source-exhausted indicator describes the current traversal; it does not prove complete upstream source scope.
- Neither coordinator operation marks an ingestion COMPLETE or ABORTED or establishes authoritative final source counts.
- SAFE and UNRESOLVED row counts describe the current interpretation contract, not automated validation, healing, or quarantine.
- No new database migration, source-wide producer lock, warehouse publication, or asynchronous orchestration is introduced.

### Git integration checkpoint

Branch: `feat/etl-4.5.3a-multi-batch`.

Baseline: Volume 4.5.2 merge `8277ac028caf0689243abbf5810590190106d05b`.

Implementation commit: `a9be83e06da798e8bd02db13d1d68f6082c44bf1`.

Implementation Git commit is complete. Documentation commit, PR, remote CI, and merge are pending at this checkpoint.

Seven historical evidence artifacts remain excluded from version control.

Volume 4.5.3b — Evidence-Gated Ingestion Completion — remains a separately authorized milestone. This acceptance does not authorize its implementation or Volume 4.6.

## 2026-11-25 — Volume 4.5.3b: Evidence-Gated Ingestion Completion

**FORMALLY OWNER ACCEPTED on 2026-11-25 for the implemented, Windows/PostgreSQL/UCI-verified bound CSV/Excel completion scope, with the limitations documented below.** Git history places the technical commit `2c0df0c` on `feat/etl-4.5.3b-completion-proof`, directly after the accepted 4.5.3a PR #12 merge `75ef08d`. It contains eleven Python files and the operating guide. The index was empty at inspection. GitHub main verified at `beecd17edff377dfa19d113b772323e428d9fc26` includes frontend PR #13 (`1e739d1`). The feature branch is one commit ahead and three behind main. Its name was absent from remote heads and its implementation awaits integration.

### What COMPLETE certifies

`bind_file_ingestion()` binds the retained CSV/XLSX bytes, parser scope and configuration to the ingestion before extraction. `complete_bound_ingestion()` uses the ordered staged-batch manifest and reconciles source rows, staged positions and the selected execution's successful SAFE/UNRESOLVED ledger. Receipt sealing and the COMPLETE transition share one PostgreSQL transaction. Acknowledgment verifies the persisted receipt. Explicit recovery may reread the retained snapshot and verify previously committed batches.

SER-v1 identity, independent reconstruction, positional lineage, SQL NULL outcome payloads and claim-generation fencing remain in force. SAFE describes date interpretation. Business validation, anomaly detection, repair, quarantine resolution, clean warehouse publication, forecasting and CLV have separate delivery gates. PostgreSQL-source completion remains deferred.

### Recorded Windows verification

| Owner-executed check | Recorded result |
| --- | --- |
| Focused completion and snapshot tests | 93 passed, 1 skipped |
| ETL regression | 1,229 passed, 43 skipped |
| Full backend regression | 1,254 passed, 43 skipped |
| Django system and migration checks | Passed, no migration drift |
| Quality and parity | Ruff and Git whitespace checks passed. Black and isort passed on the 11 relevant Python files. All 12 implementation/archive SHA-256 comparisons matched at review. |

The broader suites include 42 conditional historical-checkout skips and the native directory-fsync test skipped on Windows. The first Black/isort invocation also scanned third-party virtual-environment files. The scoped runs supply the quality evidence. These are prior executions.

The owner verified the identity of the isolated `dataxai_completion_review` database, applied `etl.0004_ingestion_completion_proof` and verified Windows ACLs and application checks on `D:\DataXAi-Snapshots`. The sealed proof persisted across a Docker Desktop restart. Native Linux directory durability and production parser-account isolation remain unverified.

### Real UCI interruption, recovery and acknowledgment

The original `online_retail_II.xlsx` matched SHA-256 `bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980`. The external reports record natural traversal of both selected sheets. Year 2009-2010 contributed 525,461 rows in 11 batches and Year 2010-2011 contributed 541,910 in 11. The owner verified 1,067,371 source and staged rows across 22 batches, 1,067,371 SAFE outcomes, zero UNRESOLVED, PostgreSQL COMPLETE and the persisted sealed proof.

| Stage | Result | Elapsed |
| --- | --- | ---: |
| Interrupt after full traversal and before sealing | INTERRUPTED_AFTER_TRAVERSAL, exit 0 | 1,812.50 s |
| Recover from retained snapshot | VERIFIED, sealed, exit 0 | 3,130.46 s |
| Acknowledge persisted proof (retry) | VERIFIED, exit 0 | 1.97 s |

The first acknowledgment failed with `OperationalError` around the Docker restart. An independent PostgreSQL proof check then passed. Recovery and successful acknowledgment reports agree on receipt digest `eca1cf10e55d310893f10d3a9d794972a05f6c50172eb71a2f8691727826882f` and manifest digest `19184a1538e92dc7b2fac2b74cb677480b5e17df34d0b727bd64e64b8f5c1023`. The four saved stage/diagnostic reports were inspected for this reconciliation. The successful retry is archived outside Git at `D:\DataXAi-Benchmark-Evidence\completion-ack-retry-f1f9c35e-1428-4e85-898a-d32a24421661.json`. Exit codes and the database check are owner-reported.

### Frontend and next decision

PR #13 integrated React 19, TypeScript, Vite and frontend CI. Eight thesis views cover Admin, Manager and Seller. JWT login, identity, token refresh and health have historical live HTTP verification using isolated SQLite. Business workflows including processing, quarantine decisions, repairs and analytics use demonstration data and await scoped backend APIs.

The November 16 Stage 1 record preserves the initial formatting failure. Follow-up verification records its correction, successful type checking and production builds, and 29 passing Playwright tests. Historical screenshots and Stage 5 capture instructions exist. Complete Stage 5 capture and production deployment remain unverified.

Owner decision (2026-11-25): Volume 4.5.3b is FORMALLY ACCEPTED for bound CSV/Excel completion, recovery and persisted-receipt verification. Native Linux directory durability and production parser-account isolation remain NOT VERIFIED; PostgreSQL-source completion remains DEFERRED. These limitations are not represented as passed checks. Documentation commit and main integration remain pending. Volume 4.6 remains unauthorized.

## 2026-11-26 — Volume 4.6 Gate 1: Verification and authorized Git integration

<!-- DATAXAI CHECKPOINT 2026-11-26 V4.6 GATE1 STATE -->

**IMPLEMENTED — TESTED — LOCALLY VERIFIED** for the focused Gate 1 scope, based on the prior Codex execution evidence below. The owner reviewed the independent source assessment, which reported no blocking defects, and authorized Git integration including a merge commit only after all specified PR checks pass. This records the owner's actual approval and integration authorization; it does not assert a separate formal milestone acceptance or independent test execution.

### Baseline and implementation

Read-only GitHub verification during this integration task confirms main at `642d10fe1867375220db2b585a559f7d3e41a7e7`, the completed PR #14 merge for Volume 4.5.3b. This supersedes the November 25 statements that its main integration was pending. The accepted 4.5.3b scope and historical Windows/PostgreSQL/UCI evidence remain unchanged.

Gate 1 technical commit: `29eb0a38496558b3de564e745563fc5ef0336d79`, on `codex/etl-4.6-gate1` in the isolated `D:\dataxai-etl-4.6-gate1` worktree. Only these Python files were added:

- `apps/etl/error_handling.py`
- `apps/etl/tests/test_error_handling.py`

`classify_etl_failure()` provides an immutable safe descriptor containing an existing error code, controlled category, catalog message, recovery guidance and controlled reason, with an independent string-valued `as_dict()` projection. It reuses existing ETLError classes and preserves their constructors, messages and public behavior. Classification is deterministic and performs no database operations, filesystem access, logging or retries.

Categories cover input, configuration, source I/O, database, integrity, conflict, interruption and unclassified failures. Recovery guidance is limited to `no_unchanged_retry`, `operator_review` and `reconcile_first`. A small explicit psycopg SQLSTATE allowlist, through bounded recognized Django/SQLAlchemy wrappers, distinguishes connection interruption, transaction conflict and database configuration failures. Unknown exceptions and ambiguous snapshot, registration or claim failures remain conservative; exception text is never used to infer recovery.

Classifier-produced descriptors contain catalog text rather than raw exception messages, credentials, paths, source values, SQL or tracebacks. Original exceptions can still contain sensitive data. Only classifier-produced values carry this safety contract; arbitrary caller-constructed descriptors do not.

### Recorded verification and review

Prior Codex-reported focused execution: **101 passed, zero failures or skips** (97 new classification cases plus four existing Django exception-handler compatibility tests). Prior Ruff, Black, isort and Git whitespace checks passed. Coverage includes existing constructors/codes, redaction, unknown exceptions, bounded driver classification, immutable/detached output, conservative recovery and absence of operational side effects.

The owner reports an independent source assessment with no blocking defects. That assessment is source-review evidence, not independent test execution. Integration preflight confirmed both Python files exactly match the reviewed Git blob hashes; staged whitespace and diff review passed. No tests were rerun for this integration/documentation checkpoint. No local full-backend, PostgreSQL integration, Docker or UCI verification is claimed for Gate 1.

### Boundaries and remaining decisions

No persistence, migrations, new models, status transitions, retry orchestration, Celery/Redis workflow, logging framework, coordinator instrumentation, frontend API or CI modification is introduced. The classifier is not yet wired into services or API responses. Recovery guidance does not authorize an operation, prove rollback or commit outcome, revive a terminal FAILED attempt, or bypass source verification, identity, claim fencing or receipt checks.

Preserve immutable bound snapshots, SER-v1, ingestion/batch identity, ordered manifests and lineage, verified replay, PostgreSQL transactions, SQL NULL outcome payloads, claim generations, explicit recovery, atomic proof sealing and evidence-backed COMPLETE transitions. SAFE remains source/date interpretation, not business validation.

At preparation of this checkpoint, the separate documentation commit, feature-branch push, Gate 1 PR, GitHub CI and conditional merge are pending. The owner authorized that sequence with exactly these two Python files and the three checkpoint documents; merge requires the expected two commits, five-file scope, unchanged reviewed head/base, no conflicts and successful lint, backend pytest and Docker-build CI. Preserve existing worktrees, unrelated changes and external evidence; do not delete branches or worktrees.

**Gate 2 — Source and Cleanup Correctness — and Gate 3 are not implemented and not yet authorized.** Volume 4.6 as a whole remains incomplete. Further implementation and later verification milestones require separate owner decisions.

## 2026-11-26 — Volume 4.6 Gate 2: Local owner acceptance and manual integration handoff

<!-- DATAXAI CHECKPOINT 2026-11-26 V4.6 GATE2 STATE -->

**IMPLEMENTED — TESTED — LOCALLY VERIFIED within the reported Gate 2 scope.** The owner accepts the Gate 2 implementation and targeted review corrections within that locally verified scope. Git integration and CI verification remain pending and will be performed manually by the owner. This checkpoint supersedes earlier current-status statements without rewriting historical evidence.

### Baseline and completed scope

Gate 1 was integrated through [PR #15](https://github.com/MianArslan09/DataXAi/pull/15) using merge commit c70ffd14899ac69792d18d93bb109ca9f46e31f5. Its technical commit 29eb0a38496558b3de564e745563fc5ef0336d79 and documentation commit 59b8f675737a60a291a9fbe3094fa8782c9a81d4 are preserved. Prior GitHub CI passed lint, backend pytest (1,352 passed, 42 historical-checkout skips) and Docker build. This is Gate 1 evidence, not Gate 2 CI verification. PR #14's accepted 4.5.3b merge remains part of the baseline.

Gate 2 — Source and Cleanup Correctness — fixes demonstrated source-opening, parsing and cleanup weaknesses while preserving accepted ETL data and completion contracts. Worktree: D:\dataxai-etl-4.6-gate2; branch: codex/etl-4.6-gate2; HEAD: c70ffd14899ac69792d18d93bb109ca9f46e31f5. The nine technical files remain uncommitted:

- apps/etl/sources/csv_source.py
- apps/etl/sources/excel_source.py
- apps/etl/sources/postgres_source.py
- apps/etl/source_snapshots.py
- apps/etl/sources/_cleanup.py
- apps/etl/error_handling.py
- apps/etl/tests/test_source_failures.py
- apps/etl/tests/test_snapshot_failures.py
- apps/etl/tests/test_error_handling.py

CSV opening and iteration consistently translate known pandas parser failures into safe MalformedSourceError messages; native decoding and other I/O failures remain distinguishable. Excel narrows parser-error translation, preserves unexpected programming/infrastructure exceptions, owns the path-opened input handle, closes row iterators and retains supported extension checks and parser options. PostgreSQL separates connection failures from query/configuration failures, uses Gate 1 catalog messages instead of raw SQLAlchemy text, and retains acquired resources for cleanup when opening/configuration fails.

The small private cleanup helper attempts every registered cleanup, preserves an active primary failure and propagates the first cleanup-only failure. GeneratorExit is treated as a close request so explicit generator-close failures remain visible. Adapter references are cleared as cleanup begins; this does not assert that a resource physically closed when its close operation failed. Snapshot descriptor ownership, temporary-file cleanup and traversal cleanup follow that policy. Failure cleanup never deletes a published snapshot. verified_exhausted becomes true only after traversal, content/custody checks and final cleanup succeed. Existing completion code is unchanged; a database-free fault-injection test verifies that cleanup failure prevents sealing even after all fixture batches are processed.

### Independent source review and final corrections

The owner reports a substantially positive independent source review of the initial seven Gate 2 files, accepting the cleanup and source/snapshot direction in principle and raising two findings:

1. Generic ETLError wrapping discarded the database category, reason and recovery guidance. The classifier now recognizes only an exact ETLError with a recognized database exception as its direct cause, then reuses the existing bounded database classification. Authentication failures, missing tables and insufficient permissions retain configuration classification; serialization failures retain transaction-conflict classification and reconcile_first guidance. Existing error codes, constructors, safe catalog messages and SQLSTATE allowlists are preserved. Unknown causes, implicit context, nested generic wrappers and unknown/specialized domain subclasses do not gain unrestricted cause traversal.
2. Adapter log extras and missing-column messages unnecessarily included source paths, worksheet names and table names. These diagnostic identifiers were removed while retaining batch/row counts and safe canonical missing-column names. SourceBatch contents, actual source metadata, parser configuration, provenance, lineage and snapshot evidence are unchanged.

Source review is not independent test execution. The owner subsequently accepted the reported implementation and these locally verified corrections. No new exception hierarchy, persistence, migration, state transition, retry orchestration, logging infrastructure, frontend API or CI configuration was introduced.

### Separate recorded verification runs

| Prior Codex execution | Actual result and scope |
| --- | --- |
| Original focused Gate 2 tests | 83 passed, zero failures/skips; deterministic source and cleanup fault injection |
| Original selected regression run, before final review corrections | 239 passed, 1 skipped; included focused Gate 2 tests, relevant CSV/Excel/snapshot regressions and Gate 1/handler compatibility |
| Final correction and affected-compatibility run | 160 passed, zero failures/skips; classifier/wrapper preservation, diagnostic redaction, iterator compatibility, CSV/Excel and exception-handler checks |
| Targeted quality checks | Ruff, Black, isort and Git whitespace checks passed at the original and final correction checkpoints |

These test sets overlap. Do not sum them into a combined test count. The 239-pass run was not repeated after the final corrections. Its single skip was the existing POSIX directory-fsync test on Windows. No tests or benchmarks were run for this documentation task.

### Limitations and preserved guarantees

Iterator checks covered installed openpyxl 3.1.5 read-only worksheet iterators, including empty sheets, and pandas 2.3.3 CSV/SQL chunk iterators. These support close(); no actual iterator incompatibility was demonstrated, so cleanup was not expanded during the review corrections. The full allowed dependency-version range was not tested.

Native POSIX directory durability remains NOT VERIFIED in this Windows work. PostgreSQL failures and completion persistence boundaries were tested with fakes; no new live PostgreSQL verification is claimed. Full backend regression, Docker builds, UCI experiments and broad performance testing were not run for Gate 2. Original exception chains/native exceptions may contain sensitive information; safe catalog projections and sanitized adapter diagnostics are the intended disclosure boundary. Unknown failures remain conservative. Secondary cleanup failures are suppressed when preserving a primary failure, without additional logging infrastructure; failed temporary unlink may leave an owned temporary file for operator attention.

Immutable snapshot custody, SER-v1, original ingestion/batch identities, source metadata, ordered manifests and positional lineage, replay, SQL NULL outcome payloads, claim fencing, explicit recovery and atomic evidence-backed completion remain unchanged. SAFE remains interpretation, not business validation. Recovery guidance does not authorize retries or prove transaction outcome. Production parser-account isolation and PostgreSQL-source completion retain their previously documented limitations/deferred scope.

### Owner-controlled next steps

Automated Git integration authorization is withdrawn. Gate 2 is locally accepted, not committed or merged; manual staging, commits, push, PR review/merge and GitHub CI verification are pending with the owner. Codex performed no Gate 2 staging, commit, push, PR creation or merge. Prior authorized Gate 1 integration is preserved and has not been reversed. The current documentation-only authorization covers AGENTS.md, this file and PROJECT_ROADMAP.md; it authorizes no technical changes, Git writes, tests, other-worktree changes or Excel tracker updates.

Gate 3 is not implemented or authorized. Volume 4.6 remains incomplete. Volumes 4.7–4.8 ETL testing and 4.9 verification remain later owner-gated work; no detailed new scope is approved by this checkpoint.


## 2026-11-27 — Volume 4.6 Gate 3: Formal local acceptance and manual integration handoff

<!-- DATAXAI CHECKPOINT 2026-11-27 V4.6 GATE3 STATE -->

**IMPLEMENTED — TESTED — LOCALLY VERIFIED — POSTGRES VERIFIED within the recorded scope; independently reviewed, corrected and FORMALLY OWNER ACCEPTED on 2026-11-27.** The owner formally accepts Gate 3 within its implemented, independently reviewed and locally verified scope. Acceptance does not establish GitHub CI success or integration. This dated reconciliation supersedes earlier current-status statements without rewriting historical checkpoints.

### Baseline and milestone status

Repository: `MianArslan09/DataXAi`. Documentation preflight verified local worktree `D:\dataxai-etl-4.6-gate3`, branch `feat/etl-4.6-gate3`, HEAD `6e2f4658cd4651fbe86113f1ffcfd33a1fca887e`, and an empty staging area. The existing ten-file technical change set is uncommitted.

- Gate 1 — Failure Classification — is accepted and merged through [PR #15](https://github.com/MianArslan09/DataXAi/pull/15), merge commit `c70ffd14899ac69792d18d93bb109ca9f46e31f5`.
- Gate 2 — Source and Cleanup Correctness — is accepted and merged through [PR #16](https://github.com/MianArslan09/DataXAi/pull/16), merge commit `6e2f4658cd4651fbe86113f1ffcfd33a1fca887e`. Earlier Gate 2 uncommitted/integration-pending statements remain historical.
- Gate 3 — Coordinator Diagnostics and Failure Verification — is formally accepted locally. Technical and documentation commits, GitHub CI and merge remain pending with the owner.

All three Volume 4.6 technical gates are locally verified or previously integrated. **Formal Volume 4.6 closure remains pending successful integration into main.** The previously accepted Volume 4.5.3b PR #14 baseline and its limitations remain preserved.

### Implemented scope and technical files

Coordinator boundaries report safe structured failures with operation and processing stage, correlating existing ingestion, execution, batch, attempt and pipeline-run identities only when available in memory. Diagnostic enrichment performs no additional ORM queries. Stages distinguish admission, snapshot capture/binding, source reading/cleanup, staging, reconstruction, claiming, interpretation, finalization, sealing and acknowledgment as applicable.

Gate 1 classification and Gate 2 recognized database-wrapper classification are reused. Controlled catalog messages and allowlisted fields exclude raw exception text/representations, causes, tracebacks, credentials, source values, source paths, worksheet/table names, SQL, claim-owner tokens and arbitrary configuration. The fixed `etl.coordinator_failure` prefix precedes a safe JSON projection in ordinary rendered output; the same projection remains in `LogRecord.etl` for structured consumers.

Best-effort logging and serialization isolation preserve original exception propagation and accepted return outcomes. Existing source and completion timing logs also receive sink-failure protection. Nested coordinators delegate reporting without duplicate primary failure observations. A returned FAILED run is an observed result, not a claim that this invocation created a new terminal failure. The controlled `terminal_attempt_failed` observation distinguishes this condition from corrupt completion evidence while preserving the existing exception family. Classifying the raw exception alone retains the prior classifier behavior.

The ten technical files are:

- `apps/etl/error_handling.py`
- `apps/etl/_coordinator_diagnostics.py`
- `apps/etl/pipeline_runs.py`
- `apps/etl/ingestion_runs.py`
- `apps/etl/ingestion_completion.py`
- `apps/etl/sources/csv_source.py`
- `apps/etl/sources/excel_source.py`
- `apps/etl/sources/postgres_source.py`
- `apps/etl/tests/test_coordinator_diagnostics.py`
- `apps/etl/tests/test_coordinator_failures_postgres.py`

Existing transaction boundaries, lock ordering, lifecycle transitions, terminal FAILED immutability, execution-key binding, claim-generation fencing and explicit recovery remain unchanged. Preserve immutable snapshot custody and verified exhaustion, SER-v1, source metadata, original ingestion/batch identities, ordered manifests, positional lineage, verified replay, SQL NULL outcome payloads, atomic proof sealing and persisted-receipt acknowledgment. Diagnostics are observations, not transaction records or completion evidence; they do not assert rollback when commit outcome is uncertain.

### Independent review findings and resolutions

The owner reports that the initial independent source review inspected all ten changed files and found the architecture acceptable subject to two targeted corrections:

1. **Operational diagnostic visibility:** structured extras alone were absent from ordinary formatter output. The correction includes the existing safe projection as standard-library JSON in the rendered message, retains the stable event prefix and `LogRecord.etl`, and updates event-selection tests. Real `StreamHandler` tests verify ordinary rendered visibility and sensitive-information exclusion; focused fault injection verifies serialization-failure isolation. No custom logging framework, dependencies or settings changes were introduced.
2. **Exact-accounting verification:** subset comparisons preserved prior identities but did not exclude unintended extra records. The existing seven PostgreSQL cases now also check exact staging, attempt, pipeline-run and outcome accounting, original execution keys, SQL NULL payloads, complete staged-record membership, and global attempt/run counts, including unintended unlinked runs. Sealed acknowledgment requires exact before/after identity equality, unchanged receipt and sealing timestamp, and no acknowledgment writes. Prior identity-preservation assertions remain in place.

All three corrected files (`_coordinator_diagnostics.py` and its two test files) were subsequently inspected independently. Both findings were resolved, with no further blocking defects identified within the reviewed scope. These reviews are source assessments, not independent test execution.

### Separate verification evidence and provenance

| Verification | Actual result | Evidence source |
| --- | --- | --- |
| Initial Gate 3 focused tests | 51 passed | Prior Codex execution |
| Selected compatibility tests | 218 passed | Prior Codex execution |
| Corrected focused tests | 55 passed, zero failures/skips | Prior Codex execution |
| Initial independent source review | 10 files reviewed | Owner-reported independent review |
| Independent correction review | 3 files reviewed | Owner-reported independent review |
| Review findings resolved | 2 of 2 | Owner-reported independent review |
| PostgreSQL verification on corrected implementation | 16 passed in 24.62 seconds, zero failures/skips | Owner-executed PowerShell; result supplied by owner |
| Targeted Ruff, Black, isort and whitespace checks | Passed | Prior Codex execution |

These are separate, overlapping test selections: **do not sum their counts.** The earlier 218-test compatibility selection was not rerun after the corrections. Codex previously collected the 16 PostgreSQL cases without executing them; the subsequent successful execution was performed by the owner. No pytest or database tests were rerun during this documentation update; only lightweight documentation review and whitespace verification are authorized.

The owner's initial PostgreSQL attempt encountered 16 fixture setup errors because the PostgreSQL containers were not running. After starting Docker Desktop and confirming the database role's required permissions, the same selection passed all 16 tests. No implementation changes occurred between those attempts. The corrected implementation was tested against local application PostgreSQL using isolated disposable databases. This environment-startup incident is retained as part of the evidence history; no passwords or credentials are recorded.

### PostgreSQL verification coverage

The successful 16-case selection comprised seven Gate 3 cases plus nine existing compatibility cases:

- Three real pre-commit connection interruptions during staging, outcome persistence and completion sealing, closing only the test's own connection.
- Three simulated post-commit acknowledgment losses after successful staging, finalization and sealing commits.
- One broken logging-handler isolation case preserving persisted completion.
- Pipeline projection rollback; claim expiry and stale-worker fencing; authoritative attempt lifecycle; read-only completion acknowledgment; and rejection of corrupted completion evidence, including SQL NULL, execution-key and sequence checks.

Within this tested scope, small synthetic fixtures verified committed-identity preservation and exact final execution accounting. The bound fixture reconciles two batches, two attempts, two pipeline runs and two outcomes (one SAFE, one UNRESOLVED); the separate batch-recovery fixture reconciles two batches and six SAFE outcomes. Recovery and acknowledgment retain the original identities and accepted fencing/receipt requirements. No shared database sessions were terminated by the test design.

No full UCI ingestion, million-row benchmark, local full-backend regression or Docker build was executed during Gate 3. Starting Docker Desktop for PostgreSQL availability is not Docker-build verification. No CI configuration change was necessary for these selected required tests: the existing `application_postgres` fixture enforces PostgreSQL availability rather than silently skipping.

### Limitations and scope boundaries

Post-commit acknowledgment loss was simulated after a real successful database commit. These tests do not certify real network partitions, server crashes or production crash durability. Exact global accounting uses the existing isolated, serial disposable-database fixture.

Logging remains best-effort: a failed sink or serialization failure can lose a diagnostic observation without altering ETL behavior. Original exception chains remain potentially sensitive and must not be exposed directly in future public responses. Recovery guidance is not permission for automatic retries, terminal-attempt revival, execution rebinding or bypassing claim/receipt verification.

Previously accepted Volume 4.4 and 4.5 limitations remain applicable, including documented snapshot custody/durability and production parser-account isolation qualifications, PostgreSQL-source completion deferral and downstream loading-policy boundaries. SAFE remains a date-interpretation outcome, not business validation or warehouse readiness.

No new database models, migrations, lifecycle states, automatic retries, repair workflows, persistent error-history storage, orchestration, API changes or frontend features were introduced. Future API use remains contract-only and must consume safe projections; the existing exception handler, HTTP behavior, authentication and authorization remain unchanged.

### Acceptance, preservation and manual integration boundary

The owner formally accepts Gate 3 within the implemented, independently reviewed and locally verified scope. The owner will perform all Git integration manually, keeping technical and documentation/acceptance commits separate. Gate 3 technical/documentation commits, GitHub CI and merge are pending; Gate 3 is not yet merged and Volume 4.6 is not formally closed.

This task authorizes changes only to `AGENTS.md`, `docs/PROJECT_STATE.md` and `docs/PROJECT_ROADMAP.md`. Ten technical-file hashes were recorded before editing for post-edit preservation comparison. Preserve all existing worktrees, unrelated files, historical records and evidence. No staging, commits, push, branch rename, PR action, merge, Git identity/credential change, Excel tracker update or later implementation is authorized.

Volume 4.7 is the next planned milestone after formal Volume 4.6 closure, subject to separate scope review and owner authorization. This checkpoint establishes no new Volume 4.7 requirements and authorizes no implementation of it or later milestones.

## Volume 4.7 Gate 1 acceptance

**2026-11-27.** The owner formally accepts Real PostgreSQL Source Integration and Required Verification within its implemented, independently reviewed and locally verified scope. The worktree is `D:\dataxai-etl-4.7`, branch `feat/etl-4.7-gate1`, at the Volume 4.6 merge baseline `21d32aed329f4eca62c76ccd4c87d01ea36d5bba`.

**Previous milestone.** Volume 4.6 is formally owner accepted and integrated into main through [PR #17](https://github.com/MianArslan09/DataXAi/pull/17). Previously inspected PR CI evidence showed all three jobs passed (lint, backend tests and Docker build). The backend run recorded **1,527 passed, 43 skipped**, including a passing Linux directory-sync failure/retry regression, `test_directory_sync_failure_leaves_verified_retry`. These results belong to the 4.6 baseline. CI verification of the Gate 1 candidate and its mandatory-source setting remains pending.

### Accepted behavior and implementation

| Requirement and technical files | Verified behavior |
| --- | --- |
| G1 — `apps/etl/tests/test_ingestion_sources_postgres.py` | A real PostgreSQL source traversal through the coordinator, staging, reconstruction, transformation and outcome persistence produced 18 staged records in four batches of 5, 5, 5 and 3. Four successful attempts and four successful pipeline runs produced 18 SAFE and zero UNRESOLVED outcomes with SQL NULL result payloads and unknown-timezone evidence. Immutable SER-v1 evidence captured during that traversal matched the reconstructed representation, provenance and positional lineage. The order-independent fixture comparison preserved duplicate multiplicity, negative quantities and negative prices. |
| G1 — public summary and replay in the same module | Live and staged-only summaries retained the ingestion ID and execution key, four successful batches, 18 successful rows, the same SAFE/UNRESOLVED counts and no failed batch or run. Live traversal reported `source_exhausted=True`. Replaying batches 0–3 reported `source_exhausted=False` with upstream access prohibited and unchanged execution identities, timestamps, raw payloads, lineage and persistence totals. |
| G2 — missing relation in the same module | The real driver reported PostgreSQL `UndefinedTable`. The original exception chain was preserved. One safe source-read observation classified the error as database configuration requiring operator review. The application execution state remained unchanged, including zero new batches, records, attempts, pipeline runs or outcomes and no unlinked runs. |
| G2 — interrupted source in the same module | An independent application connection confirmed one committed five-record batch, one successful attempt and run, and five outcomes before the test closed its own upstream driver connection. The next fetch raised a genuine driver error. Exact accounting held after failure and staged-only replay of batch zero, with unchanged identities and timestamps and no additional persistence or upstream access. |
| G4 — `apps/etl/tests/test_sources_postgres.py` and `.github/workflows/ci.yml` | Required mode enforces the explicit approved seed target and fails on unavailability. Optional availability-based skips remain supported. The backend CI job enables required mode. The integration module independently requires the source and checks the separate application target. See the [source configuration guide](SOURCE_DATABASE_CONFIGURATION.md#required-gate-1-verification). |

The technical change is confined to those three files. Production services, migrations and ETL functionality are unchanged. PostgreSQL ingestions remained OPEN with null final counts and no completion proof.

### Review and execution evidence

- **Independent source review.** The reviewer inspected all three technical files and the relevant existing contracts. One finding identified premature iterator exhaustion that a later failed probe could mask. The correction fails on unexpected exhaustion, checks that a buffered second chunk has five rows without yielding it, and preserves the original `DBAPIError`. The pytest property `disconnect_failure_operation` distinguishes `next_fetch` from `connection_probe`. The reviewer accepted the correction diff.
- **Prior Codex verification.** Eleven database-free source-policy tests passed with database access blocked. Python syntax, Ruff, Black, isort, whitespace and CI configuration checks passed.
- **Owner-executed PostgreSQL verification.** **9 passed in 270.34 seconds, zero failures and zero skips.** The owner reported `disconnect_failure_operation=next_fetch` and successful environment restoration. Initial collection failed because of incorrect source authentication. The owner retrieved the correct credentials from the existing local Docker container without resetting passwords or modifying database records.
- **Evidence custody.** The owner reports that `DataXAi_4.7_Gate1_Postgres_20261127-152527.xml` is in the owner's Downloads folder. This checkpoint relies on the owner's report of execution. The XML was neither added to the repository nor independently inspected for this record.

Deliberate client-owned interruption verifies the observed commit boundary. Real network partitions and production crash durability remain unverified. Authoritative PostgreSQL source completion remains deferred. SAFE denotes date interpretation only. Business validation remains outside ETL transformation. The recorded duration measures the test selection, not ETL throughput. Existing parser, durability, explicit recovery and best-effort diagnostic limitations continue to apply.

Separate technical and documentation commits, push, PR, candidate CI and merge remain pending. Gate 2 is approved within the Volume 4.7 plan and requires separate owner authorization to implement. Volume 4.7 remains incomplete.

## Volume 4.7 Gate 2 acceptance

**2026-11-27.** The owner formally accepts Gate 2 — Persisted Completion Behavior After CSV and XLSX Parser Cleanup Failure — within its implemented, independently reviewed and locally verified scope. Status is IMPLEMENTED, TESTED, LOCALLY VERIFIED and POSTGRES VERIFIED for the recorded cases. This checkpoint supersedes earlier current-status statements while preserving their chronology.

### Gate 1 integration

Gate 1 is formally merged through PR #18. The reviewer independently confirmed the merge, and local Git history also contains the following commits. Candidate CI passed according to the owner. At the owner's request, CI was not independently reinspected. [PR #18](https://github.com/MianArslan09/DataXAi/pull/18)

| Commit | SHA |
| --- | --- |
| Technical | `059f23a7e4530acc5e2d70031db478481c40b7a2` |
| Documentation | `694a049050e44e1f2497866ec07c2f296428f7b7` |
| Merge and Gate 2 baseline | `01f58f3a15a0a401d0cc1d9d031b34379e815f02` |

### Gate 2 implementation and accepted guarantees

The sole technical change is `apps/etl/tests/test_coordinator_failures_postgres.py`. The parameterized `test_snapshot_cleanup_failure_preserves_unsealed_execution_and_recovers` covers CSV and XLSX. No production service changes, new ETL functionality, models or migrations were introduced.

- Each case parses a real file from a retained immutable snapshot into exactly two one-row batches, producing one SAFE and one UNRESOLVED outcome. The XLSX case explicitly selects the Orders worksheet. Existing private snapshot-store and UUID-named disposable application PostgreSQL fixtures are reused with local-target and database-creation permission checks. These file-based cases require no upstream PostgreSQL source.
- Before the synthetic cleanup fault, a separate application PostgreSQL connection confirms both batches, attempts, successful runs and outcomes have committed. The real parser cleanup returns successfully before the test raises its deliberate `OSError`. The original exception object reaches the caller.
- Natural parser exhaustion is observed, while failed cleanup prevents authoritative `verified_exhausted` attestation. The ingestion remains OPEN with SQL NULL final counts and absent completion timestamp. The receipt remains unsealed with absent counters, manifest, coverage, receipt digest and seal timestamp. Original binding fields, bound timestamp and retained snapshot bytes remain unchanged.
- Exact persisted-state comparison covers StagingIngestion, IngestionCompletionProof, StagingBatch, StagingRecord, TransformationAttempt, PipelineRun and TransformationRecordResult. The checks reject additional attempts, alternate execution keys, unlinked runs and unintended records, and verify SQL NULL outcome payloads and complete positional membership.
- Exactly one controlled coordinator observation identifies `complete_bound_ingestion` at `source_cleanup` with the original ingestion and execution identities and the expected `source_io / unspecified / operator_review` classification. Exact structured and rendered representations exclude stale batch/attempt/run fields and sensitive exception content.
- Explicit retry completes a verified traversal and seals the original execution with two batches, two rows, one SAFE and one UNRESOLVED outcome, the expected manifest and coverage, and matching completion/seal timestamps. Persisted execution identities, timestamps, raw SER-v1 text and positional lineage remain unchanged. Only the authorized ingestion/proof completion fields change.
- Sealed acknowledgment returns the same receipt and coverage, preserves exact persisted state, prohibits both snapshot-opening paths, and performs no ordinary INSERT, UPDATE or DELETE operations. Existing receipt-locking reads remain permitted. An incompatible parser runtime remains rejected.
- The owner selection also confirmed compatibility with an application disconnect during sealing and simulated acknowledgment loss after the sealing commit.

### Review and verification provenance

The owner reports that the independent reviewer inspected the complete changed technical file and its diff against the merged baseline, together with relevant production completion, snapshot, adapter cleanup, diagnostic, classifier, staging-reader and disposable PostgreSQL fixture contracts. The reviewer identified no blocking findings. Gate 2 passed source review without an implementation correction cycle. The review was static, with no reviewer-executed tests or database operations.

| Evidence origin | Scope and result |
| --- | --- |
| Prior Codex execution | Python compilation, scoped Ruff, Black check, isort check and Git whitespace check passed. Existing database-free CSV and Excel cleanup regressions passed, **2 passed in 4.31 seconds**. |
| Owner execution, November 27, 2026 | CSV cleanup failure/recovery, XLSX cleanup failure/recovery, application disconnect during sealing, and simulated post-commit sealing acknowledgment loss. **4 passed in 12.24 seconds, zero failures, zero errors and zero skips**. |
| Owner runtime and restoration | Windows, Python 3.12.10, Django 5.2.17 and pytest 8.4.2. Environment restoration succeeded. After verification, only the authorized technical file remained modified. |
| Owner-retained artifact | `DataXAi_4.7_Gate2_Postgres_20261127-175724.xml` in the owner's Downloads folder. This is owner-reported evidence. The report is neither repository-tracked nor independently inspected. |

The gate used explicit acceptance boundaries, false-positive prevention, requirement-to-assertion traceability, exact persisted-state comparison and critical self-review before implementation submission. Independent source review preceded the owner's manual database selection. The owner managed baseline fetching and isolated workspace preparation. These practices carry forward proportionately through the existing engineering guardrails.

### Limitations and integration boundary

Parser cleanup failure is deliberately injected and post-commit acknowledgment loss is simulated. Client disconnect verification leaves production network partitions and crash durability unverified. SAFE denotes successful date interpretation, with business validation still outside this scope. Test duration measures the selected verification workload rather than ETL throughput. No full local regression suite was executed. Existing parser compatibility, explicit recovery, best-effort logging and PostgreSQL authoritative-completion limitations remain in force.

Gate 2 candidate CI remains pending. The accepted worktree is `D:\dataxai-etl-4.7-gate2` on `feat/etl-4.7-gate2` at `01f58f3a15a0a401d0cc1d9d031b34379e815f02`. Technical commit, documentation commit, push, PR, CI and merge remain pending. **Volume 4.7 is ready for final integration and remains open until Gate 2 is merged and integration is verified.** Volume 4.8 awaits separate planning and owner authorization.

This acceptance reconciliation permits only AGENTS.md, PROJECT_STATE.md and PROJECT_ROADMAP.md edits plus lightweight documentation checks. The technical file's pre-edit SHA-256 is `19FC81FB9645CD4A36A71E394AE89DBA275CF224FD8C4220901FB8F02293D3CB`, recorded for comparison after documentation edits. This documentation task performs no test, database, benchmark or Docker execution and authorizes no Git writes or tracker updates.

## 2026-11-30 reconciliation of Volumes 4.7 and 4.8

### Volume 4.7 formally closed

Both accepted gates are integrated. The November 27 checkpoints above retain the decisions and pending actions as they stood on that date.

| Gate | Integrated result | Execution and review provenance |
| --- | --- | --- |
| 1 · Real upstream PostgreSQL integration | The coordinator extracted from the seeded upstream PostgreSQL server into a separate disposable application PostgreSQL database. A real client-side source interruption preserved the committed prefix for explicit staged recovery. Merge `01f58f3a15a0a401d0cc1d9d031b34379e815f02`. [PR #18](https://github.com/MianArslan09/DataXAi/pull/18) | Owner execution recorded 9 passes, zero skips, in 270.34 seconds. Authoritative PostgreSQL extraction completion remains deferred. |
| 2 · File cleanup and recovery | The tests injected a cleanup fault after real CSV/XLSX traversal and resource closure. Committed execution remained unsealed and explicit recovery retained its identities. Merged November 28 at `f65324f1a256ace42fed737fc8e988b560093f0e`. [PR #19](https://github.com/MianArslan09/DataXAi/pull/19) | Owner execution recorded 4 focused PostgreSQL passes in 12.24 seconds with zero failures or skips. Independent source review required zero implementation corrections. |

Independent GitHub job-status verification confirmed that lint, backend tests and Docker build succeeded after the Gate 2 merge. Historical Codex inspection of the pytest log supplied the detailed result of **1,543 passed, 43 skipped in 67.87 seconds**. [Volume 4.7 post-merge CI](https://github.com/MianArslan09/DataXAi/actions/runs/46122312611)

### Volume 4.8 technical integration and acceptance decisions

The owner's technical commit `6627b317457a31bb25fb288b6e3cb402b8d6500e` descends directly from the PR #19 merge. Independent review verified that PR #20 merged November 30 at 14:02:49 PKT as `f8d02e2baf4a183763a1ed2fac0a56ce3203ba2a`. The candidate and merged main share tree `e44f1ff3f0005838d0388aedb7047747342f683e`. The three changed technical files add a qualification script and test coverage, with 1,340 insertions and zero deletions. [PR #20](https://github.com/MianArslan09/DataXAi/pull/20)

- **Gate 1 formally accepted November 29, 2026.** All 47 disposable Linux snapshot-custody cases passed. Independent review verified the 25 JSON artifacts and the canonical report hash chain. The owner reported targeted Docker cleanup.
- **Gate 2 implementation and independent source review complete.** The owner ran all 20 new cases and 14 focused regressions on Windows. The independently reviewed Windows evidence is accepted. After the technical merge and Codex's documentation report, ChatGPT independently inspected both original Linux backend job logs. All six native cleanup cases, fourteen runtime mismatch cases and fourteen focused regressions passed once per run, with zero required skips and no drift from approved profile L. Full suites each had 1,563 passes, zero failures and 43 historical skips. The candidate took 83.29 seconds and merged main took 81.19 seconds. [Candidate test job](https://github.com/MianArslan09/DataXAi/actions/runs/46386027763/job/141736615701) · [Post-merge test job](https://github.com/MianArslan09/DataXAi/actions/runs/46386914558/job/141739696003)
- **Gate 2 formally accepted and Volume 4.8 formally closed on November 30, 2026.** The independent technical review found no acceptance-blocking issues. After that review, the owner issued the following decision.

> I formally accept Volume 4.8 Gate 2 and approve the closure of Volume 4.8 within its verified scope and documented limitations. Authorize the final documentation acceptance reconciliation.

Documentation integration remains pending separate owner-controlled Git actions. The qualification guide records the environments, exact evidence identities, skipped-case attribution and limits. [ETL environment qualification](etl-environment-qualification.md)

Volume 4.9 is the next planned checkpoint. Its bounded plan and execution require separate authorization. The loading policy for unknown source timezones and nullable cancellation markers and the staging-to-validation handoff remain open.

## 2026-12-02 — Volume 4.9 Gates 1 and 2 accepted

Volume 4.9 follows plan v2 (approved 2026-11-30), with the gates in the order 1 → 2 → 4 → 3. The work starts from `main` at `a749c32` (PR #21).

### Gate 1: stricter CI and the requirements map

**Owner accepted on 2026-12-02.** After running the full suite, the owner said to move on to the next gate. Status: IMPLEMENTED, TESTED, LOCALLY VERIFIED. Codex reviewed Gate 1 three times; the last review found no blocking defect.

- CI now runs a PostgreSQL preflight before the tests and stops with a clear message if a required test database can't be reached. Staging PostgreSQL tests are now required in CI, as the source tests already were.
- After the tests, CI compares every skipped test with an approved list (`ci/allowed_skips_linux.txt`), so an unexpected skip fails the build. The JUnit report is uploaded as an artifact.
- The check for the local source test database moved into `config/source_database.py`, so the tests and the preflight reject the same targets.
- `docs/requirements-traceability.md` maps every thesis requirement (FR-01 to FR-25, NFR-01 to NFR-14) to the code and tests behind it, or to the volume that will build it.

Owner's Windows run: 1,636 passed, 43 allowed skips, 0 failed; skip checker PASS.

### Gate 2: source profiles, demo dataset and loading rules

**Owner accepted on 2026-12-02.** Status: IMPLEMENTED, TESTED, LOCALLY VERIFIED, UCI VERIFIED (the profiler run on the full UCI workbook). Codex reviewed Gate 2 three times. Each blocking finding was fixed and rechecked, and the final review found none left.

| Deliverable | Result |
| --- | --- |
| Demo dataset spec (`docs/presentation-dataset-spec.md`) | Draft 4, approved by the owner (decision D18) after three Codex reviews |
| Generator (`scripts/generate_presentation_dataset.py`) | Owner's run matched the expected output exactly: 73,432 rows, 1,820 planted faults, 341 unreadable quantities or prices. The variant without them has 1,479 faults and none unreadable. Data lives in `D:\DataXAi-Data\presentation`, outside the repository. |
| Profiler (`scripts/profile_source_file.py`, version 1.3.0) | Owner's runs: the demo CSV, the demo Excel file and the variant each passed all 13 conformance checks; the UCI workbook profiled with all 1,067,371 rows read and 0 unreadable quantities or prices |
| Source profiles (`docs/etl-source-profiles.md`) | `uci-online-retail-ii` and `pk-presentation`, with evidence for each property |
| Loading rules (`docs/etl-loading-policies.md`) | D2–D6, the eligibility codes and two worked examples. Codex checked the arithmetic. |
| Characterization tests | 15 tests that record how the current pipeline treats each profile |

**Owner decisions made during the gate:**
- **D2-UCI:** UCI times are read as `Europe/London` (profile version 2). This is an approved assumption, not a fact stated by the source. The evidence: summer and winter trading hours differ by only 0.12 hours on average, where UTC storage would give 1 hour. It hasn't been applied to any run yet; the stored UCI rows stay `TIMEZONE_UNKNOWN` until a new transformation attempt uses version 2.
- **UCI non-product list v2:** 28 codes covering 6,014 rows. List v1 (23 codes) missed five gift-voucher codes, which Codex's review found. `GIFT`, `DCGSLBOY`, `DCGSLGIRL` and `C3` stay treated as products.
- **Demo profile:** `Asia/Karachi`, `DMY`, PKR. The time zone is a stated design assumption of the synthetic data.

**Final owner run (2026-12-02):** 1,750 passed, 43 allowed skips, 0 failed in 252 seconds; skip checker PASS. The logs and JUnit reports are in the owner's Downloads folder and are not tracked.

### Limits that remain

- Any unreadable quantity or price still fails its whole batch, so the full demo file stops at batch 0. Gate 4 is planned to change this into per-row outcomes.
- The loading rules define eligibility; Volumes 5, 6, 8 and 9 will enforce them.
- No rule yet stops overlapping exports (a January file followed by a January–February file) from counting a month twice. This must be decided before warehouse publication.
- The synthetic data proves how the software behaves. Forecast and customer-value quality should be measured on real data.
- Linux CI has not run on this work yet.

### Git

Branch `feat/etl-4.9-verification`, based on `a749c32`:

| Commit | SHA | Contents |
| --- | --- | --- |
| Gate 1 | `f9a052e` | CI checks, preflight, skip lists, requirements map |
| Gate 2 code | `f7d8d9f` | Generator, profiler, tests, sample fixtures |
| Gate 2 documents | `d7279db` | Dataset spec, source profiles, loading rules |

The push, pull request, Linux CI and merge are still to do, each with the owner's approval. Gate 4 (per-row conversion outcomes) is next and needs separate authorization; Gate 3 follows Gate 4's acceptance.

## 2026-12-03 — Volume 4.9 Gate 4 accepted

**Owner accepted Gate 4 on 2026-12-03** ("Yes, accept Gate 4"). Status: IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED. Linux CI has not run on it yet. The requirements and design are in [`etl-row-conversion-outcomes.md`](etl-row-conversion-outcomes.md); the owner approved Draft 5 on 2026-12-02, and it was implemented as written. This entry supersedes the Gates 1 and 2 limit that any unreadable quantity or price fails its whole batch, for the new version only.

### What Gate 4 changed

- **A new transformation version, `interpretation-v2`.** Under it, a value that cannot be converted (a quantity, a price or an identifier) marks only its own row `UNRESOLVED`, and the other rows in the batch carry on. The row's saved outcome names the field and one of 13 reason codes, for example `unit_price` / `PRICE_UNPARSEABLE`. A batch still fails as a whole only when no single source value explains the failure (design D20).
- **Saved outcome format `interpretation-outcome-v2`:** the date status and issue as before, plus a `conversion_issues` list of `{field, code}` in canonical column order. It holds no raw value; the original value stays in the staged row (FR-07).
- **Earlier versions are unchanged.** They keep `date-outcome-v1`, still fail the whole batch on an unreadable value, and replay exactly. New versions are added to `ROW_CONVERSION_VERSIONS`, which is append-only.
- **Activation once per database.** `scripts/check_version_unused.py --activate` checks, read-only, that no stored attempt or completion proof already uses the version name. It then writes a small activation record to `ETL_ACTIVATION_DIR`, outside the repository. The service refuses the new version wherever the record is missing, and refuses any attempt or binding older than the activation. It checks in `stage_and_run_batch`, `run_staged_batch`, `bind_file_ingestion`, `complete_bound_ingestion` and `complete_attempt`, so a historical run can never be reinterpreted under the new rules.
- **No model or migration change.**
- **Owner-run demo script** `scripts/run_presentation_ingestion.py`. It checks the data file and answer key against their recorded digests before any write. It then runs a bound ingestion, compares every saved outcome with the answer key by batch and position, checks the staged layout, retries every batch and compares fingerprints, and rechecks the sealed receipt.
- **Loading rules:** the Gate 4 amendment (design D16) in [`etl-loading-policies.md`](etl-loading-policies.md) defines `HELD_TYPE_UNRESOLVED` as a non-empty `conversion_issues` list.

### Reviews

Codex reviewed Gate 4 twice, and every finding was fixed, each with a test:
- **First review:** binding and completion could write before the activation check; the demo script created its ingestion before checking the input digests; the staged-layout check was missing; malformed saved evidence was tolerated.
- **Second review:** `complete_attempt` did not check activation itself; a binding that failed after the script's digest check stranded its ingestion ID.

The fixes are recorded in §11 of the design document.

### Evidence

| Check | Result |
| --- | --- |
| Owner's Windows full suite on the final code (2026-12-03) | 1,874 passed, 43 allowed skips, 0 failed; skip checker PASS. This includes 124 Gate 4 tests: 84 without a database, 17 on PostgreSQL and 23 for the demo script. |
| Migration check | `makemigrations --check`: no changes. The owner ran it on the pre-review code; Claude ran it offline on the final code. |
| Claude's suite with the databases unreachable | 1,401 passed, 0 failed; every error was an unreachable-database setup error |
| Activation | `dataxai_completion_review`, activated 2026-12-02T20:04:57Z |

**Owner's demo runs on the final code** (each VERIFIED, with the staged layout matching, row-by-row comparison passing, fingerprints unchanged after the retry, and the receipt recheck matching):

| File | Rows | Batches | `UNRESOLVED` | `SAFE` |
| --- | --- | --- | --- | --- |
| `pk_presentation_v1.csv` | 73,432 | 2 | 569 | 72,863 |
| `pk_presentation_v1.xlsx` | 73,432 | 2 | 569 | 72,863 |
| `pk_presentation_v1_no_type_faults.csv` | 73,432 | 2 | 228 | 73,204 |

These match the design's predictions exactly: 341 unreadable values plus 228 date faults. The reports are in the owner's Downloads folder and are not tracked.

### Limits that remain

- Linux CI has not run on Gate 4.
- The activation record is a file outside the database. If it is missing, for example after a restore to another machine, the service refuses the new version rather than guessing.
- `register_attempt` is deliberately not guarded. An attempt registered there can never complete without activation, and it blocks first activation of the same name, so it fails safe.
- Existing bound ingestions cannot be upgraded; they are ingested again under the new version (D14).
- Lenient number parsing (spaces, underscores, exponents, Unicode digits) is unchanged across versions (D15). Volume 5 decides whether to flag it.
- The UCI data has no unreadable quantities or prices, so Gate 4 changes nothing for it, and UCI was not rerun under `interpretation-v2`.
- `SAFE` is still not validation or warehouse readiness. The `HELD_*` rules are enforced by later volumes.

### Git

Gate 4 is uncommitted on `feat/etl-4.9-verification`, on top of `d4bcb29` (pushed). A code commit and a documentation commit, the push, a pull request with Linux CI, and the merge are still to do, each with the owner's approval. Gate 3, the validation hand-off contract, is next and starts on the owner's instruction.

## 2026-12-10 — Volume 4.9 Gate 3 and row keys

M Arslan Ahmad accepted the ETL hand-off and the row-key prerequisite on 2026-12-10. Volume 4 is closed by the owner. Volume 5 [Draft 5](validation-engine-srs.md) is ready for Gate 5.1 review.

> I approve all four Step D decisions as recommended, including the documented Excel precision limitation. Proceed to Step E.

### Decisions recorded on 2026-12-10

| Owner decision | Accepted scope |
| --- | --- |
| 1. Implementation differences | All eight differences in [row-key proposal §13.2](etl-row-key-proposal.md#132-accepted-implementation-differences), including field and batch notices, the chunk release rule and the Step C corrections. |
| 2. Duplicate comparison | Use `row-key-v1` for the eight staged forms. Under [the A5 qualification](etl-row-key-proposal.md#136-owner-decisions), Excel can alter an identifier before staging. The keys can then differ. Report observable precision risks, preserve both sales and create a link only on a digest match. |
| 3. Volume 5 D15 | Option (a) in [contract §3.2](etl-validation-handoff.md#32-the-documented-call-option-a). Use the existing public converter on a copy with typed null dates, the specified decimal context and separate reconciliation of conversion issues and date outcomes. |
| 4. Gate 3 | Accept [`etl-validation-handoff-v1`](etl-validation-handoff.md), including C1–C11. Validation reads sealed file ingestions through C8 and owns its own results. |

### Owner verification on Windows

- On 2026-12-07 the owner reproduced three defects. All 10 regression cases passed after the correction. All 100 focused row-key cases then passed in 127.10 s, including six PostgreSQL and four presentation cases. The full CSV and XLSX each matched their 341 expected copies to the correct first rows.
- On 2026-12-09 both PostgreSQL servers passed preflight. The full suite reported 1,997 passes, 43 allowed skips, zero failures and zero errors in 795.92 s. The 100 row-key cases, 23 contract cases and three source-ingestion cases passed within those totals. Pytest and the Windows skip checker both returned 0. The single JUnit metadata warning and report details are recorded in [§13.7](etl-row-key-proposal.md#137-step-c-corrections-2026-12-07).
- The prerequisite is IMPLEMENTED, TESTED, LOCALLY VERIFIED and POSTGRES VERIFIED within that scope. Independent review of the corrections under A9 is DEFERRED to the complete Volume 5 review. Linux CI for Gate 3 and the prerequisite is NOT VERIFIED. This documentation pass on 2026-12-10 used the owner's existing evidence.

### Integration and next gate

The following merge records supersede the Git status in the 2026-12-02 and 2026-12-03 checkpoints. PR #22 merged 4.9 Gates 1 and 2 at `7f9e874` on 2026-12-02. PR #23 merged Gate 4 at `1c006e5` on 2026-12-03. The local remote-tracking reference `origin/main` points to `1c006e5`. The worktree remains on `feat/etl-4.9-verification` at `583f132`, whose committed files match that merge. The separate local `main` branch is older.

Gate 3, the prerequisite and Draft 5 await Git integration. Each Git action requires the owner's approval. The owner's column-mapping proposal in `docs/PROJECT_ROADMAP.md` is separate. Formal acceptance of Draft 5 at Gate 5.1 is the next decision. The registered `apps/validation` app is a placeholder. Its implementation, the Great Expectations compatibility run and fresh UCI validation are NOT VERIFIED.

## 2026-12-10 — Volume 5 Gate 5.1 accepted

M Arslan Ahmad accepted [Volume 5 SRS Draft 5](validation-engine-srs.md) and approved planning the Git integration for Gate 3, the row keys and the specification. The owner gave the following instruction.

> approved git integration should be professional and in plain english

The specification defines the work for Gates 5.2–5.6. The earlier Windows results cover the ETL prerequisites. The Validation Engine remains to be built and tested. Independent review of the Step C corrections and Linux CI remain outstanding.

The next step is to agree on the integration branch and review the proposed commits. Keep the roadmap change separate. Each Git action requires the owner's approval. Gate 5.2 requires a separate instruction after integration.

## 2026-12-12 — Volume 10a accepted: sales file submissions, processing and receipts

**M Arslan Ahmad formally accepted Volume 10a on 2026-12-12** ("Approve; I accept 10a"). Status: IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED and DOCKER VERIFIED for the scope recorded below. The agreed contract is [`api-10a-v1` Draft 2](backend-api-integration.md). The owner approved it on 2026-12-10, after review by the frontend integration thread, together with the R-B role rule. This entry supersedes the earlier statements that the frontend's business workflows use demo data and that live API coverage is limited to login, identity, refresh and health. Both statements now hold only for the workflows outside sales imports.

### What Volume 10a added

- **A new `submissions` app** with five endpoints: upload, list and detail of submissions, plus starting processing, its status and the sealed receipt. One new migration, `submissions.0001_initial`, adds the `Submission` and `Execution` models.
- **Safe uploads.** A request carries exactly one CSV or XLSX file in the `file` field. It is streamed to a private folder outside the repository, with a SHA-256 fingerprint and a size limit. An XLSX file must pass zip safety checks (entry count, compression ratio, encryption, macros), and stored names are made safe. A retry with the same `Idempotency-Key` returns the same submission. Django startup checks E001–E007 refuse a missing or unsafe upload folder. `manage.py cleanup_submission_uploads` lists orphaned files and deletes them only with `--delete`.
- **Roles follow R-B.** Only the Seller (`business_analyst`) uploads, only the Manager (`data_engineer`) starts processing, and the Admin reads everything but can do neither. A Seller sees only their own submissions. Records outside a reader's scope are reported as not found. This is a recorded exception for these two actions: `core.permissions` and the Admin superset rule are unchanged everywhere else.
- **Processing in a Docker Celery worker.** Starting processing creates the ETL ingestion and the execution in one transaction and queues the job after the commit. The worker claims the job, sends a heartbeat every 30 seconds and checks first that `interpretation-v2` is activated, that the stored file is present and unchanged, and that an XLSX file still passes the safety checks. It then calls the accepted `bind_file_ingestion` and `complete_bound_ingestion` services with batch size 50,000 and the `pk-presentation` profile. A test pins that profile to the values in `scripts/run_presentation_ingestion.py`. Failures carry fixed codes and plain messages; raw exception text goes only to server logs.
- **Recovery.** The beat embedded in the worker (`celery worker -B`, with a file scheduler in `/tmp`, so no beat tables) runs a sweep every 30 seconds. A running job whose heartbeat is older than 120 seconds becomes `INTERRUPTED`, or `SUCCEEDED` if its receipt is already sealed. A receipt sealed late turns a stopped job into `SUCCEEDED`. A job queued for more than 60 seconds is sent again. `manage.py run_submission_worker` remains as a Windows polling fallback.
- **Status and receipt.** Progress is read from the ETL tables only. Staged rows and interpreted batches are separate facts. Totals and the `SAFE`/`UNRESOLVED` counts appear only once the receipt is sealed, and the receipt endpoint answers `409 receipt_not_ready` until then.
- **Account endpoint.** `/api/auth/me/` now returns the business identity, and API timestamps use one UTC format.
- **Docker.** The worker image is pinned to `python:3.12.10-slim` with `requirements/docker-constraints.txt`. Celery and kombu stay below 5.7 because redis-py is below 6. Snapshots and the activation record live in private volumes, and the upload folder is mounted read-only.
- **Frontend (F2, by Codex).** In API mode the React app uses these endpoints. The Seller uploads and reopens their own submissions, the Manager starts processing and follows its status, the receipt counts appear only after sealing, and the Admin has read-only access. The client renews the access token, and Vite passes `/api` requests to Django.
- **Not changed:** ETL code, ETL migrations and the accepted serializer, staging, interpretation and completion contracts.

### Owner database steps

| Step | Result |
| --- | --- |
| DB0 backup (2026-12-11) | A custom-format `pg_dump` of `dataxai` (70,592 bytes), kept outside the repository. On 2026-12-12 `pg_restore --list` read it: 176 entries, PostgreSQL 16.15. |
| DB0 migrations (2026-12-12) | `etl` 0002–0004, then `submissions` 0001, applied from the Docker worker. `migrate --plan` then reported no planned operations. |
| ACT activation (2026-12-12) | `interpretation-v2` was unused (0 attempts, 0 completion proofs). It was activated at 2026-12-12T06:35:11Z for `dataxai` on `db:5432`, from the Docker worker. The activation record was copied to the owner's backup folder outside the repository. |
| Accounts (2026-12-12) | The owner created `seller_a` and `seller_b` (Seller), `manager` (Manager) and `admin` (Admin). Passwords were never shared. |

### Evidence

| Check | Result |
| --- | --- |
| Owner's Windows full suite, test settings (2026-12-12) | 2,194 passed, 43 allowed skips, 0 failed. The 3 PostgreSQL source-ingestion tests errored at setup because `TEST_SOURCE_DATABASE_URL` was unset; rerun with the CI value, all 3 passed. |
| Focused suite: submissions, accounts, UTC field | 326 passed (owner). Claude reran it on the same code at the owner's request: 326 passed. |
| Lint and migrations | `ruff`, `black` and `isort` clean (owner, 217 files). `makemigrations --check`: no changes (owner). |
| Docker worker | Image rebuilt; both tasks registered; beat started; `celery inspect ping` answered; `manage.py check` showed only the existing static-folder warning. |
| Linux CI, PR #25 | 3 of 3 checks passed (lint, test, Docker build). |
| Frontend checks | Codex-reported: TypeScript 0 errors, Prettier clean, 70 Playwright tests passed in contract-preview mode. Claude reran the TypeScript check: 0 errors. GitHub showed 4 of 4 checks passing for PR #26 at `df46ba8`, before this documentation commit. |

**Owner's API runs** (2026-12-12; Windows web process, Docker worker, Docker PostgreSQL). Each receipt was sealed, and its snapshot fingerprint equalled the upload's.

| File | Source rows = staged rows | Batches | `UNRESOLVED` | `SAFE` | Time |
| --- | --- | --- | --- | --- | --- |
| `pk_presentation_v1.csv` | 73,432 | 2 (50,000 + 23,432) | 569 | 72,863 | about 2 minutes |
| `pk_presentation_v1.xlsx` | 73,432 | 2 (sheet Year 2024: 24,100; sheet Year 2025: 49,332) | 569 | 72,863 | about 2.5 minutes |

These match the 4.9 Gate 4 results exactly. Role checks through the API: Seller starting processing 403, Admin uploading 403, another Seller reading the submission 404, the owning Seller 200. An earlier unguarded attempt returned 404 for the Seller start because the shell variable holding the submission ID was empty. The guarded rerun is the recorded result.

**Browser rehearsal** (2026-12-12; Vite in API mode, Django and the Docker worker). The owner typed each password; Claude drove the built-in browser and read the screens.

- Seller (`seller_a`): the list showed only their own submissions. `pk_presentation_v1.csv` uploaded and registered under its original name, with no start button.
- Manager: started processing and saw Queued, then Running, then Succeeded (sealed). Staged rows and interpreted batches were shown separately, and the receipt counts stayed hidden until sealing. The receipt showed 73,432 received, 73,432 staged, 72,863 `SAFE` and 569 `UNRESOLVED`, sealed at 07:45:52Z, within about 3 minutes of the start.
- After a page reload and a fresh sign-in, the Seller reopened the same receipt.
- Admin: saw all three submissions with a read-only notice, had no upload or start button, and was refused the upload page.
- `seller_b`: saw no submissions, and opening `seller_a`'s submission by its address showed "Not found."
- The browser console showed no errors apart from that expected 404.

### Reviews

The contract was reviewed by the frontend integration thread before the owner approved it on 2026-12-10. Claude self-reviewed each gate before handing it over. No independent code review of B1–B3 or F2 was run.

### Limits that remain

- The browser renewing the access token after 5 minutes has not been watched: NOT VERIFIED. The code exists, and every session in the rehearsal was shorter.
- The live worker-stop and Redis-outage procedures have not been run. The sweep and broker-failure paths are covered by unit tests only.
- Processing runs only in the Docker worker, because the activation record is tied to the database host `db`. If the `dataxai_etl_activation` volume is deleted after the first import, processing stops until the owner decides how to recover. The backup copy exists for that case.
- One worker with concurrency 1 processes one file at a time; other jobs wait `QUEUED`.
- The web process ran under Django's development server for the rehearsal. No production web deployment was verified, and the Compose `web` service was not started, because it runs migrations.
- No account-management API exists (FR-02). Accounts are created from the Django shell.
- `SAFE` means converted and date-interpreted; it is not validation. Volume 5 is not built. Repairs, quarantine, forecasts and customer spending in the frontend still use demo data.
- The 4.5.3b limits on native Linux durability and parser-account isolation remain.
- The rehearsal left three submissions (two CSV, one XLSX) and their staging records in the local database. They are harmless.

### Git

PR #25 merged the backend at `2525505` on 2026-12-12: code commit `5b9713f` and contract commit `92e6fbe`. Its Linux CI passed. The frontend code is commit `df46ba8` on `feat/frontend-api-integration`, renamed from `codex/frontend-api-integration`, in PR #26. This record is added to PR #26 after `main` is merged into that branch. Merging PR #26 is the owner's action. Every further Git action and every new gate still needs the owner's approval.

## 2026-12-15 — Sales import interface and single-business scope

**IMPLEMENTED, TESTED, LOCALLY VERIFIED** in demo and API contract-preview modes. The revised screens still await the owner's live Django rehearsal and acceptance. The [12 December acceptance](#2026-12-12--volume-10a-accepted-sales-file-submissions-processing-and-receipts) covers the original Volume 10a integration.

### Integration record

[PR #26](https://github.com/MianArslan09/DataXAi/pull/26) merged at `756f766` on 12 December. The owner opened [PR #27](https://github.com/MianArslan09/DataXAi/pull/27) from `feat/frontend-api-integration` into `main` on 15 December. At review, the PR contained the interface and test changes in `32c5b81` and the frontend documentation in `aff75b3`. It was open. The changes preserve the [accepted API](backend-api-integration.md), Django permissions, ETL services, database schema and historical figure assets.

### What the user sees

- **Seller.** Choose or drop a supported CSV or XLSX file, follow personal submissions and reopen the latest completed import. Dashboard totals link to filtered lists. A failed count request displays “Unavailable”. A zero means the request succeeded and found no matching files.
- **Manager.** Start a submission and follow the execution timeline. Separate figures show rows staged and batches interpreted. Failed and interrupted imports have their own filters. Batch details, Pakistan time and full references available for copying help reconcile the run.
- **Admin.** Inspect imports from all Sellers in the configured business. Only a Seller can upload and only a Manager can start processing. Sellers can read only their own submissions, executions and receipts.
- **Sealed receipt.** The interface checks that the receipt belongs to the successful execution before displaying rows received, rows staged, SAFE and UNRESOLVED. The first two counts measure successive steps. The last two classify outcomes. SAFE covers conversion and date interpretation. Validation remains separate.

The interface follows the [30 November scope decision](PROJECT_ROADMAP.md#2026-11-30--etl-verification-roadmap-and-future-enhancements). Django supplies one business identity for multiple accounts. API mode excludes Business Assignments from the sidebar and rejects the old route. The demonstration retains its fictional assignments. Cross-business isolation remains **DEFERRED**. Restricting one Seller from another Seller's receipt is a separate check within the same business.

### Evidence and open checks

| Evidence | Result and scope |
| --- | --- |
| [Frontend verification](../frontend/docs/VERIFICATION.md#15-december-2026--sales-import-screens-and-single-business-scope) | TypeScript, the production build and Prettier passed. The final Playwright run passed 77 of 77 cases in 1.2 minutes, including the new assignment-route check. It supersedes the earlier 76-test run. The suite used demo data and intercepted API responses. |
| [Regression cases](../frontend/tests/import-workflow.spec.ts) | Dashboard totals and filters, single-file selection, unavailable counts, receipt identity, desktop and mobile layout, and blocked assignment links. The optional live Django test was excluded. |
| GitHub Actions for `aff75b3` | [CI](https://github.com/MianArslan09/DataXAi/actions/runs/49513401916) and [Frontend CI](https://github.com/MianArslan09/DataXAi/actions/runs/49513401950) passed. These results apply to that revision only. |

This documentation update records earlier checks. No application tests or imports were rerun. The December 12 receipt figures remain historical evidence. For the revised screens, verify all four counts and the full receipt digest against the same backend execution after signing in again. Confirm that a second Seller cannot reopen it and Admin cannot upload or start processing.

The [next proposed work](../frontend/docs/INTEGRATION.md#two-day-integration-priorities) is a single-business Admin directory, account creation and activation controls. The management APIs remain outstanding. Account management requires separate approval.

## 2026-12-12 — PR #24 merged and Volume 5 Gate 5.2 authorized

This record supersedes the Git and CI status in the two 2026-12-10 checkpoints. Those records were written before the merge.

### Integration

- PR #24 merged branch `feat/etl-4.9-gate3-handoff` (head `c31ccfe`, five commits, 11 files) into `main` on 2026-12-10 as merge commit `c65c3bb`. The merged tree equals `c31ccfe`.
- GitHub Actions run 48508157590 (CI #63) on `c31ccfe` reported **Success**: `lint` 24 s, `test` 4 min 33 s and `docker-build` 2 min 7 s. Its only annotations were three Node.js 20 deprecation warnings. Claude read the public run summary on 2026-12-12. The per-test totals in the log need a GitHub sign-in and were not read, so Linux test counts are not recorded here.
- Gate 3, the `row-key-v1` prerequisite and SRS Draft 5 are therefore integrated on `main`, with Linux CI passing. Independent review of the Step C corrections (A9) remains DEFERRED to the complete Volume 5 review.

### Next gate

On 2026-12-12 the owner authorized Gate 5.2 and made Claude responsible for Volume 5, with Codex assisting under a written work split. The owner's words:

> from know the volume 5 is your responsiablity if you want to attached codex with your to increase the implementation speed make a short contract with it and assiged its work and start implementing parallelly

Work proceeds on branch `feat/volume-5-validation-engine` from `c65c3bb`, in the worktree `D:\dataxai-volume-5-validation-engine`. Gate 5.2 covers the validation records, a reversible migration, the registries, input pinning, refusals before a run, claim and lease handling, failure codes and reuse (SRS §16). Row checks start at Gate 5.3, which needs separate authorization. Each Git action still requires the owner's approval.

### Codex review CX-1 of the row-key Step C corrections, 2026-12-12

Codex's report (`_local_archives/codex-reports/cx1-row-key-a9-review.md`, outside the repository) found no blocking defect. Claude reproduced both findings on 2026-12-12 with the installed pandas 2.3.3.

- **Important, caller side:** a caller's loop variable can keep one key from a released chunk alive. With a cap of two, three keys were live. `row_keys.py` itself releases correctly. SRS N3 and T19 already require that caller-held keys count toward the 50,000 cap. Gate 5.3 must therefore consume each chunk inside a short-lived helper, close the iterator in a `finally` block and measure the caller. No ETL change is proposed.
- **Minor, extra warning:** Python reads `1_7` as 17, but pandas keeps it as text. A text batch can therefore produce a stock-code reading notice beside an unrelated numeric batch. The real CSV reader gave `ReadingNotice(stock_code, text (0,), number (1,))` with no link. The warning creates no link, hold or fault. Claude recommends keeping `row-key-v1` unchanged, recording this as a known false alarm and describing notices in reports as potential field-level risks. Narrowing the warning would be a separately authorized ETL change.
- **A9:** Codex contributed to the Step C corrections, so its review does not count as the independent assessment.
- **Independent A9 review by Claude, 2026-12-12:** Claude wrote the module handed over on 4 December but not the Step C corrections. Claude rebuilt the 4 December version from its session record and confirmed the rebuild is faithful: the three cases in the owner's before-fix log fail on it the same way. Claude then reviewed the 114-line diff and probed the merged code with the real CSV reader on pandas 2.3.3. All five corrections are correct, with no blocking defect. They only add warnings, never links. The 19 missing markers equal pandas 2.3.3's defaults. The report is `_local_archives/claude-reports/a9-row-key-step-c-independent-review.md`, outside the repository. A9 now has two reviews, one of them independent of the corrections.
- **Owner decision, 2026-12-12:** "Yes, close A9". A9 is CLOSED. `row-key-v1` has no open review item, and its accepted limitations are recorded in proposal §13.8.

### Gate 5.2 verification on Windows, 2026-12-12

- **Claude's quick checks** on the final code: 57 SQLite cases in `test_registries.py` and `test_runs.py` passed. Ruff, Black and isort were clean. `makemigrations --check` reported no changes. On a temporary SQLite database, `validation 0001` was applied, reversed and reapplied.
- **Owner's full suite** (JUnit report `dataxai-gate52-junit.xml` in Downloads, started 14:26, 691.79 s) ran 2,101 cases: **2,055 passed, 43 skipped, zero failures and 3 errors**. All 61 Gate 5.2 cases passed: 17 registry, 40 lifecycle and 4 PostgreSQL. The 4 PostgreSQL cases cover refusals on real sealed imports, reuse with no ETL writes, two simultaneous identical requests and lease takeover with a fenced late writer. The 23 hand-off cases also passed. The skip checker returned FAIL only because of the 3 errors.
- **The 3 errors** were the PostgreSQL source-ingestion cases in `test_ingestion_sources_postgres.py`. They stopped during setup because `TEST_SOURCE_DATABASE_URL` was not set in that session, so they never ran. The owner then reran that module with the CI target set: **3 passed in 10.82 s**. Together the two runs cover every case: 2,058 passed and 43 allowed skips. The single checker run that would cover both is NOT recorded.
- Gate 5.2 is IMPLEMENTED, TESTED, LOCALLY VERIFIED and POSTGRES VERIFIED for this scope, with the changes uncommitted on `feat/volume-5-validation-engine`. Codex's independent review (CX-3) and formal owner acceptance are pending.
- Implementation choices for owner review: a request for a missing ingestion is refused with `INGESTION_NOT_COMPLETE`, because the SRS defines no separate code; a non-product list is named as (profile name, integer version); lifecycle calls must run in autocommit mode; `complete_run` is the generic finalizer, and Gate 5.3 adds the §4.2 reconciliation before it; the model field is `check_code`, because `check` clashes with Django's `Model.check()`; the placeholder `apps/validation/tests.py` was replaced by a `tests` package.

## 2026-12-14 — Volume 5 Gate 5.2 accepted

M Arslan Ahmad formally accepted the Validation Engine foundations on 2026-12-14. The decision covers the corrected Gate 5.2 code and its Windows verification. The owner requested a [Gate 5.3 implementation plan](validation-gate-5.3-plan.md). Implementation of that gate still requires separate authorization.

> I formally accept Gate 5.2. Proceed with the acceptance documentation and prepare the Gate 5.3 implementation plan with maximum reasoning and logical thinking.

**IMPLEMENTED · TESTED · LOCALLY VERIFIED · POSTGRES VERIFIED** for the scope below. This checkpoint supersedes the pending Gate 5.2 acceptance and split verification in the 2026-12-12 record. The owner reassigned leadership for the remaining work on 2026-12-13. The testing, Git and milestone approval rules remain in force.

### Accepted foundations

- [Models](../apps/validation/models.py) and [migrations](../apps/validation/migrations/) `0001_initial` and `0002_validation_integrity` provide `ValidationRun`, `RowCheckResult`, `FieldFinding`, `RowPolicyStatus` and `DatasetCheckResult`. The database enforces one active or complete run per import and input digest, and one first occurrence per run and duplicate key.
- [Registries](../apps/validation/registries.py) pin the source profile, rules, permitted non-product list and thresholds. [Run services](../apps/validation/runs.py) resolve the import, proof, contract, transformation, evidence schema and key version. They refuse invalid requests before writing, reuse identical completed runs, and fence writes with a claim and a renewable ten-minute lease.
- The seven CX-3 corrections are included. An observer gets only the outcome and run ID. A finding must match its flagged parent, including on bulk writes. Manual transaction mode is rejected. [Integrity checks](../apps/validation/integrity.py) protect stored positions, duplicate links and marks, dataset record shapes and summary contents together with the database constraints. Internal failures record the exception class. Only active-run uniqueness conflicts are retried. New list grants preserve older explicit selections.
- The accepted finalizer currently admits `rows` and optional `classified` counts. Gate 5.3 must extend the allowed structure, preserve privacy and reconcile row totals under the claim lock. These foundations alone do not evaluate sales, establish dataset quality, authorize publication or complete Volume 5.

### Owner evidence on 2026-12-14

The owner ran both commands locally. The TXT files remain in Downloads. No logs, credentials, datasets or JUnit files are included here.

| Evidence | Recorded result |
| --- | --- |
| `dataxai-gate52-cx3-20261214-214643-128589.txt` | All six steps exited 0. Ruff, Black and isort exited 0. Black reported 16 unchanged files and isort skipped one file. Django detected no validation migration drift. In-memory SQLite applied `0001` and `0002`, reversed `0002` and reapplied it. |
| Focused tests in that log | 85 passed in 13.36 s and 6 disposable PostgreSQL cases passed in 11.89 s. All 91 passed, with zero test skips. PostgreSQL coverage included simultaneous requests, a late worker after takeover, bulk finding integrity and reversal and reapplication of `0002`. |
| `dataxai-gate52-full-20261214-215228-379269.txt` | Both PostgreSQL servers passed preflight. In one Windows run, pytest collected 2,131 cases. **2,088 passed, 43 allowed skips, 0 failures, 0 errors, 1 warning in 685.01 s.** Preflight, pytest and the Windows skip checker each exited 0. The checker reported `RESULT: PASS`. |
| Coverage within the full run | All 91 validation cases passed again (17 registry, 47 lifecycle, 21 integrity, 6 PostgreSQL). These are included in 2,088. All 23 hand-off cases, 100 row-key cases and the three previously interrupted PostgreSQL source-ingestion cases passed. The 43 approved skips cover 40 serialization cases, two staging-reader cases and one POSIX-only case. |

The focused Django check reported `staticfiles.W004` for the missing top-level `static` directory. The wider suite reported a pytest `record_property` warning for xUnit2 metadata in `test_ingestion_sources_postgres.py`. The affected test passed. The two warnings come from separate runs. No test or migration was rerun for this documentation update.

### Next decision

Review the [Gate 5.3 plan](validation-gate-5.3-plan.md) against [SRS Draft 5](validation-engine-srs.md#16-gates). The owner controls when implementation begins. Gate 5.2 Git integration and Linux CI are **NOT VERIFIED** here. PR #24 and its CI cover the prerequisites only. Each Git action requires separate approval. Keep the roadmap change separate.

## 2026-12-14 — Volume 5 Gate 5.3 implementation

The owner authorized all five steps together, requested one combined test run on the owner's machine and explicitly kept the [Gate 5.3 plan](validation-gate-5.3-plan.md) open. Gate 5.2 remains the last formally accepted gate.

**IMPLEMENTED** in `apps/validation`. The row stage reconciles the sealed ETL ledger, assesses each applicable rule, records all holds and exclusions, and links possible repeats to the earliest staged sale. It retains both sales. The existing run lock protects chunk writes and reconciliation. No new migration, package or ETL change accompanies this work.

**NOT VERIFIED** for this implementation. No checks were run during authoring. The owner will supply the combined Windows log, including PostgreSQL results, the T19 measurement, migration drift, full regression and allowed skips. Review the log and obtain independent review before recommending acceptance. The Gate 5.2 results above apply only to that earlier code.

**DEFERRED** to later approvals. The internal row stage returns a private continuation and leaves the run running. Only disposable test fixtures exercise row-only completion. Production completion requires the dataset checks planned for Gate 5.4. D7, demo and UCI verification, the full report and Git integration remain separate.

## 2026-12-15 — Volume 5 Gate 5.3 accepted

M Arslan Ahmad, sole author and owner, formally accepted [all five row-validation steps](validation-gate-5.3-plan.md) on 2026-12-15. DataXAi can now explain which sales need attention, which checks could not run and which sales qualify for each use. Possible repeats keep both sales. Dataset quality and warehouse readiness remain separate decisions.

**IMPLEMENTED · TESTED · LOCALLY VERIFIED · POSTGRES VERIFIED** for the corrected Gate 5.3 scope. This decision supersedes the open Gate 5.3 checkpoint of 2026-12-14. The owner reaffirmed the existing lead developer assignment for the rest of Volume 5 and accepted this gate on the basis of the lead developer's self-review and the owner's local verification. No independent reviewer participated in this Gate 5.3 review. The owner ran the tests. No tests were rerun for this acceptance record.

### Review of the five steps

| Step | What the review and owner evidence established |
| --- | --- |
| 5.3.1 · [ETL hand-off](../apps/validation/handoff.py) | The reader reconciles the sealed attempt by position for both supported evidence schemas. In E6 the impossible date and the readable negative price produce separate findings. The PostgreSQL cases covered unchanged ETL records and fingerprints and preservation of tagged source values. |
| 5.3.2 · [Row checks](../apps/validation/row_checks.py) | R01–R06 distinguish missing and unreadable inputs, retain independent findings and identify the fields blocking a check. X01 and X02 classify sales. H01 holds an unknown timezone without adding a fault. The sign check uses ETL's cancellation marker. |
| 5.3.3 · [Policy](../apps/validation/policy.py) | The six-sale case counted three affected sales and three held sales. The passes, held and excluded counts were 3/3/0 for publication, 2/3/1 for product demand and 1/3/2 for customer value. R05 passed four of five assessed sales. A zero denominator gives a null rate. |
| 5.3.4 · [Duplicates](../apps/validation/duplicates.py) and [writes](../apps/validation/writer.py) | R07 links each candidate to the first matching staged sale within the run. Tests covered confirmed and uncertain pairs, both notice lists, chunk rollback and key release. Confirmation applies to staged forms under the [Excel precision qualification](etl-row-key-proposal.md#136-owner-decisions). |
| 5.3.5 · [Row stage](../apps/validation/row_stage.py) and [reconciliation](../apps/validation/reconciliation.py) | Tests exercised empty CSV and Excel imports, invisible partial rows, failure location and privacy, retry, takeover, rejection of late writes, stored totals and reuse without writes. The same pinned inputs produced the same summary digest after recovery. |

### Correction and owner verification

Both Windows logs remain in Downloads. The first run documents the defect. Only the second run supports acceptance of the correction.

- On 2026-12-14, `dataxai-gate53-full-20261214-223749-449541.txt` recorded 2,150 passes, 17 failures and 43 allowed skips. All 17 failures reached the same completion restriction during temporary Django settings overrides. They included three Gate 5.2 lifecycle cases.
- [The completion check](../apps/validation/runs.py) now requires the exact disposable connection bound by the [test fixture](../apps/validation/tests/conftest.py) in the current execution context. The fixture clears that permission on exit. A settings name alone cannot authorize completion. The corrected full run passed every previously failing test by name, including the three lifecycle regressions.
- The owner started `dataxai-gate53-correction-20261214-234253-430266.txt` on 2026-12-14 at 23:42:53 and finished on 2026-12-15 at 00:00:53 local time.

| Corrected run | Evidence |
| --- | --- |
| Preflight and quality | Both PostgreSQL servers passed preflight. Ruff, Black, isort, Django system checks and migration drift checks exited 0. No migration changes were detected. The PostgreSQL reversal and reapplication test passed. |
| Focused validation | 173 passed in 50.06 s. The large T19 case was deliberately deselected here and ran in full below. |
| Full Windows regression | 2,214 collected, **2,171 passed, 43 allowed skips, 0 failures, 0 errors and 1 pytest warning** in 999.73 s. All 174 validation cases passed, including 25 PostgreSQL cases. The 23 ETL hand-off and 100 row-key cases also passed. These counts are included in the full total. |
| [T19](../apps/validation/tests/test_writer_postgres.py) | 130,000 sales at source batch size 120,000. Key chunks held 50,000, 50,000, 20,000 and 10,000 keys. Peak live keys reached 50,000 across the iterator and caller. Four first-occurrence queries ran. All sales remained, with 129,995 first occurrences and five confirmed candidates linked to four distinct first rows. |
| Skip checker | All 43 skips matched the prior Windows allow list. The skip checker and overall command exited 0. |

### Scope and remaining risks

The review found no blocking issue in the accepted scope. Django reported the missing static directory (`staticfiles.W004`). Pytest warned about `record_property` with xUnit2 in a passing ETL source test. Both warnings remain non-blocking.

Production row processing returns a private continuation. Only disposable fixtures can exercise row-only completion. Gate 5.4 remains **DEFERRED** pending separate authorization, starting with D7. Its dataset checks must precede production completion. The T19 key count does not measure process memory. End-to-end demo comparisons, fresh UCI verification and memory and timing measurements remain for Gate 5.5. Gate 5.6 and Volume 5 acceptance remain separate. Git integration and Linux CI for this gate are **NOT VERIFIED**.

## 2026-12-16 — Volume 5 correction C1 and Gate 5.4 accepted

M Arslan Ahmad, sole author and owner, formally accepted correction C1 and [Gate 5.4](validation-gate-5.4-plan.md) on 2026-12-16, after an independent review. DataXAi can now finish a validation run. It checks the dataset as a whole, saves one complete result and writes a report a person can read. Dataset warnings never hold or remove sales. Repair, quarantine and warehouse publication belong to later volumes.

**IMPLEMENTED · TESTED · LOCALLY VERIFIED · POSTGRES VERIFIED** for C1 and Gate 5.4, on Windows in the D7 environment.

This record supersedes two earlier statements, of 2026-12-14 and 2026-12-15:

- that production completion is deferred;
- that only disposable test fixtures complete runs.

The row-only test switch has been removed, and every completion now runs the dataset checks.

**NOT VERIFIED**: Linux CI, the main working environment, and the UCI and demo runs. No tests were rerun for this record.

### What was accepted

| Item | What it does |
| --- | --- |
| C1 · [X01](../apps/validation/row_checks.py) | Matches the converted, trimmed stock code, so a code is classified the same way whether the file stored it as a number or as text. It is introduced as `rules-v1.1`, the default. `rules-v1` keeps its original digest for historical runs and is refused for new runs with `UNKNOWN_VERSION`. |
| 5.4 · [Dataset checks](../apps/validation/dataset.py) | **DS01** compares the row, batch, SAFE and unresolved counts with the sealed receipt; a mismatch fails the run with `HANDOFF_RECONCILIATION_FAILED`. **DS02** measures blank customer IDs, including held sales, against all rows; 25% or less passes. **DS03** measures affected rows for each of R01–R06 against the rows assessed for that check; 5% or less passes. Decisions compare whole numbers, never rounded rates. A zero denominator gives `NOT_ASSESSED` with no value. |
| 5.4 · [Great Expectations adapter](../apps/validation/_gx.py) | Great Expectations 1.25.0 runs in a separate offline process with an in-memory context and receives at most eleven counts. Its answers are checked again against the locked recount before anything is saved. |
| 5.4 · [Completion](../apps/validation/runs.py) | Accepts only typed totals (E1). Saves the eight dataset results, the summary, its digest and the COMPLETE status together. A takeover during the dataset checks publishes nothing. The row-only test switch is removed (E2). |
| 5.4 · [Service](../apps/validation/service.py) and [command](../apps/validation/management/commands/validate_ingestion.py) | `validate_ingestion` returns a complete report, a restricted failure report or a refusal. The command writes a new JSON file outside the repository and never overwrites an existing file. |

### Owner verification

All logs remain in Downloads.

- `dataxai-gate53-c1-x01-20261216-130809-847385.txt` recorded the C1 correction: 2,175 passes, 43 allowed skips, no failures and 178 validation cases.
- `dataxai-gate54-20261216-210133-928585.txt` was the first Gate 5.4 run. 206 of 207 focused cases passed. One DS01 test assumed exactly four comparisons. The launcher also reported that test group as passed, although the run correctly stopped as NOT VERIFIED. The test and the launcher's group reporting were both corrected.
- `dataxai-gate54-20261216-220954-884383.txt` supports acceptance. It ran in the D7 interpreter with Great Expectations 1.25.0.

| Corrected run | Evidence |
| --- | --- |
| Preflight and quality | Both PostgreSQL servers passed preflight. Ruff, Black, isort, Django system checks and migration drift checks exited 0. No migrations were generated. `staticfiles.W004` remains. |
| Focused validation | 207 passed, none failed, in 532.12 s. Every named test group passed in full, including DS01 with all four receipt cases. |
| Full Windows regression | 2,248 collected: **2,205 passed, 43 allowed skips, 0 failures and 0 errors** in 1,193.67 s. 208 validation cases. |
| [T19](../apps/validation/tests/test_writer_postgres.py) | 50,000 peak live keys; chunks of 50,000, 50,000, 20,000 and 10,000 keys; four first-occurrence lookups. |
| Skip checker | Exit 0. Overall exit code 0. |

Across Gate 5.3, C1 and Gate 5.4, the non-validation suite stayed at 2,040 collected cases. Every added test is a validation test.

### Independent review and remaining items

Claude reviewed C1 and Gate 5.4 independently by reading the source only. The review found no blocking or important defects. It confirmed:

- the earlier review findings I1, I2 and M1 are resolved;
- E3 is deferred as planned.

Eight minor items remain for later gates:

- the command exits successfully while another run is in progress;
- no test proves the offline guard around Great Expectations;
- the DS01 test cannot detect two swapped receipt fields (the row stage repeats the same comparison);
- invalid totals leave a run running until its lease expires;
- a Great Expectations failure or timeout is reported only as `INTERNAL_ERROR`;
- a blank converted stock code becomes the text `<NA>`, which R04 blocks first;
- the older status lines described above, now superseded by this record;
- §8.4 of the SRS does not name row-key failures under `HANDOFF_RECONCILIATION_FAILED`.

### Conditions before Gate 5.5

1. Great Expectations is installed only in the D7 environment, `D:\dataxai-runtime\ge-dryrun-venv`. In the main working environment every completion would fail with `INTERNAL_ERROR`. Either install `great-expectations==1.25.0` there, or record D7 as the Volume 5 test interpreter. Each option needs the owner's decision.
2. Integrate Gates 5.2–5.4 into Git with separate technical and documentation commits, merge `main`, and verify Linux CI through a pull request. Each Git action is the owner's.
3. Keep E3 for Gate 5.5: the fresh UCI run time, process peak memory including Great Expectations, peak R07 memory, whole-batch evidence encoding and the locked recount.
4. Gates 5.5 and 5.6 each require separate authorization.

At this record, Gates 5.2–5.4 are uncommitted on `feat/volume-5-validation-engine`, based on `c65c3bb`.

<a id="volume-5-evidence-review"></a>
## 2026-12-20 — Volume 5 evidence review and Gate 5.6 documentation

M Arslan Ahmad authorized work across Gate 5.6 while running the Gate 5.5 corrections locally. This entry records progress. Earlier acceptance dates and owner decisions remain unchanged. The [evidence index](validation-gate-5.6-plan.md) identifies the runs, test names, numbers and outstanding decisions.

### Baseline and original evidence

The [Gate 5.5 plan](validation-gate-5.5-plan.md) records the PR #28 merge at `18a1228` for the earlier gates. The Gate 5.5 worktree began from `6bd6167`. Reconfirm the current base and PR records during separately approved integration. The 16 December environment description is historical. The subsequent Windows verification used the project interpreter with GX 1.25.0. No new environment change was required to write these records.

- **TESTED · LOCALLY VERIFIED · POSTGRES VERIFIED** for the original Windows regression rerun. 2,595 passed including 275 validation tests, zero failures or errors and 43 allowed skips. The earlier list-grant failure did not recur in isolation or the rerun. The original cause remains unknown.
- The three 73,432-row demo files matched their respective answer keys in nine categories each, for 27 successful comparisons. Each detected the planted extra finding. The variant has 854 findings, 626 hold entries and 199 unassessed results. All three have 341 confirmed staged copies.
- **UCI VERIFIED** for the recorded 1,067,371-row import under the approved London profile and the original list change and reuse checks. The list v2 run recorded 1,061,357 demand passes, 5 held and 6,009 excluded. Each of those five holds was also classified as a non-product.
- The owner set the local N4 ceiling at 2,700 seconds for comparable fresh, untraced list v2 validation. The recorded service time was 2,228.222 seconds. The 0.071-second repeat reused a completed result. The parent peak and independent GX probe must remain separate.

### Corrections and current evidence

The correction binds each demo to its sealed receipt before a claim, limits failure output to controlled codes, matches UCI profiles through the registry and instruments key production and lookup separately. It preserves previous evidence. The two original launcher attempts produced no test results. The former evidence path was missing and neither log included exception details. The updated V2 launcher locates the archived evidence.

**TESTED · POSTGRES VERIFIED** for the corrected Windows focused scope on 20 December. The owner-run `gate55-corrections-20261220-221147-263005/focused-tests.xml` records 343 passes including 320 validation cases, with no failures, errors or skips. Dependency, PostgreSQL preflight, Ruff, Black, isort, Django and migration drift checks exited 0. Django reported `staticfiles.W004`. The three read-only demo binding checks matched. The separate UCI replay, full corrected regression, Windows skip checker and final integration are **NOT VERIFIED** at this checkpoint. Do not combine focused and full counts or apply old evidence to new files.

### Gate 5.6 work and release boundaries

- **IMPLEMENTED** for the [thesis evidence map](requirements-traceability.md), [operating guide](validation-operating-guide.md), [downstream contract](validation-volume-6-handoff.md), [SRS](validation-engine-srs.md) clarification and [acceptance index](validation-gate-5.6-plan.md). Earlier checkpoints are retained. No change to production code or migrations in this documentation pass.
- The focused suite covers m1 active-command exit 3, m2 GX network refusal, m3 receipt pairings and m5 dependency and timeout handling. Keep m4 invalid internal totals and m6 missing typed stock codes visible as limitations. The dated checkpoint addresses m7. SRS §8.4 now documents m8, the existing row-key failure mapping.
- Keep E3 open for the owner's decision. A read-only lookup against the completed index cannot recreate fresh-run encoding cost, locked recount cost or simultaneous parent and child peak memory.
- This pass is technical self-review. Final independent review, owner acceptance, separate Git permissions, Linux CI and confirmation of integration remain distinct. No Volume 6 implementation, warehouse release or presentation workflow is authorized by this checkpoint.

## 2026-12-21 — Volume 5 V2 evidence and final independent review

This entry follows the 2026-12-20 checkpoint above. It records the V2 results that finished after that entry was written. The earlier text remains as the record of its date.

### Corrected Windows evidence (V2, owner-run on 20 December)

The evidence folder is `gate55-corrections-20261220-221147-263005`, outside Git.

- **TESTED · LOCALLY VERIFIED · POSTGRES VERIFIED** for the corrected candidate:
  - Quality, Django and migration-drift checks exited 0. `staticfiles.W004` remains, unrelated to validation.
  - Focused tests: 343 collected, 343 passed, with no failures, errors or skips.
  - Read-only demo receipt bindings: all three matched.
- **Full Windows suite:**
  - 2,684 collected, 2,641 passed, 0 failed, 0 errors and 43 skips.
  - The 43 skips match `ci/allowed_skips_windows.txt` exactly. None is a validation case. The skip checker exited 0.
  - 321 validation cases passed, including the full 130,000-row T19 case: at most 50,000 live keys, chunks of 50,000, 50,000, 20,000 and 10,000, and four lookups.
- **UCI VERIFIED** for the supplemental read-only R07 replay of the completed list v2 run, under PostgreSQL REPEATABLE READ READ ONLY:
  - 1,067,371 rows in 22 batches, a largest chunk of 50,000, 22 lookups and 22 releases. Every recomputed key was found among the stored first occurrences.
  - Key production peaked at 9,385,425 bytes and lookup at 25,910,589 bytes. The process lifetime peak was 563,175,424 bytes over 1,316.4 seconds.
  - This is replay over an existing index, not fresh validation. It is not compared with N4.

The first overnight failure of `test_a_new_list_grant_preserves_the_old_request_and_its_digest` lasted 32,073.8 seconds and spanned the laptop's sleep. The most likely cause is the 180-second wall-clock GX limit expiring across that sleep. The run failed safely as `INTERNAL_ERROR`. The test passed in isolation, in the 2,595-pass rerun and in V2. The cause is not confirmed. The [operating guide](validation-operating-guide.md) now asks operators to keep the machine awake.

### Final independent review and owner decisions

Claude's final independent source and evidence review on 20 December found no blocking defect. Its important items were candidate identity, these dated records and the E3 decision. The owner accepted its recommendation on 21 December.

- **E3 accepted as a qualified upper bound.** The fresh untraced parent peak of 825.79 MiB already includes batch encoding, key work, writes and the locked recount. The separate GX probe peaked at 205.59 MiB. Their sum, about 1.01 GiB, bounds the combined peak and is within the provisional 1.5 GB local memory ceiling. It is not a measured simultaneous peak:
  - working set is not commit charge;
  - PostgreSQL server memory is excluded;
  - there is one observation on one machine.
  
  Separate per-step encoding and recount measurements are **DEFERRED**.
- **m8 test added.** `test_m8_row_key_error_fails_as_handoff_reconciliation_and_publishes_nothing` in `apps/validation/tests/test_row_stage.py` covers the SRS §8.4 row-key failure path through the service. **IMPLEMENTED · TESTED · LOCALLY VERIFIED** on 21 December: the whole `test_row_stage.py` module ran on Windows under the SQLite test settings, 13 of 13 passed, and Ruff, Black and isort were clean. It is not yet included in a full suite run or in Linux CI.
- **Accepted limitations remain visible:** m4 (invalid internal totals leave the run to its lease) and m6.
- **Candidate identity confirmed on 21 December.** The owner's read-only check (`dataxai-v5-identity-20261221-080734.txt`, outside Git) shows:
  - branch `feat/volume-5-gate-5.5-verification` at HEAD `6bd6167`, with no change under `apps/etl/`;
  - no change to the validation engine modules, models or migrations against `6bd6167`, apart from `dataset.py` and the command;
  - 12 of the 13 files pinned by the V2 launcher match their pinned SHA-256. The thirteenth, the Gate 5.5 plan, carries this dated update;
  - `dataset.py`, `validate_ingestion.py`, `test_dataset.py` and `test_validation_command.py` match the hashes logged by the original Gate 5.5 launcher;
  - `test_row_stage.py` differs only by the new m8 test.
- **Volume 5 FORMALLY OWNER ACCEPTED on 2026-12-21.** M Arslan Ahmad's words: "I accept Volume 5". This covers Gates 5.5 and 5.6 and the complete Validation Engine, Gates 5.1–5.6, with the limitations recorded above:
  - m4 and m6;
  - E3 as an upper bound, with the per-step measurements DEFERRED;
  - the unconfirmed cause of the overnight failure.
  
  Acceptance does not establish a commit, push, PR, merge or Linux CI result.
- **Integration:** use separate technical and documentation commits. Linux CI and its skip checker on the actual PR revision remain **NOT VERIFIED**. Keep evidence, launchers, logs and review archives outside Git. Volume 6 remains closed.

## 2026-12-22 — Volume 5 integration and single workspace

This entry records the Volume 5 merge, its Linux CI result and the move to one main folder. No production code, migration file or dependency changed.

### Volume 5 integration

[PR #29](https://github.com/MianArslan09/DataXAi/pull/29) merged on 2026-12-21 at `df14a4d`. The CI workflow passed twice: on the PR head `2ae5784` ([run](https://github.com/MianArslan09/DataXAi/actions/runs/50720766172)) and on `main` after the merge ([run](https://github.com/MianArslan09/DataXAi/actions/runs/50723045277)). Both runs passed lint, the test suite with PostgreSQL, the approved-skip check and the Docker image build. This supersedes the 2026-12-21 statement that Linux CI and its skip checker are NOT VERIFIED on the PR revision.

### One main folder

The owner approved replacing the many Git worktrees with one main folder.

- `D:\dataxai` is the main workspace. It moved from `feat/etl-4.5.3b-completion-proof` to `main` at `df14a4d`.
- Before the change, both databases and the ETL activation and snapshot volumes were backed up. Files that existed only on this computer were copied and compared with the originals. A restore from these backups is NOT VERIFIED.
- 11 of the 15 other worktrees were removed with `git worktree remove`, without force. Each was checked first. All 74 Git references stayed the same.
- Four worktrees remain at this checkpoint: `dataxai-etl-4.9`, `dataxai-backend-api-integration`, `dataxai-frontend-api-integration` and `dataxai-main`. Each removal needs the owner's approval.
- The Docker Compose project is still `dataxai`, with the same containers and data volumes. The worker image was not rebuilt. It predates the Volume 5 code, and the submission task it runs is unchanged on `main`.

The backups, saved files and step-by-step log are in `D:\DataXAi-Archive`, outside Git.

### Local application check

**LOCALLY VERIFIED · POSTGRES VERIFIED** on 2026-12-22 from `D:\dataxai` at `df14a4d`. The owner applied `validation.0001_initial` and `validation.0002_validation_integrity` to the local application database, and reports checking the Seller, Manager and Admin roles in the browser. Django and the frontend ran on Windows, with the worker in Docker. The database records show:

| Submission | File | Result | Wait before processing |
| --- | --- | --- | --- |
| `185dd69e` | `pk_presentation_v1_no_type_faults_manifest.csv` | Rejected with `missing_columns`. The file is a fault list, not sales data, so this is the correct result. | 61.40 s |
| `fc70715b` | `pk_presentation_v1.xlsx` | Succeeded, receipt sealed | 79.17 s |
| `4f57de33` | `pk_presentation_v1.xlsx` | Succeeded, receipt sealed | 0.26 s |

Both successful imports staged 73,432 rows in 2 batches, with 72,863 SAFE and 569 UNRESOLVED. These match the earlier runs of the same data. This check covers submission, processing and receipts. It does not run the Volume 5 validation command or the full test suite.

**Slow start, corrected.** The first two jobs waited because Django on Windows used `redis://cache:6379/0`. The name `cache` works only inside Docker, so the direct request to the worker failed and the recovery sweep started each job later. The local `.env` now uses `redis://127.0.0.1:6379/0`, and the third job started at once. `.env.example` explains the setting. Docker Compose sets its own address for the containers.

### Next decisions

- Remove the remaining worktrees after the column-mapping proposal is committed. It was previously an uncommitted edit in the 4.9 worktree and is now in the [roadmap](PROJECT_ROADMAP.md#2026-12-03--proposed-shop-specific-column-mapping-for-sales-imports), still as a proposal.
- Rebuild the worker image as a separate step before a worker needs Volume 5 code.
- Volume 6 remains closed until the owner authorizes it.

## 2026-12-22 — Security Gates 1 to 3

**IMPLEMENTED · TESTED · LOCALLY VERIFIED · FORMALLY OWNER ACCEPTED on 2026-12-23. Docker rollout and Linux CI NOT VERIFIED.**

A read-only review on 2026-12-16 found six security issues in the running setup. A recheck on 2026-12-22 found all six still open. The owner approved three gates the same day. The rules, limits and rollout steps are in [security settings](security-settings.md).

| Gate | Problem | Change |
| --- | --- | --- |
| Security Gate 1 | The login signing key in the local `.env` was the published sample. Both databases accepted network connections, and the main one used the default password. Debug mode had no network guard. | Django refuses published or missing secrets. The sample file is blank. Database ports are limited to this computer. The development server answers this computer only. A script replaces the secrets without printing them. |
| Security Gate 2 | Login attempts and uploads had no limit. | Failed logins are limited on the API and the admin page. Uploads are limited per user and stop when the disk is nearly full. |
| Security Gate 3 | Signing out did not cancel the login on the server. | Sign-out, renewal and password changes cancel old sessions. |

**Cause.** The README asked for a private key, but nothing enforced it. The code also had a built-in fallback key and Compose a fallback password.

**Accepted risk.** Redis has no password. It is published on `127.0.0.1` only.

### Evidence

Quick checks run by Claude on Windows on 2026-12-22 at the uncommitted change:

- 469 tests passed for `accounts`, `core` and `submissions` on SQLite, with no failures.
- 78 Playwright tests passed. The live browser test also passed against Django with an in-memory database: login, renewal and server-side sign-out for all three roles.
- On a disposable PostgreSQL 16 container, since removed: the secrets script changed the password and the old one stopped working; the session migrations applied; 10 simultaneous uploads with a limit of 3 gave exactly 3 accepted. The `accounts` tests and the new upload-limit tests passed there. 11 older submission list tests could not run on PostgreSQL, because their shared test data breaks the existing completion-proof trigger. That is a limit of those tests and not of this change.
- Ruff, Black, isort, TypeScript and Prettier were clean. Django reported no model changes without a migration.

Owner runs on Windows at the same code, before it was committed:

- **Full suite, 2026-12-22 (ended 23:29).** The console output was not saved. Pytest's saved cache lists 2,740 tests and 4 that did not pass: the three tests in `test_ingestion_sources_postgres.py`, and `test_only_aggregate_counts_enter_the_summary_and_digest` in the validation app. The passed and skipped counts are not recorded.
- **Rerun of those 4 tests, 2026-12-23.** 4 passed in 38.75 seconds, with `TEST_SOURCE_DATABASE_URL` set to the CI value.
- **Likely causes, not confirmed.** The source tests need that setting, which was probably missing in the full run. The validation test has a 180-second limit that keeps counting while the laptop sleeps, and Windows recorded a sleep from 23:02 to 23:08 that evening. No validation or ETL code changed.

**NOT VERIFIED:** one uninterrupted full run without failures, Linux CI, the rollout on the real `dataxai` database and containers, the rebuilt worker image, and whether another device could reach the databases before the change. No independent review has been done.

### Git

The work was prepared on `fix/security-settings` in the temporary worktree `D:\dataxai-security-settings`. It is based on `11eae9c` (`docs/single-workspace`), which has since merged through PR #30 at `aefacd8`. The live site runs from `D:\dataxai`, so a separate folder was needed.

## 2026-12-24 — Security rollout and worker rebuild

**LOCALLY VERIFIED · POSTGRES VERIFIED · DOCKER VERIFIED** on the owner's computer. This entry supersedes the pending items in the [22 December security record](#2026-12-22--security-gates-1-to-3).

### Git and CI

- [PR #31](https://github.com/MianArslan09/DataXAi/pull/31) merged Security Gates 1 to 3 into `main` at `a7413cc` on 2026-12-23. It contains `7ef07eb` (code) and `ec5ffd2` (documents).
- Linux CI passed on [the PR revision](https://github.com/MianArslan09/DataXAi/actions/runs/51340714582) and on [`main`](https://github.com/MianArslan09/DataXAi/actions/runs/51340747057): lint, the full test job with PostgreSQL and the Docker build. The frontend checks passed for both revisions too.
- The PR was merged before its CI finished. The checks passed afterwards.

### Rollout, 2026-12-23

The owner ran the [rollout steps](security-settings.md#5-rollout-on-the-owners-computer). Claude checked the result:

- The signing key and the database password are private. The old default password is refused.
- Ports 5432, 5433 and 6379 are published on `127.0.0.1` only. A connection through this computer's own network address was closed.
- All 12 `token_blacklist` migrations are applied, and the existing users and submissions are still there.

### Live checks

Claude used two temporary accounts, a Seller and a Manager, with the owner's agreement. The first run used the website in a browser, with direct API calls for the login limit and the refused tokens. The second used the API only, after the worker was rebuilt.

| Submission | File | Worker image | Processing time | Result |
| --- | --- | --- | --- | --- |
| `ae68ecff` | `pk_presentation_v1.xlsx` | 12 December | 2 min 20 s | Succeeded, receipt sealed |
| `dea05b1f` | `pk_presentation_v1.csv` | 24 December | 1 min 44 s | Succeeded, receipt sealed |

Both staged 73,432 rows, with 72,863 SAFE and 569 UNRESOLVED, as in earlier runs. Both started in under a second.

- **Login renewal.** The browser stayed signed in past 5 minutes and renewed its access token by itself. This closes the open item from Volume 10a.
- **Sign-out.** All 5 sessions in the first run were cancelled on the server. A cancelled or already used refresh token was refused.
- **Login limit.** The 11th wrong password was refused with `429 login_limited`. The correct password was refused too while the block lasted.
- **Permissions.** The Seller's request to start processing was refused with 403.

The temporary accounts `tmp_check_seller` and `tmp_check_manager` are switched off. They stay in the database because the two test submissions belong to them.

### Worker image and disk space, 2026-12-24

- The worker image was rebuilt from `a7413cc` (image `fa1528bbdd8f`). Its application code matches `main`, and it contains no `.env` file. Python, pandas, numpy and openpyxl kept their versions, and the ETL modules it already had are unchanged.
- The previous image is kept as `dataxai-worker:before-security`. The older `w0` image was deleted with the owner's approval.
- The build left 3.6 GB free on C:. After clearing Docker's build cache and shrinking its storage file from 46.9 GB to 35.2 GB, 21 GB was free. The database counts, images and volumes were the same before and after, and the whole database could be read.
- A backup made just before the second test import is in `D:\DataXAi-Archive\db-backups`.

### Not verified

- Upload limits and the low-disk answer on the live site. Automated tests cover them.
- The hourly clean-up of expired login records. The worker has the job, but no run has been observed.
- Access from another device on the network.
- An independent review of the security changes.

## 2026-12-25 — Validation API and screens accepted

M Arslan Ahmad formally accepted the validation API and live screens on 2026-12-25 ("I accept it"). The contract is [`validation-api-v1`](validation-api.md).

**IMPLEMENTED · TESTED · LOCALLY VERIFIED · DOCKER VERIFIED · POSTGRES VERIFIED** for the scope below, on throwaway databases.

### What it adds

- The Manager can start validation for a sealed import, follow its progress and read the result on the Validation Findings page.
- The Manager sees the flagged rows with their original values. The Admin sees totals only. The Seller has no access. Customer IDs are never sent to the browser.
- One new table (`validation.0003`), four endpoints and a worker job. The engine, `rules-v1.1` and its thresholds are unchanged.

### Git and CI

- [PR #33](https://github.com/MianArslan09/DataXAi/pull/33) merged the work into `main` at `1b54486`. It contains `6123136` (code) and `7cc2928` (documents).
- The backend CI passed on [`main`](https://github.com/MianArslan09/DataXAi/actions/runs/51766742026), and the frontend CI passed on the same commit.

### Evidence

Claude ran these checks on 2026-12-24 and 2026-12-25, before the commit:

- Full suite: 2,789 tests, 2,746 passed, 43 allowed skips and 0 failed.
- Browser: 83 Playwright tests passed, 5 of them new. They use fixture responses.
- Live run on a separate Docker stack: the CSV and Excel demo files, 73,432 rows each, gave the same counts: 1,195 flagged by R01 to R06, 967 held and 341 possible repeats.
- The worker was stopped during the Excel validation. The request failed with `worker_lost` after 108 seconds, and the retry completed with the same counts.

Section 7 of the [contract](validation-api.md#7-evidence) has the details. The logs are in `D:\DataXAi-Archive\validation-api-2026-12-25`.

### Known limit

After a worker stops during a validation, the retry waits for the engine's 10-minute lease to end. In the live check it started about 11 minutes after the stop.

### Not verified

- The migration and a validation run on the owner's `dataxai` database.
- A worker image rebuilt with this code.
- An independent review.

Volume 6 remains closed.

## 2026-12-25 — Standard Sales Format step S1.1 accepted

**IMPLEMENTED · TESTED · LOCALLY VERIFIED · POSTGRES VERIFIED · FORMALLY OWNER ACCEPTED on 2026-12-25. Linux CI NOT VERIFIED. Git integration pending.**

On 2026-12-24 the owner approved the plan for the DataXAi Standard Sales Format and its import mapping, in five steps (S1.1 to S1.5), together with its decisions. This supersedes the "Proposed" status of the [3 December roadmap proposal](PROJECT_ROADMAP.md#2026-12-03--proposed-shop-specific-column-mapping-for-sales-imports). The owner authorized S1.1 the same day and accepted it on 2026-12-25 ("Accept S1.1"). The contract is in [import-mapping-contract.md](import-mapping-contract.md).

### What was accepted

S1.1 lets the ETL read a CSV or XLSX file that uses the shop's own column names, through a confirmed mapping passed in as a plain object. It adds no API, screen, profile, database record or migration.

- `apps/etl/column_mapping.py` (new) defines the `column-mapping-v1` mapping. It holds the exact confirmed header, the shop column for each Standard Format field, the fields declared "not supplied", the "use the name as the code" choice, a version and a SHA-256 digest. It refuses missing, unknown, repeated or oversized parts.
- The CSV and Excel readers and the snapshot CSV check take an optional mapping. A mapped file must have exactly the confirmed header, in the same order, on every selected sheet. Mapped CSV cells are read as text. Only mapped columns are staged, chosen by position, under the eight internal names. The optional fields `unit`, `order_status`, `discount`, `city` and `payment_method` become extra columns. Country is always blank for mapped files.
- `CsvScope` and `ExcelScope` gain `mapping=None` as their last field. Unmapped files keep `file-parser-v1` byte for byte. Mapped files use `file-parser-v2`, which stores the mapping, its version and its digest in the bound recipe. Binding verification rebuilds the mapping from the stored recipe, so a retry or recovery uses its own mapping.
- `CANONICAL_COLUMNS`, SER-v1, `AliasMapper`, `row-key-v1`, `interpretation-v2`, contract C8 and `rules-v1.1` are unchanged.

### Evidence

- **Before the change.** On 2026-12-24, before changing any code, Claude recorded the recipe text, the fingerprints of all 11 staged batches and their row-key digests for the existing fixtures at `main` `a7413cc`. After the change all of them matched. The record is in `D:\DataXAi-Archive\import-mapping-s1.1\`, outside Git, and the same values are pinned in `test_column_mapping.py`.
- **Quick checks by Claude, 2026-12-24, Windows, SQLite.** 431 passed with 1 allowed skip, across the new tests and the reader, snapshot, row-key and upload-worker tests. Ruff, Black, isort and the whitespace check passed.
- **Runs by Claude at the owner's request, 2026-12-25, Windows.** PostgreSQL was required (`DATAXAI_REQUIRE_STAGING_POSTGRES=1`), and `TEST_SOURCE_DATABASE_URL` used the CI value. The logs are in the owner's Downloads folder (`s1.1-*`).

| Check | Result |
| --- | --- |
| Focused run: `test_column_mapping.py`, `test_column_mapping_postgres.py`, `test_ingestion_completion.py`, `test_source_snapshots.py` | 171 passed, 1 allowed skip (POSIX directory fsync), 61 s |
| Full suite | 2,818 collected: 2,775 passed, 43 allowed skips, 0 failures, 0 errors, in 26 min 40 s |
| Skip checker with `ci/allowed_skips_windows.txt` | RESULT: PASS |
| `manage.py check` and `makemigrations --check --dry-run` | No issues; no changes detected |

The full suite includes the 78 new tests: 73 without a database and 5 on PostgreSQL. It also includes the Security Gate code merged through PR #31. It ran that code together with the uncommitted S1.1 change, so it is not a run of `a7413cc` alone.

**Review.** Self-review by Claude only. No independent review was done for this step.

### Limits

- Nothing passes a mapping yet. The upload worker still builds unmapped scopes, so live imports behave as before. Saving mappings, the preview and the API are S1.2.
- Until S1.2, a mapping refusal reaching the worker would be reported as `malformed_source`.
- A mapped CSV is staged as text, by decision. A canonical CSV is still read with inferred types, so the same data can stage differently in the two forms. For example, a code column holding only `00123` and `00456` becomes the numbers 123 and 456 in a canonical CSV, but keeps its leading zeros in a mapped one. S1.1 compares mapped layouts with each other, not with a canonical-header file.
- PostgreSQL sources still need the canonical column names.
- Title rows above the header and separate date and time columns (S1.4) are not covered, and neither is a shop's own return convention (S1.5).
- Linux CI and the live Docker worker are NOT VERIFIED for this change.

### Git

The work is uncommitted on `feat/etl-import-mapping`, created from `main` at `a7413cc`. The owner approves the separate code and documentation commits, the push and the PR.

## 2026-12-25 — Standard Sales Format step S1.2 accepted

**IMPLEMENTED · TESTED · LOCALLY VERIFIED · POSTGRES VERIFIED · FORMALLY OWNER ACCEPTED on 2026-12-25. Linux CI NOT VERIFIED. DOCKER NOT VERIFIED. Not live.**

The owner accepted step S1.2 on 2026-12-25 ("Accept S1.2, commit it locally, continue"), including the additions to contract `api-10a-v1` listed below. Before S1.2 the owner chose: the same branch as S1.1, with one local commit per stage and one PR after all stages (this replaces the earlier "own new branch" note for S1.2); a new read-only ETL service; at most 20 preview rows of mapped columns, kept until processing starts; and only the Seller creating import sources and confirming mappings. The contract is [import-mapping-contract.md](import-mapping-contract.md) §10.

### What was accepted

- **Records and migration.** `submissions/0002_import_mapping` adds `ImportSource`, `SubmissionJob` (one header inspection per sourced submission, and previews) and `MappingVersion` (never changed after it is saved). `Submission` gains its import source, confirmed mapping version and chosen worksheets; `Execution` gains the mapping version the Manager approved. No ETL model or migration changed.
- **Read-only ETL service.** `apps/etl/import_preview.py`: `inspect_file`, `preview_file` and `count_prefix_c_orders`. They read through the accepted snapshot custody and readers and write nothing to the database. This is the fourth group of ETL services the submissions app uses.
- **Flow.** The Seller creates an import source, uploads a file for it, sees the header with suggestions, asks for a preview and confirms it with the stated facts (heading row 1, unit price is the selling price, return convention, PKR, Asia/Karachi, DMY). The Manager approves by starting processing with the mapping's digest; starting removes the preview's sample rows. The worker reads the file through the approved version (`file-parser-v2`). The Admin reads everything. Files without an import source behave exactly as before.
- **`pk-retail` profile, version 1.** `DMY`, `Asia/Karachi`, `PKR`, non-product list `DELIVERY`, `COD-FEE`. Added to the processing profiles and the validation registries, with pinned digests. No existing entry changed.
- **Order numbers starting with `C`.** Refused at confirmation when they appear in the preview, and checked in the whole file by the worker before binding (`order_id_prefix_c`), unless the shop declared `INVOICE_PREFIX_C`.
- **Contract `api-10a-v1` additions (owner accepted).** Endpoints M1 to M6; S1 takes an optional `import_source`; E1 takes `mapping_digest` for a sourced submission; S2 and S3 gain `import_source`, `mapping_state`, `mapping` and `selected_sheets`; new error codes; new CONTENT failure codes `mapping_mismatch` and `order_id_prefix_c`; the `unsupported_profile` message is now "The profile is not supported." Two pinned Volume 10a tests were extended for these additions. Details: [backend-api-integration.md](backend-api-integration.md#import-mapping-endpoints--s12-2026-12-25).

### Evidence

All runs on Windows on 2026-12-25 at the uncommitted change on `feat/etl-import-mapping` (base `e0a0223`). Logs are in the owner's Downloads folder (`s1.2-*`).

| Check | Who | Result |
| --- | --- | --- |
| Focused run with PostgreSQL required: all submissions tests, `test_import_preview.py`, `test_column_mapping.py`, `test_column_mapping_postgres.py`, `test_source_profile_characterization.py`, `test_registries.py` | Claude | 532 passed, 0 failures, 0 skips |
| `test_import_mapping_postgres.py`: a confirmed mapping processed end to end by the real worker with `file-parser-v2`; a canonical file still `file-parser-v1`; database rules | Claude | 3 of 3 passed |
| Full suite, PostgreSQL required | Owner | 2,921 collected: 2,878 passed, 43 allowed skips, 0 failures, 0 errors, in 52 min 51 s |
| Skip checker with `ci/allowed_skips_windows.txt` | Claude, on the owner's results file | RESULT: PASS |
| `manage.py check`, `makemigrations --check --dry-run`, Ruff, Black, isort, whitespace | Claude | Clean on the final code |

The full suite ran from 17:14 to 18:07; the Windows power log shows the laptop first entered standby at 18:42, after the run. It took twice as long as S1.1 because twelve tests that use the separate source database each waited about two minutes longer than in S1.1; all of them passed. The cause of that wait was not established. One existing PytestWarning (`record_property` with `xunit2`) also appeared in S1.1.

**Defect found during testing.** PostgreSQL refused the confirmation step's row lock (`FOR UPDATE` on the nullable side of a join), which SQLite had allowed. Fixed by locking only the submission row; the PostgreSQL tests cover it.

**Review.** Self-review by Claude only. No independent review was done for this step.

### Limits

- Not live. The Docker worker image does not contain this code, and `submissions 0002` is not applied to the owner's database. Both are S1.3 steps that need separate owner approval.
- The preview is a 20-row sample. Apart from the whole-file `C` check, problems in later rows show only when the file is processed. The `C` check reads the file one extra time.
- A Seller can still choose a column of names as `customer_id`; only phone-like labels and values are caught.
- Preview rows of a submission that is never started are kept.
- A reused mapping version keeps the preview it was first confirmed from.
- The sweep's removal of late preview rows is tested on SQLite only.
- Title rows, separate date and time columns (S1.4) and the return convention in validation (S1.5) are not covered. Screens are S1.3.
- Linux CI is NOT VERIFIED.

### Git

On the owner's instruction, S1.2 is committed locally on `feat/etl-import-mapping` in one code commit and one documentation commit, after the two S1.1 commits. Nothing is pushed. The push and the single PR follow after the later stages, each with the owner's approval.

## 2026-12-26 — Standard Sales Format step S1.3 accepted

M Arslan Ahmad formally accepted step S1.3 on 2026-12-26 ("Accept S1.3"): the import mapping screens, the order sheet and the live run. **IMPLEMENTED · TESTED · LOCALLY VERIFIED · POSTGRES VERIFIED · DOCKER VERIFIED** on Windows. Linux CI is NOT VERIFIED. Details are in [`import-mapping-contract.md`](import-mapping-contract.md) §11.

### What was accepted

- Seller screens to choose or add a shop layout at upload, match columns, preview and confirm; a Manager screen that shows the confirmed mapping and starts with its digest.
- The DataXAi order sheet in CSV and Excel, holding only a heading row that the suggestions match completely.
- The merge of `main` into `feat/etl-import-mapping` (`6d9071a`), which brings in the validation API (PRs #33 and #34).

### Rollout on the owner's computer

| Step | Result |
| --- | --- |
| Backup, 2026-12-25 | `D:\DataXAi-Archive\db-backups\before-import-mapping-20261225.dump`, 28,503,095 bytes, readable by `pg_restore --list` (307 entries); SHA-256 in `SHA256SUMS.txt`. A test restore is NOT VERIFIED. |
| Worker image, 2026-12-25 | Rebuilt as `53e56ccec43c` from the working tree; its 301 Python files match it, libraries unchanged, no `.env`. The previous image is kept as `dataxai-worker:before-import-mapping`. |
| Migrations, 2026-12-26 | The owner applied `submissions 0002` and `validation 0003` from the Docker worker and restarted it. The worker registers `submissions.process_job`, `validation.process_request` and `validation.sweep`. |
| Live run, 2026-12-26 | An invented 10-row shop CSV with its own column names sealed 10 received, 10 staged, 9 SAFE, 1 UNRESOLVED. |

### Evidence

| Check | Who | Result |
| --- | --- | --- |
| Full suite, 2026-12-26 | Owner | 2,968 tests: 2,925 passed, 43 skipped, 0 failed, 0 errors (59 min 25 s) |
| Skip checker (Windows list) | Claude, on the owner's report | PASS, all 43 skips allowed |
| Browser suite, after the last fix | Owner | 88 passed |
| Focused run after the merge, 2026-12-25 | Claude | 562 passed with PostgreSQL required |

### Defect found in the live run

The preview page went blank on the first UNRESOLVED row, because the backend sends no interpreted values for such a row and the screen read them anyway. The test fixtures had used invented values, so the browser tests missed it. Fixed on 2026-12-26; the fixtures now follow the backend.

### Review

Self-review only. No independent review of S1.3.

### Limits

- The preview API sends customer ID values to the browser; the screen hides them. A backend fix awaits the owner's decision.
- The template is the default layout at upload; a second upload of a layout is filled from the suggestions, not the earlier mapping.
- A live validation run on the owner's database is NOT VERIFIED.

### Git

Local commits on `feat/etl-import-mapping`, not pushed. Push and the single pull request wait for the owner's approval after the remaining stages.

## 2026-12-26 — Standard Sales Format step S1.5 accepted

M Arslan Ahmad formally accepted step S1.5 on 2026-12-26 ("Accept S1.5 and commit"), after approving its design with decisions D1 to D4 as recommended. **IMPLEMENTED · TESTED** by Claude's quick checks on Windows. **POSTGRES NOT VERIFIED; full suite NOT VERIFIED; Linux CI NOT VERIFIED.** The owner chose not to rerun the suite locally and to rely on CI for the pull request. See the [design and implementation notes](validation-rules-v1.2-design.md).

### What was accepted

- `rules-v1.2` changes only R06. Which rows count as returns follows the return convention confirmed with the mapping: `NEGATIVE_QUANTITY` is never flagged, `NO_RETURNS` flags a negative quantity, `STATUS_COLUMN` reads the word list `return-status-v1`, and `INVOICE_PREFIX_C` keeps the `rules-v1.1` decision. Template files keep `INVOICE_PREFIX_C`.
- Each run pins `return_convention`; a mapped import must name it. The worker takes it from the mapping the import was read with.
- `rules-v1.1` is retired. Its results are reported as outdated and can be replaced.
- The confirmation screen lists the return words, and the validation screen explains the two new reasons.

### Evidence

| Check | Who | Result |
| --- | --- | --- |
| `test_return_conventions`, `test_row_checks`, `test_registries`, `test_runs` | Claude | 120 passed |
| `test_jobs` | Claude | 15 passed |
| Browser specs `import-mapping`, `validation-api` | Claude | 10 passed |
| Ruff, Black, isort, `tsc`, Prettier | Claude | Clean |
| PostgreSQL tests, full Python suite, full browser suite | — | NOT VERIFIED |

### Review

Self-review only. No independent review.

### Limits

- The changed PostgreSQL tests (`test_dataset_postgres.py`, `test_import_mapping_postgres.py`) have not run.
- Not live. The worker image still runs the earlier code, and a rebuild is a separate owner-approved step. No migration is needed.
- The status word list is English only.

### Git

Local commits on `feat/etl-import-mapping`, not pushed. S1.4 is deferred until a real shop file needs it. Next: push and the single pull request, each with the owner's approval.

## 2026-12-29 — Standard Sales Format step S1.6 accepted

M Arslan Ahmad formally accepted step S1.6 on 2026-12-29 ("Accept S1.6 and commit it locally"). It was built on 2026-12-27 to close the format before Volume 6. **IMPLEMENTED · TESTED** by Claude's quick checks on Windows. **POSTGRES NOT VERIFIED; full suite NOT VERIFIED; Linux CI NOT VERIFIED; not live.** See the [contract, section 12](import-mapping-contract.md#12-closing-the-format-step-s16).

### What was accepted

- **Sales channel.** Each import source records POS, WhatsApp, Instagram or another channel, chosen by the Seller. This was in the plan approved on 2026-12-24 and was missed in S1.2 and S1.3. Older sources read as "Not stated".
- **Customer IDs.** Previews no longer store them or send them to the browser. Imported rows are unchanged.
- **Layout choice.** The upload screen preselects nothing, and uploading waits for a choice.
- **Three layouts from UCI sales.** `scripts/make_uci_shop_layouts.py` writes the same 316 public UCI rows as a POS, a WhatsApp and an Instagram file. The sales are real public data; the layouts are simulated. No real shop file is available yet.

### Evidence

| Check | Who | Result |
| --- | --- | --- |
| All submission tests that need no PostgreSQL | Claude, 2026-12-27 | 407 passed |
| Browser suite | Claude, 2026-12-27 | 89 passed |
| Three UCI layouts read through their mappings | Claude, 2026-12-27 | 316 of 316 rows SAFE in each; same sales, units and value |
| Ruff, Black, isort, `tsc`, Prettier, migration drift | Claude, 2026-12-27 | Clean |
| PostgreSQL tests, full Python suite, Linux CI, live run | — | NOT VERIFIED |

Self-review only. No independent review.

### Limits and rollout

- Migration `submissions 0003_sales_channel` is not applied. Until it is, this code's import pages fail on the owner's database. Order: back up, rebuild the worker, apply the migration, then open the website.
- The limits that stay open are listed in section 12.5 of the contract. A returned status with a positive quantity is only flagged, so Volume 6 must repair or hold it before publication.
- The UCI layout files are for testing imports only. `pk-retail` reads their pound prices as PKR.

### Git

Local commits on `feat/etl-import-mapping`, not pushed. S1.4 stays deferred, so Stage 1 is not described as fully complete. Next: push, one pull request for S1.1 to S1.6, merge, rollout and a live import of the three files, each with the owner's approval. Volume 6 is not authorized yet.

## 2026-12-29 — Format branch pushed and one code folder

The owner approved the push ("yes push it"). `feat/etl-import-mapping` is on GitHub at `d8d87fd`, 11 commits ahead of `main` at `bb21877`. This supersedes the "not pushed" notes for S1.1 to S1.6. The pull request, Linux CI, merge and rollout are pending.

**One code folder.** `D:\dataxai` is the only checkout. The leftover worktree `D:\dataxai-validation` was removed at the owner's request. It had no unsaved changes, and its branch `docs/validation-acceptance` is kept and is fully in `main` (PR #34). The recovery and backup branches and the stash were not touched.

These folders on drive D hold data, not code. Keep them:

| Folder | Holds |
| --- | --- |
| `D:\dataxai-runtime` | Uploaded sales files used by the website and the worker, an early database backup, and the Great Expectations test environment |
| `D:\DataXAi-Archive` | Evidence, reviews, database backups and test files |
| `D:\DataXAi-Data` | The generated demo dataset |
| `D:\DataXAi-Snapshots`, `D:\DataXAi-Activation` | Files from the owner's Windows ETL runs |

`.gitignore` now covers the owner's `_local_archives/` folder and the Vite cache, and the README describes the current state.

## 2026-12-30 — Standard Sales Format merged, live and closed

**The format stage is closed, with S1.4 deferred.** On 2026-12-30 the owner approved writing this closing record ("Yes, write it"). S1.1, S1.2, S1.3, S1.5 and S1.6 are IMPLEMENTED, TESTED, LOCALLY VERIFIED, POSTGRES VERIFIED and DOCKER VERIFIED. S1.4 (title rows, and separate date and time columns) is DEFERRED until a real shop file needs it. This supersedes the pending statements of 2026-12-26 and 2026-12-29.

### Merge and CI

[PR #35](https://github.com/MianArslan09/DataXAi/pull/35) merged on 2026-12-29 at `725359f`. The first CI run failed in the main test job. Two PostgreSQL tests asked validation to read an import made with a temporary version that they had not registered, and validation correctly refused it. The mistake was in the tests; no application code changed. Commit `608cc32` fixed it.

| Check | Run by | Result |
| --- | --- | --- |
| Validation and submission tests, PostgreSQL | Owner, Windows, 2026-12-29 | 806 passed, 0 failed, 0 skipped |
| Full suite with PostgreSQL and the skip check | Linux CI on `608cc32` | Passed |
| Lint, Docker build, frontend and browser tests | Linux CI on `608cc32` | Passed |
| CI and frontend CI on `main` | Linux CI on `725359f` | Passed |

### Rollout on the owner's computer, 2026-12-29

1. Database backup `before-sales-channel-20261229.dump` in `D:\DataXAi-Archive\db-backups` (32,274,035 bytes, SHA-256 starts `c3bf7d3c`). It was read from start to end without errors; it was not restored.
2. New worker image `612f4febc8a4`. The previous image `53e56ccec43c` is kept as `dataxai-worker:before-sales-channel`.
3. Migration `submissions 0003_sales_channel` applied from the Docker worker. No migrations are waiting.

### Live import of the three UCI layouts, 2026-12-30

The owner signed in as the Seller and the Manager. Claude worked the screens in the browser. Section 12.7 of the [contract](import-mapping-contract.md) has the details.

| File | Channel | Rows | SAFE | UNRESOLVED | Receipt starts |
| --- | --- | --- | --- | --- | --- |
| `pos-export.xlsx` | POS | 316 | 316 | 0 | `ece8e7ba` |
| `whatsapp-orders.csv` | WhatsApp | 316 | 316 | 0 | `34058b27` |
| `instagram-orders.csv` | Instagram | 316 | 316 | 0 | `d82e7fe8` |

A read-only check of the stored rows found the same 316 sales in all three imports, and no phone numbers or other unselected columns.

### Limits

- No real shop file has been tested. The sales are public UCI data, the layouts are simulated, and pound prices are read as PKR. Never use the three "UCI test" imports for forecasting.
- SAFE means the values were read. Validation was not run on these three imports.
- Section 12.5 of the contract lists what is not built. A returned status with a positive quantity is still only flagged.
- Self-review only. No independent review.

### Next

A one-page plan for Volume 6 (auto-healing and quarantine), for the owner to approve before any code. Volume 6 is not authorized yet.
