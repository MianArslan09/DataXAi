"""Volume 4.9 Gate 4: owner-run end-to-end ingestion of the demo dataset.

Binds one demo file (CSV or XLSX) under the activated row-conversion version and
the pk-presentation profile, runs the bound ingestion to completion, then checks
what PostgreSQL actually saved (designs D9, D21 and D22 in
docs/etl-row-conversion-outcomes.md):

- the sealed receipt totals;
- every staged row against the demo answer key (manifest), by batch and position;
- a retry of every attempt, with each batch's stored fingerprint unchanged;
- a read-only recheck of the sealed receipt.

The report holds counts and staged positions only, never raw values or customer
identifiers. Safety: the target must be a disposable dataxai_completion_* database
matching --expected-db/host/port; an explicit write flag is required; nothing is
provisioned, migrated or deleted. Usage, from the repository root:

    python -m scripts.run_presentation_ingestion --file FILE --manifest MANIFEST
        --summary SUMMARY --ingestion-id UUID --execution-key UUID
        --expected-db dataxai_completion_NAME --expected-host HOST --expected-port PORT
        --report REPORT.json --authorize-writes
"""

import argparse
import csv
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from time import perf_counter
from uuid import UUID

from scripts.verify_staging_real_data import _database_guard

# isort: split
# The shared harness module initializes Django before model imports.
from django.conf import settings

from etl import ingestion_completion as service
from etl.exceptions import AttemptIntegrityError, ETLError, TypeConversionError
from etl.models import (
    IngestionCompletionProof,
    PipelineRun,
    StagingBatch,
    StagingIngestion,
    TransformationRecordResult,
)
from etl.pipeline_runs import run_staged_batch
from etl.transformation_attempts import _verify_outcome_v2, activation_time
from etl.transforms.contract import TARGET_COLUMNS
from etl.transforms.date_contract import SourceDateProfile

VERSION = "interpretation-v2"
BATCH_SIZE = 50_000
CLAIM_TTL = 3600
MAX_MISMATCHES = 20

# Must equal the pk-presentation profile in docs/etl-source-profiles.md (a test checks).
PROFILE = SourceDateProfile(
    name="pk-presentation",
    date_order="DMY",
    timezone="Asia/Karachi",
    provenance=(
        "Synthetic presentation data (docs/presentation-dataset-spec.md). Invoice times were "
        "generated as Pakistan Standard Time (UTC+05:00, no daylight saving). This is a stated "
        "design assumption, not an observation."
    ),
)

# Answer-key event -> what interpretation-v2 must save for that row.
CONVERSION_FAULTS = {
    "QTY_UNPARSEABLE": ("quantity", "QUANTITY_UNPARSEABLE"),
    "QTY_FRACTIONAL": ("quantity", "QUANTITY_FRACTIONAL"),
    "PRICE_UNPARSEABLE": ("unit_price", "PRICE_UNPARSEABLE"),
}
DATE_FAULTS = {
    "DATE_INVALID": "INVALID_CALENDAR_DATE",
    "DATE_ORDER_CONFLICT": "DATE_ORDER_CONFLICT",
    "DATE_ONLY": "DATE_ONLY",
    "DATE_UNSUPPORTED": "UNSUPPORTED_DATE_FORMAT",
}
_RANK = {column: index for index, column in enumerate(TARGET_COLUMNS)}
CLEAN = ("SAFE", None, ())


def require(condition, failure):
    if not condition:
        raise ValueError(failure)


# --- Pure helpers (tested without a database) ----------------------------------------


def staged_location(line: dict, layout: str, sheets: dict, batch_size: int) -> tuple[int, int]:
    """(batch number, position) of a manifest line's row, for this file layout.

    CSV: one stream, batch = data_row // size. XLSX: the Excel adapter starts a
    new batch at every sheet, so earlier sheets contribute ceil(rows / size) batches
    each, and the row's place inside its own sheet comes from sheet_row.
    """
    if layout == "csv":
        row = int(line["data_row"])
        return row // batch_size, row % batch_size
    before = 0
    for name, rows in sheets.items():
        if name == line["sheet"]:
            index = int(line["sheet_row"]) - 2
            require(0 <= index < rows, "MANIFEST_ROW_OUTSIDE_SHEET")
            return before + index // batch_size, index % batch_size
        before += math.ceil(rows / batch_size)
    raise ValueError("MANIFEST_SHEET_UNKNOWN")


def expected_outcomes(lines, layout: str, sheets: dict, batch_size: int) -> dict:
    """Map (batch, position) -> (outcome, date issue code, conversion issues).

    Only rows the answer key says must be unresolved are listed; every other
    staged row is expected SAFE with no issue.
    """
    expected = {}
    for line in lines:
        code = line["code"]
        if code not in CONVERSION_FAULTS and code not in DATE_FAULTS:
            continue
        key = staged_location(line, layout, sheets, batch_size)
        _, date_code, conversions = expected.get(key, CLEAN)
        if code in DATE_FAULTS:
            require(date_code is None, "MANIFEST_TWO_DATE_FAULTS_ON_ONE_ROW")
            date_code = DATE_FAULTS[code]
        else:
            conversions = tuple(
                sorted({*conversions, CONVERSION_FAULTS[code]}, key=lambda c: _RANK[c[0]])
            )
        expected[key] = ("UNRESOLVED", date_code, conversions)
    return expected


def saved_outcome(outcome: str, evidence) -> tuple:
    """The comparable part of one saved result: outcome, date code, conversion issues.

    The evidence must pass the same strict interpretation-outcome-v2 check the
    service applies (keys, schema, allowed field/code pairs, order, outcome
    agreement). Anything malformed becomes "<invalid evidence>", which never
    matches an expected outcome, so it cannot be normalised into a pass.
    """
    try:
        _verify_outcome_v2(outcome, evidence)
    except AttemptIntegrityError:
        return (outcome, "<invalid evidence>", ())
    conversions = tuple((item["field"], item["code"]) for item in evidence["conversion_issues"])
    return (outcome, evidence["issue_code"], conversions)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_inputs(path: Path, manifest: Path, summary: dict) -> None:
    """Refuse a different or altered data file or answer key before anything is written."""
    files = summary.get("files", {})
    require(files.get(path.name) == sha256(path), "INPUT_DIGEST_MISMATCH")
    require(files.get(manifest.name) == sha256(manifest), "MANIFEST_DIGEST_MISMATCH")


def expected_layout(layout: str, file_name: str, rows: int, sheets: dict, batch_size: int):
    """(batch number, source name, rows) the adapters must stage, in order.

    CSV is one stream; XLSX starts a new batch at every sheet, in workbook order.
    """
    parts = (
        [(f"csv:{file_name}", rows)]
        if layout == "csv"
        else [(f"xlsx:{file_name}:{sheet}", count) for sheet, count in sheets.items()]
    )
    expected, number = [], 0
    for name, count in parts:
        remaining = count
        while remaining > 0:
            size = min(batch_size, remaining)
            expected.append((number, name, size))
            number += 1
            remaining -= size
    return expected


def compare(expected: dict, saved: list, staged: dict) -> dict:
    """Compare every staged row with the answer key.

    `saved` lists ((batch, position), comparable outcome) for every saved result;
    `staged` maps batch number -> staged row count. A missing, extra or misplaced
    issue fails even when the overall totals match.
    """
    seen = {}
    mismatches = []
    kinds = {}

    def note(kind, key, detail=None):
        kinds[kind] = kinds.get(kind, 0) + 1
        if len(mismatches) < MAX_MISMATCHES:
            mismatches.append({"kind": kind, "batch": key[0], "position": key[1], **(detail or {})})

    for key, outcome in saved:
        if key in seen:
            note("more than one saved outcome", key)
            continue
        seen[key] = outcome
    for key in seen:
        if key[0] not in staged or not 0 <= key[1] < staged[key[0]]:
            note("saved outcome for a row that was not staged", key)
    totals = {"rows": 0, "SAFE": 0, "UNRESOLVED": 0}
    for batch_number in sorted(staged):
        for position in range(staged[batch_number]):
            key = (batch_number, position)
            want = expected.get(key, CLEAN)
            got = seen.get(key)
            totals["rows"] += 1
            if got is None:
                note("no saved outcome", key)
                continue
            totals[got[0]] = totals.get(got[0], 0) + 1
            if got == want:
                continue
            if want == CLEAN:
                note("extra issue", key, {"saved": _shown(got)})
            elif got[1:] == (None, ()):
                note("missing issue", key, {"expected": _shown(want)})
            else:
                note(
                    "misplaced or wrong issue",
                    key,
                    {"expected": _shown(want), "saved": _shown(got)},
                )
    for key in expected:
        if key[0] not in staged or not 0 <= key[1] < staged[key[0]]:
            note("expected issue on a row that was not staged", key)
    return {
        "passed": not kinds,
        "totals": totals,
        "expected_unresolved": len(expected),
        "mismatch_counts": kinds,
        "first_mismatches": mismatches,
    }


def _shown(outcome):
    return {
        "outcome": outcome[0],
        "date_issue": outcome[1],
        "conversion_issues": [list(item) for item in outcome[2]],
    }


# --- The owner-run procedure -----------------------------------------------------------


def open_ingestion(ingestion_id, source_kind, name):
    """Create the run's ingestion, or reuse the empty one a failed binding left behind.

    Binding copies the file after the digest check. If the file changes in between,
    binding refuses it and the ingestion stays behind, empty and unbound. A retry with
    the same ID reuses exactly that leftover: still OPEN, with the same source kind and
    file name, no staged batch and no binding. Anything else is refused. The binding
    service checks the same state again under its own lock before it writes anything.
    Returns the ingestion and whether it was reused.
    """
    existing = StagingIngestion.objects.filter(pk=ingestion_id).first()
    if existing is None:
        created = StagingIngestion.objects.create(
            pk=ingestion_id, source_kind=source_kind, source_reference=name
        )
        return created, False
    require(
        existing.status == "OPEN"
        and existing.source_kind == source_kind
        and existing.source_reference == name
        and not existing.batches.exists()
        and not IngestionCompletionProof.objects.filter(pk=ingestion_id).exists(),
        "INGESTION_EXISTS",
    )
    return existing, True


def run(args, report):
    require(args.authorize_writes, "WRITE_AUTHORIZATION_REQUIRED")
    require(re.fullmatch(r"dataxai_completion_[a-z0-9_]+", args.expected_db), "UNSAFE_TARGET")
    _database_guard(args)
    require(bool(settings.ETL_SNAPSHOT_ROOT), "ETL_SNAPSHOT_ROOT_REQUIRED")
    path, manifest, summary_path = args.file, args.manifest, args.summary
    require(path.is_file() and manifest.is_file() and summary_path.is_file(), "INPUT_MISSING")
    layout = path.suffix.lower().lstrip(".")
    require(layout in ("csv", "xlsx"), "UNSUPPORTED_LAYOUT")
    # Fails early with a clear message; the service enforces activation itself.
    report["activated_at"] = activation_time(VERSION).isoformat()

    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    rows = summary["counts"]["file_rows"]
    sheets = dict(summary["sheets"]) if layout == "xlsx" else {}
    batches = (
        sum(math.ceil(n / BATCH_SIZE) for n in sheets.values())
        if layout == "xlsx"
        else math.ceil(rows / BATCH_SIZE)
    )
    # Design D9: a different or altered file or answer key is refused before any write.
    verify_inputs(path, manifest, summary)
    with manifest.open(encoding="utf-8", newline="") as handle:
        lines = list(csv.DictReader(handle))
    expected = expected_outcomes(lines, layout, sheets, BATCH_SIZE)

    ingestion, report["reused_unbound_ingestion"] = open_ingestion(
        args.ingestion_id, "CSV" if layout == "csv" else "EXCEL", path.name
    )
    scope = (
        service.CsvScope(path.name, BATCH_SIZE)
        if layout == "csv"
        else service.ExcelScope(path.name, BATCH_SIZE)
    )
    started = perf_counter()
    service.bind_file_ingestion(
        ingestion_id=ingestion.pk,
        input_path=path,
        scope=scope,
        execution_key=args.execution_key,
        profile=PROFILE,
        transformation_version=VERSION,
        expected_sha256=summary["files"][path.name],
        expected_batch_count=batches,
        expected_row_count=rows,
    )
    proof = service.complete_bound_ingestion(ingestion_id=ingestion.pk, claim_ttl_seconds=CLAIM_TTL)
    report["completion_seconds"] = round(perf_counter() - started, 3)
    receipt = {
        "source_rows": proof.source_rows,
        "staged_rows": proof.staged_rows,
        "batches": proof.successful_batches,
        "safe": proof.safe_rows,
        "unresolved": proof.unresolved_rows,
    }
    report["receipt"] = receipt
    report["receipt_totals_match"] = (
        proof.source_rows == proof.staged_rows == rows
        and proof.successful_batches == proof.staged_batches == batches
        and proof.safe_rows + proof.unresolved_rows == rows
        and proof.unresolved_rows == len(expected)
    )

    staged_batches = StagingBatch.objects.filter(ingestion_id=ingestion.pk)
    # Design D21: the sheets, their order and their row counts the row mapping relies
    # on must be exactly the batches actually staged.
    report["staged_layout_matches"] = list(
        staged_batches.order_by("batch_number").values_list(
            "batch_number", "source_name", "row_count"
        )
    ) == expected_layout(layout, path.name, rows, sheets, BATCH_SIZE)
    fingerprints = dict(staged_batches.values_list("batch_number", "content_hash"))
    for number in sorted(fingerprints):
        retried = run_staged_batch(
            ingestion_id=ingestion.pk,
            batch_number=number,
            attempt_key=args.execution_key,
            profile=PROFILE,
            transformation_version=VERSION,
            claim_ttl_seconds=CLAIM_TTL,
        )
        require(retried.status == PipelineRun.Status.SUCCEEDED, "RETRY_DID_NOT_VERIFY")
    report["fingerprints_unchanged_after_retry"] = (
        dict(staged_batches.values_list("batch_number", "content_hash")) == fingerprints
    )
    again = service.complete_bound_ingestion(ingestion_id=ingestion.pk, claim_ttl_seconds=CLAIM_TTL)
    report["receipt_recheck_matches"] = again.receipt_digest == proof.receipt_digest

    saved = [
        ((batch_number, position), saved_outcome(outcome, evidence))
        for batch_number, position, outcome, evidence in TransformationRecordResult.objects.filter(
            batch__ingestion_id=ingestion.pk, attempt__attempt_key=args.execution_key
        )
        .values_list(
            "batch__batch_number",
            "staged_record__row_position",
            "outcome",
            "interpretation_evidence",
        )
        .iterator(chunk_size=5000)
    ]
    staged = dict(staged_batches.values_list("batch_number", "row_count"))
    rows_check = compare(expected, saved, staged)
    report["row_by_row"] = rows_check
    report["row_by_row_passed"] = rows_check["passed"]
    verified = (
        report["receipt_totals_match"]
        and report["staged_layout_matches"]
        and report["row_by_row_passed"]
        and report["fingerprints_unchanged_after_retry"]
        and report["receipt_recheck_matches"]
    )
    report["status"] = "VERIFIED" if verified else "MISMATCH"


def _reason(exc) -> str:
    """A failure reason safe to store: controlled codes and messages only, never values."""
    if isinstance(exc, ValueError) and re.fullmatch(r"[A-Z_]+", str(exc)):
        return str(exc)
    if isinstance(exc, ETLError) and not isinstance(exc, TypeConversionError):
        return exc.message
    return ""


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Owner-run demo ingestion under interpretation-v2."
    )
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--ingestion-id", type=UUID, required=True)
    parser.add_argument("--execution-key", type=UUID, required=True)
    parser.add_argument("--expected-db", required=True)
    parser.add_argument("--expected-host", required=True)
    parser.add_argument("--expected-port", type=int, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--authorize-writes", action="store_true")
    args = parser.parse_args(argv)
    require(not args.report.resolve().is_relative_to(settings.BASE_DIR), "REPORT_INSIDE_REPOSITORY")
    report = {
        "schema": "presentation-ingestion-v1",
        "version": VERSION,
        "file": args.file.name,
        "ingestion": str(args.ingestion_id),
        "execution": str(args.execution_key),
    }
    with args.report.open("x", encoding="utf-8") as output:
        try:
            run(args, report)
        except Exception as exc:  # noqa: BLE001 - recorded, never printed with values
            report.update(status="FAILED", failure_type=type(exc).__name__, failure=_reason(exc))
        json.dump(report, output, indent=2, allow_nan=False)
    print(
        f"{report['status']}: receipt totals match = {report.get('receipt_totals_match')}, "
        f"row-by-row passed = {report.get('row_by_row_passed')}"
    )
    return 0 if report["status"] == "VERIFIED" else 1


if __name__ == "__main__":
    sys.exit(main())
