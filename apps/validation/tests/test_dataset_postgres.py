"""Gate 5.4 against sealed PostgreSQL imports and the production claim protocol."""

import json
from datetime import timedelta
from decimal import Decimal
from io import StringIO

import pytest
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext

from etl.tests.test_row_conversion_postgres import activated as activated
from etl.tests.test_row_conversion_postgres import version as version
from etl.tests.test_source_snapshots import store as store
from etl.tests.test_staging_constraints import staging_postgres as staging_postgres
from etl.tests.test_staging_persistence import application_postgres as application_postgres
from validation import dataset, registries, row_stage, runs, service
from validation.exceptions import RunOwnershipLost
from validation.models import DatasetCheckResult, ValidationRun
from validation.policy import CHECKS
from validation.row_checks import R05
from validation.tests.test_runs_postgres import WRITES, sealed_csv
from validation.tests.test_runs_postgres import supported as supported

from .row_cases import sale
from .row_imports import finish, seal


@pytest.mark.parametrize("extra, expected", [(0, "PASSED"), (1, "WARNING")])
def test_t3_ds02_ds03_inclusive_thresholds_and_held_blanks(
    store, tmp_path, supported, extra, expected
):
    rows = [
        sale(
            invoice_no=f"INV-{i}",
            external_customer_id=None if i < 5 + extra else "private-probe",
            unit_price="-1" if i < 1 + extra else "200",
        )
        for i in range(20)
    ]
    pk = seal(tmp_path, supported, rows, size=7)
    report = service.validate_ingestion(pk)
    assert report["status"] == "COMPLETE"
    assert "private-probe" not in json.dumps(report)
    summary = report["summary"]
    assert registries.sha256_hex(summary) == report["summary_digest"]
    assert summary["held_rows"] == 1 + extra
    for use in summary["uses"].values():
        assert use["held"] == 1 + extra and sum(use.values()) == 20
    assert summary["uses"]["customer_value"]["excluded"] == 4
    assert summary["uses"]["publication"]["passes"] == 19 - extra
    results = runs.completed_dataset_results(report["run_id"])
    assert results.count() == len(summary["dataset_checks"]) == 8
    assert results.get(check_code="DS01").status == "PASSED"
    blank = results.get(check_code="DS02")
    assert blank.status == expected and blank.threshold == Decimal("0.25")
    assert blank.measured_value == Decimal(5 + extra) / 20
    price = results.get(check_code="DS03", subject=R05)
    assert price.status == expected and price.threshold == Decimal("0.05")
    assert price.measured_value == Decimal(1 + extra) / 20
    subjects = [entry["subject"] for entry in summary["dataset_checks"][2:]]
    assert subjects == list(CHECKS)
    assert results.filter(status="WARNING").count() == 2 * extra


def test_t15c_takeover_during_dataset_checks_fences_the_old_worker(
    store, tmp_path, supported, monkeypatch
):
    pk = sealed_csv(tmp_path, supported)
    pending = row_stage.stage_rows(pk)
    original = dataset._run_gx
    replacements = []

    def takeover(bounds):
        assert not connection.in_atomic_block
        old = ValidationRun.objects.get(pk=pending.run_id)
        later = old.lease_expires_at + timedelta(seconds=1)
        monkeypatch.setattr(runs, "_now", lambda: later)
        replacements.append(runs.start_run(pk))
        return original(bounds)

    monkeypatch.setattr(dataset, "_run_gx", takeover)
    with pytest.raises(RunOwnershipLost):
        finish(pending)
    assert row_stage.failure_report(pending.run_id)["failure_code"] == "LEASE_EXPIRED"
    assert not DatasetCheckResult.objects.filter(run_id=pending.run_id).exists()
    assert not runs.completed_policy_rows(pending.run_id).exists()
    monkeypatch.setattr(dataset, "_run_gx", original)
    replacement = replacements[0]
    assert replacement.outcome == runs.STARTED
    done = finish(row_stage._process_claim(replacement))
    assert runs.completed_dataset_results(done.pk).count() == 8


@pytest.mark.parametrize("defect", ["after_insert", "decision", "gx_error", "receipt"])
def test_t7b_dataset_failure_publishes_nothing(store, tmp_path, supported, monkeypatch, defect):
    pk = sealed_csv(tmp_path, supported)
    original = dataset.publish

    def fail_after_insert(run, *args):
        original(run, *args)
        assert connection.in_atomic_block
        assert DatasetCheckResult.objects.filter(run=run).count() == 8
        assert not runs.completed_dataset_results(run.pk).exists()
        raise RuntimeError("private-probe")

    def broken(bounds):
        if defect == "gx_error":
            raise RuntimeError("private-probe")
        answers = [low <= n <= high for n, low, high in bounds]
        index = 0 if defect == "receipt" else 4
        answers[index] = not answers[index]
        return answers

    if defect == "after_insert":
        monkeypatch.setattr(dataset, "publish", fail_after_insert)
    else:
        monkeypatch.setattr(dataset, "_run_gx", broken)
    report = service.validate_ingestion(pk)
    failed = ValidationRun.objects.get(pk=report["run_id"])
    assert report == row_stage.failure_report(failed.pk)
    assert report["status"] == "FAILED"
    if defect in {"receipt", "decision"}:
        assert report["failure_code"] == "HANDOFF_RECONCILIATION_FAILED"
    else:
        assert report["failure_code"] == "INTERNAL_ERROR"
    assert failed.summary is None and failed.summary_digest is None and failed.row_count is None
    assert "private-probe" not in str(report) and "summary" not in report
    assert not DatasetCheckResult.objects.filter(run=failed).exists()
    assert not runs.completed_policy_rows(failed.pk).exists()


def test_t6_complete_reuse_no_writes_or_gx_and_private_json(
    store, tmp_path, supported, monkeypatch
):
    pk = sealed_csv(tmp_path, supported)
    report = service.validate_ingestion(pk)
    done = runs.completed_run(report["run_id"])
    assert report["pinned_inputs"]["rules"]["version"] == "rules-v1.1"
    assert report["duplicate_samples"]["CONFIRMED"][0]["first"] == {"batch": 0, "position": 0}
    assert "warehouse compatibility not yet checked" in report["policy_heading"]

    def unexpected(*args, **kwargs):
        pytest.fail("Completed validation was repeated.")

    monkeypatch.setattr(dataset, "_run_gx", unexpected)
    monkeypatch.setattr(row_stage, "read_batch", unexpected)
    out = tmp_path / "report.json"
    stdout = StringIO()
    with CaptureQueriesContext(connection) as queries:
        assert service.validate_ingestion(pk, rules_version="rules-v1.1") == report
        call_command("validate_ingestion", str(pk), report=str(out), stdout=stdout)
    assert not any(q["sql"].lstrip().upper().startswith(WRITES) for q in queries)
    assert ValidationRun.objects.filter(ingestion_id=pk).count() == 1
    text = out.read_text(encoding="utf-8")
    assert json.loads(text) == report
    for secret in ("PKC-1", "Kurta", "PK-1", '"-1250"', "input_value", str(done.claim_token)):
        assert secret not in text + stdout.getvalue()
    DatasetCheckResult.objects.filter(run=done, check_code="DS01").delete()
    with pytest.raises(ValueError, match="inconsistent"):
        service.validate_ingestion(pk)
