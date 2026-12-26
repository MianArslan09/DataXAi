# Operating the DataXAi Validation Engine

A completed validation tells you which sales pass the checks for publication, product demand and customer value. It keeps the original sales intact. A completed run can still contain faults, holds and possible repeats. Review the report before making a business decision.

[Requirements](validation-engine-srs.md) · [Evidence](validation-gate-5.6-plan.md) · [Downstream contract](validation-volume-6-handoff.md)

## 1. Select the import

Use the **ingestion ID** from a sealed, complete CSV or Excel receipt. A submission ID, validation run ID or file path cannot identify the import for this command. Confirm the intended database and the receipt in the authorized environment before starting. The command can write validation records. It does not start ETL, set up a database or authorize publication.

| Check | What to look for |
| --- | --- |
| Runtime | The project interpreter, Django 5.2, the correct PostgreSQL application database and Great Expectations 1.25.0 in that interpreter. The command checks the installed GX version before requesting a run. |
| Source | The sealed file, interpretation evidence schema and one matching registered date profile. PostgreSQL is the application database. PostgreSQL-source imports are outside this gate. |
| Versions | Defaults are `rules-v1.1`, `thresholds-v1` and `etl-validation-handoff-v1`. The retired `rules-v1` preserves history. New requests for it are refused. C1 matches the converted stock code after trimming, with exact case. |
| Output | Choose a fresh JSON filename in an existing, private directory outside the repository. The file system must support hard links. The command refuses overwrites and publishes the finished file atomically. |

The import fixes the profile. A list option cannot change its timezone or repair a misbound profile.

| Bound profile | Default | Other permitted request |
| --- | --- | --- |
| `pk-presentation` v1, DMY, Asia/Karachi | Presentation list v1 | None |
| `uci-online-retail-ii` v2, Europe/London | UCI list v2 | UCI list v1 |

For a historical list comparison supply both `--list-profile uci-online-retail-ii` and `--list-version 1`. Changing the list can start a new, expensive run. The legacy UCI import has an unregistered date profile. Use the correctly sealed London import. Support for a registered legacy date evidence schema does not make the unconfigured UCI import valid.

## 2. Run once from Windows PowerShell 5.1

This example is for an **already configured** administrative session pointing at the approved application database. It does not load credentials, select a database, install packages or run migrations. Confirm the target first. The command is separate from Gate 5.5 benchmarking. Do not start another validation while collecting benchmark timings.

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $python = 'D:\dataxai\dataxaienv\Scripts\python.exe'
    $repo = 'D:\dataxai-volume-5-gate-5.5'
    $id = [guid](Read-Host 'Sealed ingestion ID')
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss-fff'
    $folder = Join-Path $env:USERPROFILE 'Downloads'
    $report = Join-Path $folder "dataxai-validation-$stamp.json"
    $log = Join-Path $folder "dataxai-validation-$stamp.txt"
    if ((Test-Path -LiteralPath $report) -or (Test-Path -LiteralPath $log)) {
        throw 'Choose a new output name.'
    }
    Push-Location -LiteralPath $repo
    try {
        $ErrorActionPreference = 'Continue'
        $lines = & $python -B manage.py validate_ingestion ($id.ToString()) --report $report 2>&1
        $rc = $LASTEXITCODE
        $ErrorActionPreference = 'Stop'
        $reason = 'No approved diagnostic returned'
        $allowed = @(
            'COMPLETE','FAILED','IN_PROGRESS','GX_UNAVAILABLE','GX_VERSION_MISMATCH',
            'INGESTION_NOT_COMPLETE','SOURCE_NOT_SUPPORTED','TRANSFORMATION_VERSION_NOT_SUPPORTED',
            'PROFILE_NOT_REGISTERED','LIST_NOT_FOR_PROFILE','LIST_VERSION_NOT_PERMITTED','UNKNOWN_VERSION'
        )
        foreach ($line in $lines) {
            $first = (([string]$line -replace '^CommandError:\s*','').Trim() -split '[:\s]+')[0]
            if ($first -cin $allowed) { $reason = $first }
        }
        $exists = Test-Path -LiteralPath $report -PathType Leaf
        @("Exit code $rc", "Result $reason", "JSON present $exists") |
            Out-File -LiteralPath $log -Encoding utf8 -NoClobber
        Get-Content -LiteralPath $log
        Write-Host "Summary saved to $log"
        if ($exists) { Write-Host "Inspect the report locally at $report" }
    } finally {
        Pop-Location
    }
}
```

The example saves one sanitized TXT alongside the JSON when a report is produced. It suppresses free-form console output. If the result is unclear, check the run through an authorized operator before retrying. Never forward full database output, environment files, raw findings, credentials or claim tokens.

The optional switches `--rules-version`, `--thresholds-version` and `--contract-version` select registered versions. The [command](../apps/validation/management/commands/validate_ingestion.py) calls [the same service](../apps/validation/service.py) as application callers.

## 3. Decide the next action

| Outcome | File and next action |
| --- | --- |
| Exit 0, `COMPLETE` | Require a fresh JSON with status `COMPLETE`, the requested ingestion in `pinned_inputs` and the intended list and versions. It may be a reused result. Review the counts below. |
| Exit 3, `IN_PROGRESS` | Another worker owns the same request. No report is created by this caller. Allow the worker to finish. |
| Exit 1, refusal or preflight error | No new validation run from a refused request. Correct the prerequisite below. Invalid command syntax may have a different parser exit code. |
| Exit 1, `FAILED` | If export succeeded, the restricted failure JSON gives the run, pins where valid, failure code and available batch and position. There are no final counts. Consult the failure table. |
| Interrupted command or export failure | A run may already have committed. Check the run and target. A competing file belongs to its creator. Never interpret it as this call's output. Retry the same inputs with a new destination. |

### Before a claim

| Reason | Action |
| --- | --- |
| `GX_UNAVAILABLE` / `GX_VERSION_MISMATCH` | Confirm the interpreter and approved GX 1.25.0 installation. Obtain approval before any environment change. A version probe alone cannot prove the child will execute. |
| `INGESTION_NOT_COMPLETE` | Identify the correct complete ingestion and its sealed proof. Leave incomplete ETL work to the ETL operator. |
| `SOURCE_NOT_SUPPORTED` | Select a supported CSV or Excel receipt. |
| `TRANSFORMATION_VERSION_NOT_SUPPORTED` | Check the evidence schema against the registry. Escalate an unsupported version. |
| `PROFILE_NOT_REGISTERED` | Compare name, date order, timezone and provenance with the [profile register](etl-source-profiles.md). A wrong binding requires a separately authorized import. |
| `LIST_NOT_FOR_PROFILE` | Use the bound profile's list name or omit both list options. |
| `LIST_VERSION_NOT_PERMITTED` | Choose an allowed version for this profile. |
| `UNKNOWN_VERSION` | Use a supported rules, threshold or contract version. Check the shape of service-level list arguments. |

### After a claim

| Failure | Action |
| --- | --- |
| `EVIDENCE_SCHEMA_UNEXPECTED` | Preserve the batch and row location for a controlled evidence review. |
| `HANDOFF_RECONCILIATION_FAILED` | Stop consumption. Investigate receipt totals, positions, date and conversion evidence, duplicate links or row-key computation. Never patch staged cells in place. |
| `REGISTRY_DIGEST_CHANGED` | Stop and reconcile the pinned definition with the deployed registry. Preserve historical entries. |
| `LEASE_EXPIRED` | A later worker took over. Identify the replacement run and consume only its completed result. |
| `INTERNAL_ERROR` | Escalate using the controlled failure code and location. An authorized operator can distinguish GX failure and timeout using the stored error class. Avoid disclosing exception text. |

**Recovery.** With unchanged pinned inputs, a complete run is reused. A live claim has a renewable ten-minute lease. A lost connection can leave it running until expiry. Retry through the same service after expiry. Takeover fences the old worker and starts a fresh attempt. Failed partial rows remain invisible to completed readers. Do not edit claims, delete failed attempts or reset a completed run. A change to a pinned input creates a distinct request.

**Keep the computer awake.** Keep the machine awake for the whole run. The isolated GX check has a 180-second wall-clock limit, and on Windows that clock keeps counting during sleep. A sleep during the dataset checks can therefore end the run as `INTERNAL_ERROR` with the stored class `GreatExpectationsTimedOut`. That run publishes nothing. Wake the machine and request validation again. A sleep at another stage can leave the claim waiting for its lease to expire, as described above.

## 4. Read a complete report

1. Check `run_id`, `pinned_inputs`, `input_digest` and `summary_digest`. Different requests may have identical counts. Use the pins to establish identity.
2. In `summary`, compare `rows` with the receipt and `safe + unresolved`. SAFE describes ETL interpretation. An unknown timezone can still hold a sale.
3. Read `affected_rows`, `field_findings`, `held_rows` and `holds` separately. Two unreadable fields can produce two findings on one affected row with one type hold. An unexplained sign conflict alone adds a finding without a hold.
4. In `checks`, passed + flagged + not assessed equals rows for each rule. The denominator is assessed rows. An unreadable price blocks the negative-price check. A zero denominator yields a null rate and “No rows assessed”.
5. In `classifications`, totals include held rows. Within each `uses` entry, passes + held + excluded equals rows. A hold wins over an exclusion. A guest purchase with no other issues counts for product demand and is excluded from customer value.
6. In `duplicates`, confirmed + not confirmed equals candidates. Both sales stay. `duplicate_samples` shows at most 20 pairs per basis. Reading and precision notices identify limits of staged evidence even if no match exists. Excel may already have rounded an identifier. A confirmed staged repeat is not proof of an erroneous transaction.
7. Read eight `summary.dataset_checks` entries. DS01 reconciliation must pass for completion. DS02 allows up to 25% blank customers across all rows. Each of six DS03 entries allows up to 5% flagged rows among assessed rows for that check. Equality passes. Exceeding either limit gives a warning without a row hold. With no denominator the result is `NOT_ASSESSED` and the value is null.

For example, a non-product with a negative price increases both the negative-price finding count and the non-product classification count. It belongs only to the held bucket in each use. Never subtract the full classification count again. Warehouse compatibility remains a separate decision.

**In plain language:** Check the import and run status first. Then read faults, holds, exclusions and possible repeats separately. A report describes what happened without changing any sale.

## Note added 2026-12-26 — return conventions (S1.5)

A mapped (`pk-retail`) import needs `--return-convention`, one of `INVOICE_PREFIX_C`, `NEGATIVE_QUANTITY`, `NO_RETURNS` or `STATUS_COLUMN`. Use the convention confirmed with its mapping; the command refuses a mapped import without one. Template imports need no switch and accept only `INVOICE_PREFIX_C`. The worker reads the convention from the import's confirmed mapping by itself.
