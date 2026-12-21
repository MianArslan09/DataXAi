"""Volume 5 Gate 5.5: owner-run fresh ingestion of the UCI workbook for validation.

The recorded UCI ingestion used the legacy `bound-uci-v1` version with an empty
date profile, so every row is timezone-unknown and Volume 5 refuses to validate it
(SRS §8.5 rule 5). This script binds the same workbook again under the activated
`interpretation-v2` version and the registered `uci-online-retail-ii` profile
(version 2, `Europe/London`), then runs the bound ingestion to its sealed receipt.
It uses only the accepted ETL completion services and changes no ETL behaviour.

A rerun with the same ingestion ID and execution key resumes or rechecks that
binding instead of creating another. The report holds counts, digests and timings
only, never cell values. Safety: the target must be a disposable
dataxai_completion_* database matching --expected-db/host/port; an explicit write
flag is required; nothing is provisioned, migrated or deleted. Usage, from the
repository root:

    python -m scripts.run_uci_ingestion --path online_retail_II.xlsx
        --ingestion-id UUID --execution-key UUID
        --expected-db dataxai_completion_NAME --expected-host HOST --expected-port PORT
        --report REPORT.json --authorize-writes
"""

import argparse
import json
import re
import sys
from pathlib import Path
from time import perf_counter
from uuid import UUID

from scripts import validation_verification as verification
from scripts.run_presentation_ingestion import open_ingestion, require
from scripts.verify_bound_completion import BATCHES, ROWS, SHA, SHEETS, SIZE, WORKBOOK
from scripts.verify_staging_real_data import _database_guard, _process_memory

# isort: split
# The shared harness module initializes Django before model imports.
from django.conf import settings

from etl import ingestion_completion as service
from etl.models import IngestionCompletionProof, StagingIngestion
from etl.transformation_attempts import activation_time
from etl.transforms import SourceDateProfile
from validation import registries

VERSION = verification.VERSION
CLAIM_TTL = 3600
PROFILE = SourceDateProfile(**registries.SOURCE_PROFILES[verification.UCI_PROFILE].date_profile)


def binds_this_request(proof, execution_key) -> bool:
    """Resume only the original request, including the exact approved profile."""
    return proof.execution_key == execution_key and verification.uci_binding_matches(proof)


def existing_binding(ingestion_id, execution_key):
    """The proof of an earlier run of this script with the same request, else None.

    Anything bound differently under this ingestion ID is refused, so a rerun can
    only resume or recheck exactly this binding.
    """
    proof = IngestionCompletionProof.objects.filter(pk=ingestion_id).first()
    if proof is not None:
        require(binds_this_request(proof, execution_key), "INGESTION_BOUND_DIFFERENTLY")
    return proof


def run(args, report):
    require(args.authorize_writes, "WRITE_AUTHORIZATION_REQUIRED")
    require(re.fullmatch(r"dataxai_completion_[a-z0-9_]+", args.expected_db), "UNSAFE_TARGET")
    _database_guard(args)
    require(bool(settings.ETL_SNAPSHOT_ROOT), "ETL_SNAPSHOT_ROOT_REQUIRED")
    # Fails early with a clear message; the service enforces activation itself.
    report["activated_at"] = activation_time(VERSION).isoformat()

    started = perf_counter()
    if existing_binding(args.ingestion_id, args.execution_key) is not None:
        report["resumed_existing_binding"] = True
        ingestion = StagingIngestion.objects.get(pk=args.ingestion_id)
    else:
        require(
            args.path is not None and args.path.is_file() and args.path.name == WORKBOOK,
            "INPUT_MISSING",
        )
        report["resumed_existing_binding"] = False
        ingestion, report["reused_unbound_ingestion"] = open_ingestion(
            args.ingestion_id, "EXCEL", WORKBOOK
        )
        service.bind_file_ingestion(
            ingestion_id=ingestion.pk,
            input_path=args.path,
            scope=service.ExcelScope(WORKBOOK, SIZE),
            execution_key=args.execution_key,
            profile=PROFILE,
            transformation_version=VERSION,
            expected_sha256=SHA,
            expected_batch_count=BATCHES,
            expected_row_count=ROWS,
        )
    proof = service.complete_bound_ingestion(ingestion_id=ingestion.pk, claim_ttl_seconds=CLAIM_TTL)
    report["completion_seconds"] = round(perf_counter() - started, 3)
    report["memory"] = _process_memory()
    report["receipt"] = {
        "source_rows": proof.source_rows,
        "staged_rows": proof.staged_rows,
        "batches": proof.successful_batches,
        "safe": proof.safe_rows,
        "unresolved": proof.unresolved_rows,
        "sheets": [sheet["name"] for sheet in proof.coverage["sheets"]],
    }
    report["receipt_digest"] = proof.receipt_digest
    report["receipt_totals_match"] = (
        proof.source_rows == proof.staged_rows == ROWS
        and proof.successful_batches == proof.staged_batches == BATCHES
        and proof.safe_rows + proof.unresolved_rows == ROWS
        and report["receipt"]["sheets"] == SHEETS
    )
    again = service.complete_bound_ingestion(ingestion_id=ingestion.pk, claim_ttl_seconds=CLAIM_TTL)
    report["receipt_recheck_matches"] = again.receipt_digest == proof.receipt_digest
    verified = report["receipt_totals_match"] and report["receipt_recheck_matches"]
    report["status"] = "VERIFIED" if verified else "MISMATCH"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Owner-run UCI ingestion for validation.")
    parser.add_argument("--path", type=Path)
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
        "schema": "uci-ingestion-v2",
        "version": VERSION,
        "profile": PROFILE.name,
        "ingestion": str(args.ingestion_id),
        "dataset_expected_sha256": SHA,
    }
    with args.report.open("x", encoding="utf-8") as output:
        try:
            run(args, report)
        except Exception as exc:  # noqa: BLE001 - recorded, never printed with values
            verification.record_failure(report, exc)
        json.dump(report, output, indent=2, allow_nan=False)
    print(f"{report['status']}: receipt totals match = {report.get('receipt_totals_match')}")
    return 0 if report["status"] == "VERIFIED" else 1


if __name__ == "__main__":
    sys.exit(main())
