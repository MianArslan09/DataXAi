# DataXAi React frontend

The live presentation uses one configured business with Admin, Manager and Seller accounts. Use [Django sales import mode](#django-sales-import-mode) for real imports and receipts. The [integration plan](docs/INTEGRATION.md#single-business-presentation-scope) lists the next account-management work and the proposed thesis wording.

The separate Chapter 4 prototype runs independently of Django, PostgreSQL, Redis and Celery. The interface uses React, TypeScript, Vite, bundled Inter fonts and Lucide icons.

## Run locally

Use Node.js 22.12 or later and npm. Open PowerShell at the root of the frontend integration checkout. Run `npm.cmd ci` inside `frontend` for an initial install if dependencies are missing. For a [live presentation](#django-sales-import-mode) use the configured Django server and worker.

```powershell
Set-Location .\frontend
$env:VITE_DATA_MODE = 'api'
npm.cmd run dev
```

Open the URL printed by Vite and sign in with a Django account.

## Explore the demonstration

To review the separate prototype, start Vite from the same `frontend` directory in another PowerShell session.

```powershell
$env:VITE_DATA_MODE = 'demo'
npm.cmd run dev -- --port 5174
```

Choose **Admin**, **Manager**, or **Seller**, then **Sign in**. Each role button fills in a fictional username and password. Sign out in the sidebar to switch roles.

The historical prototype includes fictional businesses and account reassignment for the original interface studies. These controls exist only in demo mode. Multi-business operation is a future enhancement.

| Role | What to try |
| --- | --- |
| Admin | Create an account, search the user directory, change a business assignment, or toggle the evidence reminder in System Configuration. The new account can sign in during the same browser session. |
| Seller | Submit the name of a CSV or XLSX file and inspect its status. Open the forecast details for historical and predicted weekly units, customer spending for 90-day estimates, or the explanation for a recorded repair. |
| Manager | Open an incoming submission, request processing, queue it, start the simulation, then complete it or simulate failure. Inspect quarantine evidence, choose one of the three decisions, and confirm or cancel. |

All three role presets use the fictional password `DataXAi-demo`. The Admin account has organisation scope. The primary Manager and Seller accounts share **Lahore Homewares**. Sign in as `bilal` or `noor` with the same password for an Indus Textiles Manager or Seller. Cedar Stationery has no seeded submissions. Reassigning a demo account takes effect on its next sign-in.

A tab holds one in-memory demonstration. Signing out preserves local workflow changes for the next role in that tab. Reloading the page resets the fixtures and the login. A demo session expires after 30 minutes. File selection reads the filename only. New submissions have an unknown row count. The processing controls advance a deterministic simulation clock and preserve receipt, execution, and completion as distinct states.

## Invoice and analytics

The Manager queue starts before a decision on `DEMO-INV-042`. The Seller explanation is an independent post-commit demonstration snapshot of the same invoice. The original line is three Ceramic Mugs at £40 each (£120). Order confirmation OC-1042 supports £4 per unit (£12). The historical difference is −£108. Both snapshots keep the original evidence. The direct weekly sales contribution remains three units. The 90-day spending prediction for this repair is marked **Not Yet Recomputed**.

The Seller dashboard predictions are separate, dated example outputs. Changing the optional Groq response on the explanation screen exercises loading, available, unavailable, and failed states while keeping the template and recorded facts visible.

## Django sales import mode

If needed, initialise `.env.local` from `.env.example` in **frontend**. Set `VITE_DATA_MODE=api` and point `DJANGO_ORIGIN` at a running local Django server, then restart Vite. The development and preview servers proxy same-origin `/api` requests. A separately hosted production build needs an equivalent same-origin route to Django. Vite reads the data mode at build time.

Use Django from the backend API integration branch with the owner's prepared application database and activated worker. Sign in as a Seller to upload a supported CSV or XLSX file using the `pk-presentation` profile. A Manager opens the submission and selects **Start processing**. Sellers can revisit their own submissions. Admin has read-only import access. The screen reads progress from the execution endpoint and the final counts from its sealed receipt.

The browser keeps credentials in memory. After a page refresh, sign in again to reopen the same authorised submission. The `contract-preview` test build disables the Django proxy and uses intercepted responses. The [November integration inventory](docs/INTEGRATION.md) records the earlier authentication-only baseline.

## Verification and Chapter 4 figures

- [Eight figures and reproduction instructions](docs/FIGURES.md)
- [Verification evidence and changed-file inventory](docs/VERIFICATION.md)

```powershell
npm.cmd run build
npm.cmd run format:check
npm.cmd test
```

Playwright uses locally installed Chrome at its standard Windows location when available. Otherwise install its Chromium browser with `npx.cmd playwright install chromium`. Set `PLAYWRIGHT_CHANNEL` to select another installed supported channel. The default suite runs on loopback ports 4187 and 4188 and uses isolated browser contexts. Enable the optional live Django test and figure export as described in the verification report.
