"""Volume 5 Gate 5.5: owner-run validation of the fresh UCI ingestion (SRS §13, T10, T15a).

Validates (or reuses the validation of) the UCI ingestion that
`scripts.run_uci_ingestion` sealed, with non-product list v1 or v2, in its own
process, then checks:

- the recorded UCI figures: 3,458 sign conflicts, no blank invoice number,
  243,007 unidentified-customer rows, 6,000 (list v1) or 6,014 (list v2)
  non-product rows, and no row held for an unknown timezone;
- T15a: a new list creates a new run and leaves every earlier run's summary digest
  unchanged; repeating a list reuses its run and writes no Volume 5 record;
- N1/T5: every ETL row of this ingestion is unchanged, by count and checksum;
- N3: with --trace, the largest duplicate-key chunk and the traced memory peaks;
- N4: the wall time and the process peak working set of this validation.

The separate --replay-r07 mode takes the same target, ingestion, list and report
arguments without --expect or --authorize-writes. It reads a completed index in
a read-only transaction. It neither runs validation nor measures fresh-run speed.

Unit price faults, possible duplicates and the per-analysis buckets are reported
without an accepted figure. The 34,335 duplicate candidates found during design
(K5) are a cross-check only and never fail the run.

The report holds counts, digests, timings and memory only, never cell values or
customer identifiers. Safety: the target must be a disposable dataxai_completion_*
database matching --expected-db/host/port; an explicit write flag is required; the
interpreter must provide the pinned Great Expectations. Usage, from the repository root:

    python -m scripts.verify_validation_uci --ingestion-id UUID --list-version 1|2
        --expect new|reuse [--trace] [--measure-gx-child]
        --expected-db dataxai_completion_NAME --expected-host HOST --expected-port PORT
        --report REPORT.json --authorize-writes
"""

import argparse
import inspect
import json
import re
import subprocess
import sys
from contextlib import ExitStack, closing
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import UUID

from scripts import validation_verification as verification
from scripts.run_presentation_ingestion import require
from scripts.verify_bound_completion import BATCHES, ROWS
from scripts.verify_staging_real_data import (
    _database_guard,
    _process_memory,
    _windows_peak_working_set,
)

# isort: split
# The shared harness module initializes Django before model imports.
from django.conf import settings
from django.db import connection, transaction
from django.test import override_settings
from scripts import validation_r07_profile as profile

from etl.models import (
    IngestionCompletionProof,
    PipelineRun,
    StagingBatch,
    StagingIngestion,
    StagingRecord,
    TransformationAttempt,
    TransformationRecordResult,
)
from etl.staging_reader import load_source_batch
from validation import dataset, handoff, runs, service, writer
from validation.models import (
    DatasetCheckResult,
    FieldFinding,
    RowCheckResult,
    RowPolicyStatus,
    ValidationRun,
)

PROFILE_NAME = verification.UCI_PROFILE[0]
# Recorded in the accepted Volume 4.9 documents (SRS §13).
SIGN_CONFLICTS = 3_458
UNIDENTIFIED_CUSTOMERS = 243_007
NON_PRODUCT = {1: 6_000, 2: 6_014}
K5_CANDIDATES = 34_335


# --- Pure helpers (tested without a database) ----------------------------------------


def figures(summary: dict) -> dict:
    """The compared and the reported-only figures of one completed summary."""
    checks, classes = summary["checks"], summary["classifications"]
    return {
        "rows": summary["rows"],
        "sign_conflicts": checks["SIGN_CONFLICT_UNEXPLAINED"]["flagged"],
        "invoice_number_required": checks["INVOICE_NUMBER_REQUIRED"]["flagged"],
        "unidentified_customers": classes["EXCLUDED_UNIDENTIFIED_CUSTOMER"]["excluded"],
        "non_product": classes["EXCLUDED_NON_PRODUCT"]["excluded"],
        "timezone_held": summary["holds"]["HELD_TIMEZONE_UNKNOWN"],
    }


def expected_figures(list_version: int) -> dict:
    return {
        "rows": ROWS,
        "sign_conflicts": SIGN_CONFLICTS,
        "invoice_number_required": 0,
        "unidentified_customers": UNIDENTIFIED_CUSTOMERS,
        "non_product": NON_PRODUCT[list_version],
        "timezone_held": 0,
    }


def reported_only(summary: dict) -> dict:
    checks = summary["checks"]
    return {
        "unit_price_negative": checks["UNIT_PRICE_NEGATIVE"]["flagged"],
        "checks": {code: dict(check) for code, check in checks.items()},
        "classifications": summary["classifications"],
        "held_rows": summary["held_rows"],
        "holds": summary["holds"],
        "uses": summary["uses"],
        "duplicates": {
            key: summary["duplicates"][key]
            for key in ("passed", "candidates", "confirmed", "not_confirmed", "first_rows")
        },
        "dataset_checks": [
            {key: item[key] for key in ("check_code", "subject", "status", "measured_value")}
            for item in summary["dataset_checks"]
        ],
    }


def run_outcome(before: dict, after: dict, run_id: str, list_version: int, expect: str):
    """T15a. `before`/`after` map run id -> (list version, summary digest)."""
    same_list = [rid for rid, (version, _) in before.items() if version == list_version]
    earlier_unchanged = all(after.get(rid) == state for rid, state in before.items())
    if expect == "reuse":
        matches = same_list == [run_id] and after.keys() == before.keys()
    else:
        matches = not same_list and run_id not in before and after.keys() == {*before, run_id}
    return {"expectation_met": matches, "earlier_runs_unchanged": earlier_unchanged}


# --- PostgreSQL observations --------------------------------------------------------------


def _table(model):
    return connection.ops.quote_name(model._meta.db_table)


def _column(model, name):
    return connection.ops.quote_name(model._meta.get_field(name).column)


def _checksum(model, where, params):
    """Row count and an order-independent sum of per-row MD5 prefixes, inside PostgreSQL."""
    sql = (
        "SELECT count(*), coalesce(sum(('x' || substr(md5(t::text), 1, 15))::bit(60)::bigint), 0)"
        f" FROM {_table(model)} t WHERE {where}"
    )
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        count, total = cursor.fetchone()
    return [count, str(total)]


def etl_state(ingestion_id) -> dict:
    """N1: every ETL row this ingestion owns, by count and content checksum."""
    batch_pk = connection.ops.quote_name(StagingBatch._meta.pk.column)
    attempt_pk = connection.ops.quote_name(TransformationAttempt._meta.pk.column)
    batches = (
        f"SELECT {batch_pk} FROM {_table(StagingBatch)} "
        f"WHERE {_column(StagingBatch, 'ingestion')} = %s"
    )
    attempts = (
        f"SELECT {attempt_pk} FROM {_table(TransformationAttempt)} "
        f"WHERE {_column(TransformationAttempt, 'batch')} IN ({batches})"
    )
    key = [ingestion_id]
    in_batches = f"IN ({batches})"
    return {
        "ingestion": _checksum(
            StagingIngestion,
            f"{connection.ops.quote_name(StagingIngestion._meta.pk.column)} = %s",
            key,
        ),
        "proof": _checksum(
            IngestionCompletionProof, f"{_column(IngestionCompletionProof, 'ingestion')} = %s", key
        ),
        "batches": _checksum(StagingBatch, f"{_column(StagingBatch, 'ingestion')} = %s", key),
        "records": _checksum(StagingRecord, f"{_column(StagingRecord, 'batch')} {in_batches}", key),
        "attempts": _checksum(
            TransformationAttempt, f"{_column(TransformationAttempt, 'batch')} {in_batches}", key
        ),
        "results": _checksum(
            TransformationRecordResult,
            f"{_column(TransformationRecordResult, 'batch')} {in_batches}",
            key,
        ),
        "pipeline_runs": _checksum(
            PipelineRun, f"{_column(PipelineRun, 'attempt')} IN ({attempts})", key
        ),
    }


def completed(ingestion_id) -> dict:
    return {
        str(run_id): (pinned["non_product_list"]["version"], digest)
        for run_id, pinned, digest in runs.completed_runs(ingestion_id)
        .filter(pinned_inputs__non_product_list__profile=PROFILE_NAME)
        .values_list("pk", "pinned_inputs", "summary_digest")
    }


def v5_records(ingestion_id) -> dict:
    scope = {"run__ingestion_id": ingestion_id}
    return {
        "runs": ValidationRun.objects.filter(ingestion_id=ingestion_id).count(),
        "row_results": RowCheckResult.objects.filter(**scope).count(),
        "field_findings": FieldFinding.objects.filter(**scope).count(),
        "policy_rows": RowPolicyStatus.objects.filter(**scope).count(),
        "dataset_results": DatasetCheckResult.objects.filter(**scope).count(),
    }


def require_fresh_uci(ingestion_id):
    proof = IngestionCompletionProof.objects.select_related("ingestion").filter(pk=ingestion_id)
    proof = proof.first()
    require(proof is not None and proof.sealed_at is not None, "INGESTION_NOT_SEALED")
    require(
        verification.receipt_matches(proof, ROWS, BATCHES)
        and verification.uci_binding_matches(proof),
        "NOT_THE_FRESH_UCI_INGESTION",
    )
    return proof


# The GX child, measured once, exactly as the engine starts it (isolated interpreter,
# private home, minimal environment), with its own peak working set added.
_GX_DRIVER = (
    "import contextlib, importlib.util, io, json, sys\n"
    + inspect.getsource(_windows_peak_working_set)
    + "spec = importlib.util.spec_from_file_location('gx_child', sys.argv[1])\n"
    "child = importlib.util.module_from_spec(spec)\n"
    "spec.loader.exec_module(child)\n"
    "out = io.StringIO()\n"
    "with contextlib.redirect_stdout(out):\n"
    "    child.main()\n"
    "peak = _windows_peak_working_set() if sys.platform == 'win32' else None\n"
    "print(json.dumps({'decisions': len(json.loads(out.getvalue())), 'peak': peak}))\n"
)


def gx_child_peak() -> dict:
    bounds = [[0, 0, 0]] * 11
    with TemporaryDirectory(prefix="dataxai-gx-") as directory:
        job = subprocess.run(
            [sys.executable, "-I", "-B", "-c", _GX_DRIVER, str(dataset._GX)],
            cwd=directory,
            env=dataset._private_env(directory),
            input=json.dumps(bounds).encode("ascii"),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=300,
            check=False,
        )
    if job.returncode:
        return {"status": "FAILED", "peak_working_set_bytes": None}
    measured = json.loads(job.stdout)
    return {
        "status": "MEASURED" if measured["peak"] else "UNSUPPORTED_PLATFORM",
        "peak_working_set_bytes": measured["peak"],
        "decisions": measured["decisions"],
        "scope": "one isolated GX child process with 11 count limits",
    }


# --- The owner-run procedure -----------------------------------------------------------


def replay_batch(run_id, batch, source_kind):
    """Read the finished first-occurrence index. Every digest should already exist."""
    stream = writer.iter_row_keys(
        batch, source_kind=source_kind, chunk_size=writer.DUPLICATE_KEY_CHUNK
    )
    position = 0
    with closing(stream):
        for chunk in stream:
            require(chunk.start == position, "R07_REPLAY_MISMATCH")
            firsts = writer.duplicates.prior_firsts(run_id, chunk)
            require(all(key.digest in firsts for key in chunk.keys), "R07_REPLAY_MISMATCH")
            del firsts
            position = chunk.stop
    require(position == len(batch), "R07_REPLAY_MISMATCH")


def replay_completed(ingestion_id, list_version):
    """Use the exact pinned COMPLETE run, without a claim, reuse call or row writes."""
    inputs = runs.resolve_inputs(ingestion_id, non_product_list=(PROFILE_NAME, list_version))
    run = runs.completed_runs(ingestion_id).filter(input_digest=inputs.input_digest).first()
    require(run is not None, "R07_RUN_NOT_FOUND")
    proof = handoff.sealed_proof(run)
    require(run.row_count == proof.staged_rows, "R07_REPLAY_MISMATCH")
    trace = {}
    with profile.observe(trace, writes=False):
        for number in range(proof.staged_batches):
            batch = load_source_batch(ingestion_id=ingestion_id, batch_number=number)
            replay_batch(run.pk, batch, proof.source_kind)
            del batch
    require(profile.complete(trace, proof.staged_rows), "R07_PROFILE_INCOMPLETE")
    return {
        "run_id": str(run.pk),
        "run_status": "COMPLETE",
        "batches": proof.staged_batches,
        "n3": trace,
    }


@override_settings(DEBUG=False)
def replay(args, report):
    require(
        not args.authorize_writes and not args.trace and not args.measure_gx_child,
        "R07_MODE_INVALID",
    )
    require(re.fullmatch(r"dataxai_completion_[a-z0-9_]+", args.expected_db), "UNSAFE_TARGET")
    _database_guard(args)
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        require_fresh_uci(args.ingestion_id)
        observed = replay_completed(args.ingestion_id, args.list_version)
    report.update(observed, memory=_process_memory(), status="VERIFIED")


def run(args, report):
    require(args.authorize_writes, "WRITE_AUTHORIZATION_REQUIRED")
    require(re.fullmatch(r"dataxai_completion_[a-z0-9_]+", args.expected_db), "UNSAFE_TARGET")
    _database_guard(args)
    unavailable = dataset.gx_unavailable()
    require(unavailable is None, unavailable or "GX_UNAVAILABLE")
    require(args.list_version in NON_PRODUCT, "LIST_VERSION_UNKNOWN")
    require_fresh_uci(args.ingestion_id)
    if args.measure_gx_child:
        report["gx_child_memory"] = gx_child_peak()

    etl_before = etl_state(args.ingestion_id)
    runs_before = completed(args.ingestion_id)
    records_before = v5_records(args.ingestion_id)
    trace = {}
    with ExitStack() as stack:
        if args.trace:
            stack.enter_context(profile.observe(trace, writes=True))
        started = perf_counter()
        result = service.validate_ingestion(
            args.ingestion_id, non_product_list=(PROFILE_NAME, args.list_version)
        )
        report["validation_seconds"] = round(perf_counter() - started, 3)
    report["memory"] = _process_memory()
    if args.trace:
        report["n3"] = trace
    report["run_id"] = result.get("run_id")
    report["run_status"] = result.get("status")
    if result.get("status") != "COMPLETE":
        report["failure_code"] = result.get("failure_code")
        report["status"] = "MISMATCH"
        return

    report["etl_unchanged"] = etl_state(args.ingestion_id) == etl_before
    runs_after = completed(args.ingestion_id)
    records_after = v5_records(args.ingestion_id)
    report["v5_records"] = {"before": records_before, "after": records_after}
    report["t15a"] = run_outcome(
        runs_before, runs_after, result["run_id"], args.list_version, args.expect
    )
    report["t15a"]["reuse_wrote_nothing"] = (
        records_after == records_before if args.expect == "reuse" else None
    )
    # Every completed run still reads its own list's classified count.
    report["t15a"]["each_run_reads_its_list"] = all(
        figures(runs.completed_run(rid).summary)["non_product"] == NON_PRODUCT[version]
        for rid, (version, _) in runs_after.items()
    )
    observed = figures(result["summary"])
    report["figures"] = {"observed": observed, "expected": expected_figures(args.list_version)}
    report["figures_match"] = observed == expected_figures(args.list_version)
    report["reported_only"] = reported_only(result["summary"])
    report["k5_cross_check"] = {
        "design_candidates": K5_CANDIDATES,
        "observed_candidates": result["summary"]["duplicates"]["candidates"],
    }
    ds01 = [i for i in result["summary"]["dataset_checks"] if i["check_code"] == "DS01"]
    report["ds01_passed"] = [item["status"] for item in ds01] == ["PASSED"]
    verified = (
        report["figures_match"]
        and report["ds01_passed"]
        and report["etl_unchanged"]
        and report["t15a"]["expectation_met"]
        and report["t15a"]["earlier_runs_unchanged"]
        and report["t15a"]["each_run_reads_its_list"]
        and report["t15a"]["reuse_wrote_nothing"] is not False
        and (not args.trace or profile.complete(trace, ROWS))
    )
    report["status"] = "VERIFIED" if verified else "MISMATCH"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Owner-run UCI validation check.")
    parser.add_argument("--ingestion-id", type=UUID, required=True)
    parser.add_argument("--list-version", type=int, choices=sorted(NON_PRODUCT), required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--expect", choices=("new", "reuse"))
    mode.add_argument("--replay-r07", action="store_true")
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--measure-gx-child", action="store_true")
    parser.add_argument("--expected-db", required=True)
    parser.add_argument("--expected-host", required=True)
    parser.add_argument("--expected-port", type=int, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--authorize-writes", action="store_true")
    args = parser.parse_args(argv)
    require(not args.report.resolve().is_relative_to(settings.BASE_DIR), "REPORT_INSIDE_REPOSITORY")
    report = {
        "schema": "validation-r07-replay-v1" if args.replay_r07 else "validation-uci-v1",
        "ingestion": str(args.ingestion_id),
        "list_version": args.list_version,
        "expect": args.expect,
        "traced": args.trace or args.replay_r07,
    }
    with args.report.open("x", encoding="utf-8") as output:
        try:
            if args.replay_r07:
                replay(args, report)
            else:
                run(args, report)
        except Exception as exc:  # noqa: BLE001 - recorded, never printed with values
            verification.record_failure(report, exc)
        json.dump(report, output, indent=2, allow_nan=False, default=str)
    print(f"{report['status']}: list v{args.list_version}, run {report.get('run_id')}")
    return 0 if report["status"] == "VERIFIED" else 1


if __name__ == "__main__":
    sys.exit(main())
