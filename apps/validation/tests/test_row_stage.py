"""Owner/observer boundary, privacy and defensive reconciliation on SQLite."""

from dataclasses import replace

import pytest

from etl.row_keys import RowKeyError
from etl.tests.test_validation_handoff import CLEAN
from validation import dataset, row_stage, runs
from validation.codes import FailureCode, RunStatus
from validation.exceptions import RunFailed, ValidationRefused
from validation.models import DatasetCheckResult, RowPolicyStatus, ValidationRun
from validation.tests import factories

from .row_cases import aligned, sale
from .row_imports import finish

pytestmark = pytest.mark.django_db(transaction=True)


def synthetic(monkeypatch):
    target = factories.sealed_import()
    records = factories.staged_records(target)
    batch = aligned([CLEAN, sale(external_customer_id=None)])
    batch.source = replace(batch.source, source_name="synthetic.csv")
    batch.ids = [record.pk for record in records]
    monkeypatch.setattr(row_stage, "read_batch", lambda proof, number: batch)
    return target.pk


def test_gx_timeout_fails_the_run_with_its_class_name_and_publishes_nothing(monkeypatch):
    pending = row_stage.stage_rows(synthetic(monkeypatch))

    def slow(bounds):
        raise dataset.GreatExpectationsTimedOut()

    monkeypatch.setattr(dataset, "_run_gx", slow)
    with pytest.raises(RunFailed) as caught:
        finish(pending)
    assert caught.value.code == FailureCode.INTERNAL_ERROR
    run = ValidationRun.objects.get(pk=pending.run_id)
    assert run.status == RunStatus.FAILED
    assert run.failure_error_class == "GreatExpectationsTimedOut"
    assert run.summary is None and not DatasetCheckResult.objects.filter(run=run).exists()
    assert not runs.completed_policy_rows(run.pk).exists()


def test_t7a_refusal_creates_no_run_or_report():
    target = factories.ingestion()
    with pytest.raises(ValidationRefused):
        row_stage.stage_rows(target.pk)
    assert not ValidationRun.objects.exists()
    assert row_stage.failure_report(target.pk) is None


@pytest.mark.parametrize("module", ["config.settings.test", "config.settings.prod", None])
def test_claimant_only_and_no_production_row_only_completion(monkeypatch, settings, module):
    pk = synthetic(monkeypatch)
    pending = row_stage.stage_rows(pk)
    assert runs.completed_run(pending.run_id) is None
    assert row_stage.failure_report(pending.run_id) is None
    assert row_stage.stage_rows(pk) == runs.InProgress(pending.run_id)
    assert str(pending.claim_token) not in repr(pending)
    settings.SETTINGS_MODULE = module
    with pytest.raises(ValueError, match="row totals"):
        runs.complete_run(
            pending.run_id, pending.claim_token, row_count=2, summary={"rows": 2, "classified": 1}
        )
    run = ValidationRun.objects.get(pk=pending.run_id)
    assert run.status == RunStatus.RUNNING and run.finished_at is None
    assert run.row_count is None and run.summary is None and run.summary_digest is None
    assert not runs.completed_policy_rows(run.pk).exists()
    assert row_stage.stage_rows(pk) == runs.InProgress(run.pk)
    done = finish(pending)
    assert done.status == RunStatus.COMPLETE
    assert runs.completed_dataset_results(done.pk).count() == 8


def test_existing_dataset_record_cannot_bypass_the_finalizer(monkeypatch):
    pending = row_stage.stage_rows(synthetic(monkeypatch))
    DatasetCheckResult.objects.create(
        run_id=pending.run_id, check_code="DS02", status="NOT_ASSESSED"
    )
    with pytest.raises(RunFailed) as caught:
        finish(pending)
    assert caught.value.code == FailureCode.HANDOFF_RECONCILIATION_FAILED
    assert runs.completed_run(pending.run_id) is None
    assert not runs.completed_dataset_results(pending.run_id).exists()


@pytest.mark.parametrize("defect", ["missing", "incorrect_flags", "counts", "private_notice"])
def test_t3_totals_must_agree_under_lock(monkeypatch, defect):
    pk = synthetic(monkeypatch)
    pending = row_stage.stage_rows(pk)
    policy = RowPolicyStatus.objects.filter(run_id=pending.run_id, position=1)
    if defect == "missing":
        policy.delete()
    elif defect == "incorrect_flags":
        policy.update(passes_v5_customer_value_checks=True)
    elif defect == "counts":
        pending.totals.counts["held"] += 1
    else:
        pending.totals.readings = ("private-synthetic-probe",)
    with pytest.raises(RunFailed) as caught:
        finish(pending)
    assert caught.value.code == FailureCode.HANDOFF_RECONCILIATION_FAILED
    failed = ValidationRun.objects.get(pk=pending.run_id)
    assert failed.status == RunStatus.FAILED and failed.summary is None
    assert failed.row_count is None and failed.summary_digest is None
    assert not runs.completed_policy_rows(failed.pk).exists()


def test_error_during_one_sale_keeps_the_location_and_hides_the_value(monkeypatch):
    pk = synthetic(monkeypatch)
    original = row_stage.writer.evaluate

    def fail_on_second(sale, *args):
        if sale.customer_blank:
            raise ValueError("private-synthetic-probe")
        return original(sale, *args)

    monkeypatch.setattr(row_stage.writer, "evaluate", fail_on_second)
    with pytest.raises(RunFailed) as caught:
        row_stage.stage_rows(pk)
    report = row_stage.failure_report(caught.value.run_id)
    assert report["failure_code"] == FailureCode.INTERNAL_ERROR
    assert report["failure_batch_number"] == 0 and report["failure_position"] == 1
    assert "private-synthetic-probe" not in str(report) + str(caught.value)
    assert not RowPolicyStatus.objects.filter(run_id=caught.value.run_id).exists()


def test_m8_row_key_error_fails_as_handoff_reconciliation_and_publishes_nothing(monkeypatch):
    """SRS §8.4: a row-key failure from the public ETL iterator is a hand-off failure."""
    pk = synthetic(monkeypatch)

    def keys_fail(*args, **kwargs):
        raise RowKeyError()

    monkeypatch.setattr(row_stage.writer, "write_batch", keys_fail)
    with pytest.raises(RunFailed) as caught:
        row_stage.stage_rows(pk)
    assert caught.value.code == FailureCode.HANDOFF_RECONCILIATION_FAILED
    run = ValidationRun.objects.get(pk=caught.value.run_id)
    assert run.status == RunStatus.FAILED and run.failure_error_class is None
    assert run.row_count is None and run.summary is None and run.summary_digest is None
    report = row_stage.failure_report(run.pk)
    assert report["failure_code"] == FailureCode.HANDOFF_RECONCILIATION_FAILED
    assert runs.completed_run(run.pk) is None
    assert not RowPolicyStatus.objects.filter(run_id=run.pk).exists()


def test_internal_exception_leaves_no_customer_or_claim_in_the_report(monkeypatch, caplog):
    pk = synthetic(monkeypatch)

    def bad_reader(*args):
        raise ValueError("private-synthetic-probe")

    monkeypatch.setattr(row_stage, "read_batch", bad_reader)
    with pytest.raises(RunFailed) as caught:
        row_stage.stage_rows(pk)
    run = ValidationRun.objects.get(pk=caught.value.run_id)
    report = row_stage.failure_report(run.pk)
    assert run.failure_error_class == "ValueError"
    assert report["failure_code"] == FailureCode.INTERNAL_ERROR
    assert str(run.claim_token) not in str(report)
    assert "private-synthetic-probe" not in str(report) + str(caught.value) + caplog.text
    assert caught.value.__context__ is None
