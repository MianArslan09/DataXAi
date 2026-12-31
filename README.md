# DataXAi

**Auto-heal ETL Pipelines & Predictive Analytics Platform for Pakistani E-Commerce SMEs**

Final Year Project — BS Software Engineering, National University of Modern Languages (NUML), Faisalabad Campus.

The project aims to detect eight classes of data-quality faults in e-commerce pipelines, repair eligible records, quarantine unresolved cases, and use cleaned data for demand forecasting and customer lifetime value estimation. The [engineering handbook](docs/handbook/) describes the design.

**Team:** M Arslan Ahmad ([@MianArslan09](https://github.com/MianArslan09))
**Supervisor:** Mr. Usama Shahzore, Dept. of Software Engineering, NUML Faisalabad

## Dataset

Real ETL development uses the actual UCI Online Retail II dataset, not a synthetic substitute. Place it at:

```
data/online_retail_II.xlsx
```

(gitignored - ~44MB, two sheets: `Year 2009-2010`, `Year 2010-2011`, 1,067,371 rows combined). Get it from the [UCI ML Repository](https://archive.ics.uci.edu/dataset/502/online+retail+ii). Automated tests instead use a small, real-row-derived fixture at `apps/etl/tests/fixtures/online_retail_ii_sample.csv` - see that folder's README for exactly which rows and why.

**Two separate databases, do not confuse them:** `DATABASE_URL`/`POSTGRES_*` is DataXAi's own application/warehouse database (Django ORM). `SOURCE_DATABASE_URL` is a distinct upstream/source database that M1 reads *from* (SQLAlchemy) - it simulates an SME's own existing system and must never be the same connection as the app database.

## Quick Start

```bash
git clone https://github.com/MianArslan09/DataXAi.git dataxai && cd dataxai
cp .env.example .env          # set DJANGO_SECRET_KEY, POSTGRES_PASSWORD and the other blank values
docker compose up -d --build
docker compose exec web python manage.py createsuperuser
```

Django refuses to start with a missing or sample secret key. See [security settings](docs/security-settings.md).

Then visit:
- `http://localhost/api/health/` — should return `{"status": "ok", "database": true}`
- `http://localhost/admin/` — Django Admin

## Local development without Docker

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements/dev.txt
export DJANGO_SETTINGS_MODULE=config.settings.dev
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver
```

Requires a local PostgreSQL 16 and Redis 7 instance — see `.env.example` for the expected connection variables, or just use `docker compose up db cache` and point `dev.py` at those.

## Daily use on Windows

For a computer where DataXAi is already set up. The databases and the worker run in Docker; the website runs in two PowerShell windows. The containers do not restart by themselves after Docker or the computer is shut down.

1. Open Docker Desktop, then start the databases and the worker:

   ```powershell
   docker start dataxai-db-1 dataxai-source_db-1 dataxai-cache-1
   docker start dataxai-worker-1
   ```

2. Start the server from the project folder:

   ```powershell
   .\dataxaienv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
   ```

3. In a second window, start the screens from the `frontend` folder:

   ```powershell
   npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
   ```

4. Open `http://127.0.0.1:5173` and sign in. Refreshing the page signs you out.

The [frontend README](frontend/README.md) covers first-time setup of the screens.

## Tech Stack

The integrated frontend uses React 19, TypeScript and Vite. Its demo provider drives eight Admin, Manager and Seller views. API mode connects sign-in, sales file uploads, column matching with a preview, Manager-started processing, sealed import receipts and data validation to Django. Frontend CI checks TypeScript and formatting, builds the production bundle, and runs Playwright regression and screenshot-evidence checks. See the [frontend README](frontend/README.md) and the [business API gap inventory](frontend/docs/INTEGRATION.md).

Backend stack and planned module dependencies:

Django 5.2 LTS · DRF 3.15 · PostgreSQL 16 · Redis · Celery · Great Expectations 1.0+ · Pydantic v2 · scikit-learn (Isolation Forest) · Facebook Prophet · XGBoost · `btyd` (BG/NBD) · Groq (`gpt-oss`) · Loguru · Docker Compose · Nginx · pytest · GitHub Actions

Full rationale for every choice — including three updates made after the original proposal (Django 4.2→5.2 LTS, Great Expectations 0.18→1.0+, `lifetimes`→`btyd`, and Groq's Llama 3 models→`gpt-oss`) — is in [`docs/handbook/volume-01-foundations.md`](docs/handbook/volume-01-foundations.md).

## Project Structure

```
dataxai/
├── frontend/            # React/TypeScript/Vite application on main (PR #13)
├── config/              # Django project package: settings/, celery.py, asgi.py, urls.py
├── apps/                # One app per module: core, accounts, warehouse, etl (M1),
│                         #   submissions (sales uploads), validation (M2). Not built yet:
│                         #   healing (M4), detection (M3), forecasting + clv (M5),
│                         #   nlp (M6), dashboard (M7)
├── research/             # Fault injector + C1-C5 evaluation harness - NOT a Django app
├── docker/               # Dockerfile (multi-stage) + Nginx config
├── requirements/         # base / ml / dev / prod, split by when each is needed
├── docs/handbook/         # The engineering handbook, volume by volume
├── .github/workflows/     # CI: lint -> test -> docker build
└── docker-compose.yml     # db, cache, web, worker, beat, nginx
```

## Status

As of December 30, 2026:

| Part | State |
| --- | --- |
| Import (Volume 4, Volume 10a) | On `main`. CSV and Excel uploads, processing in a Docker worker and sealed receipts |
| Validation (Volume 5) and its screens | On `main` |
| Sign-in and upload security | On `main` |
| Shop files with their own column names ([Standard Sales Format](docs/import-mapping-contract.md)) | On `main` |
| Auto-healing and quarantine (Volume 6) | Next. Being planned; the healing app holds only early groundwork |
| Forecasting, customer value, anomaly detection, chatbot | Not started. Their screens use demo data |

The shop file format has been tested with invented files and with public UCI sales in three simulated layouts (POS, WhatsApp and Instagram). On December 30 all three were imported on the running system and gave the same 316 sales. No real shop file has been tested. There is no direct connection to WhatsApp or Instagram; those orders go into the DataXAi order sheet.

In an import receipt, `SAFE` means a row was read and its date understood. It does not mean the sale is correct; validation checks that separately. See [project state](docs/PROJECT_STATE.md) for the evidence and [roadmap](docs/PROJECT_ROADMAP.md) for the remaining work.

## License

MIT — see [`LICENSE`](LICENSE). This project is released open-source per the proposal's Section 3.10 and SDG 17 alignment.
