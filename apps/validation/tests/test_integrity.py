"""Gate 5.2 database invariants and publication of consistent relationships."""

import pytest
from django.db import IntegrityError, transaction

from validation import runs
from validation.codes import CheckCode, FailureCode, RunStatus
from validation.exceptions import RunFailed
from validation.handoff import sealed_proof
from validation.integrity import links_consistent
from validation.models import (
    DatasetCheckResult,
    FieldFinding,
    RowCheckResult,
    RowPolicyStatus,
    ValidationRun,
)
from validation.policy import USES, Totals
from validation.reconciliation import _from_storage
from validation.tests import factories

pytestmark = pytest.mark.django_db(transaction=True)


def _row(run, record, **changes):
    fields = {
        "run": run,
        "staged_record": record,
        "position": record.row_position,
        "batch_number": record.batch.batch_number,
        "source_name": "synthetic.csv",
        "check_code": CheckCode.UNIT_PRICE_NEGATIVE,
        "status": "FLAGGED",
    }
    return RowCheckResult(**{**fields, **changes})


def _finding(result, **changes):
    fields = {
        "result": result,
        "run": result.run,
        "check_code": result.check_code,
        "staged_record": result.staged_record,
        "field": "unit_price",
        "fault_type": "range_violation",
    }
    return FieldFinding(**{**fields, **changes})


def _policy(run, record, **changes):
    fields = {
        "run": run,
        "staged_record": record,
        "position": record.row_position,
        "batch_number": record.batch.batch_number,
        "duplicate_key": b"a" * 32,
        "passes_v5_publication_checks": True,
        "passes_v5_product_demand_checks": True,
        "passes_v5_customer_value_checks": True,
    }
    return RowPolicyStatus(**{**fields, **changes})


def _repeat(run, record, first, **changes):
    fields = {
        "check_code": CheckCode.POSSIBLE_DUPLICATE,
        "status": "POSSIBLE_DUPLICATE",
        "first_staged_record": first,
        "duplicate_basis": "CONFIRMED",
    }
    return _row(run, record, **{**fields, **changes})


def _finish_stored(started):
    totals = _from_storage(started.run, sealed_proof(started.run))
    return runs.complete_run(started.run.pk, started.claim_token, row_count=2, summary=totals)


def _cannot_publish(started):
    assert not links_consistent(started.run)
    totals = Totals()
    totals.counts.update(rows=2, safe=2, batches=1)
    for use in USES:
        totals.counts[use, "passes"] = 2
    with pytest.raises(RunFailed) as failed:
        runs.complete_run(started.run.pk, started.claim_token, row_count=2, summary=totals)
    assert failed.value.code == FailureCode.HANDOFF_RECONCILIATION_FAILED
    run = ValidationRun.objects.get(pk=started.run.pk)
    assert run.status == RunStatus.FAILED and run.row_count is None
    assert run.summary is None and run.summary_digest is None
    assert not runs.completed_policy_rows(run.pk).exists()
    assert not runs.completed_row_results(run.pk).exists()


def test_a_retry_cannot_publish_a_failed_runs_finding_even_through_bulk_writes():
    target = factories.sealed_import()
    first, second = factories.staged_records(target)
    old = runs.start_run(target.pk)
    with runs.run_write(old.run.pk, old.claim_token) as run:
        abandoned = _row(run, first)
        abandoned.save()
        _finding(abandoned).save()
    runs.fail_run(old.run.pk, old.claim_token, FailureCode.HANDOFF_RECONCILIATION_FAILED)

    new = runs.start_run(target.pk)
    with runs.run_write(new.run.pk, new.claim_token) as run:
        result = _row(run, first)
        result.save()
        skipped = _row(run, second, status="NOT_ASSESSED")
        skipped.save()
        for invalid in (
            _finding(abandoned, run=run),
            _finding(result, staged_record=second),
            _finding(result, check_code=CheckCode.VALUE_UNREADABLE),
            _finding(skipped),
            _finding(skipped, result_status="NOT_ASSESSED"),
        ):
            with pytest.raises(IntegrityError), transaction.atomic():
                FieldFinding.objects.bulk_create([invalid])
        saved = _finding(result)
        saved.save()
        with pytest.raises(IntegrityError), transaction.atomic():
            _finding(result).save()
        with pytest.raises(IntegrityError), transaction.atomic():
            FieldFinding.objects.filter(pk=saved.pk).update(result=abandoned)
        with pytest.raises(IntegrityError), transaction.atomic():
            RowCheckResult.objects.filter(pk=result.pk).update(status="NOT_ASSESSED")
        skipped.delete()
        _policy(
            run,
            first,
            holds=["HELD_PRICE_NEGATIVE"],
            passes_v5_publication_checks=False,
            passes_v5_product_demand_checks=False,
            passes_v5_customer_value_checks=False,
        ).save()
        _policy(run, second, duplicate_key=b"b" * 32).save()
    _finish_stored(new)
    assert not runs.completed_field_findings(old.run.pk).exists()
    assert runs.completed_field_findings(new.run.pk).get().result_id == result.pk


def test_invalid_local_links_and_marks_cannot_be_stored():
    target = factories.sealed_import()
    first, second = factories.staged_records(target)
    run = runs.start_run(target.pk).run
    marks = [["invoice_no", "precision"]]
    for invalid in (
        _policy(run, first, duplicate_of=first),
        _repeat(run, first, first),
        _repeat(run, second, first, unconfirmed_fields=marks),
        _repeat(run, second, first, duplicate_basis="NOT_CONFIRMED"),
        _row(run, second, unconfirmed_fields=marks),
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            invalid.save()


@pytest.mark.parametrize("kind", ["result", "policy"])
@pytest.mark.parametrize("mismatch", ["ingestion", "position", "batch"])
def test_a_record_from_another_import_or_position_fails_publication(kind, mismatch):
    target = factories.sealed_import()
    source = factories.sealed_import() if mismatch == "ingestion" else target
    first, _ = factories.staged_records(source)
    started = runs.start_run(target.pk)
    make = _row if kind == "result" else _policy
    with runs.run_write(started.run.pk, started.claim_token) as run:
        make(
            run,
            first,
            position=int(mismatch == "position"),
            batch_number=int(mismatch == "batch"),
        ).save()
    _cannot_publish(started)


@pytest.mark.parametrize(
    "defect",
    [
        "missing_first",
        "different_key",
        "later_first",
        "missing_result",
        "missing_repeat",
        "different_first",
        "invalid_mark",
        "wrong_union",
        "repeated_mark",
    ],
)
def test_a_broken_pair_cannot_be_published(defect):
    target = factories.sealed_import()
    first, second = factories.staged_records(target)
    if defect == "later_first":
        first, second = second, first
    linked = first
    if defect == "different_first":
        linked = factories.staged_records(factories.sealed_import())[0]
    started = runs.start_run(target.pk)
    mark = ["invoice_no", "precision"]
    with runs.run_write(started.run.pk, started.claim_token) as run:
        if defect != "missing_first":
            _policy(run, first, key_marks=[mark]).save()
        if defect != "missing_repeat":
            key = b"b" * 32 if defect == "different_key" else b"a" * 32
            own = [["invoice_no", "unknown"]] if defect == "invalid_mark" else []
            _policy(run, second, duplicate_of=first, duplicate_key=key, key_marks=own).save()
        if defect != "missing_result":
            combined = [mark]
            if defect == "wrong_union":
                combined = [["stock_code", "spelling"]]
            if defect == "repeated_mark":
                combined = [mark, mark]
            _repeat(
                run,
                second,
                linked,
                duplicate_basis="NOT_CONFIRMED",
                unconfirmed_fields=combined,
            ).save()
    _cannot_publish(started)


@pytest.mark.parametrize("marked", [True, False])
def test_a_first_record_in_an_earlier_batch_can_have_a_consistent_repeat(marked):
    target = factories.ingestion(status="COMPLETE", batches=2)
    factories.proof(target)
    first = factories.staged_records(target, count=1)[0]
    second = factories.staged_records(target, count=1, batch_number=1)[0]
    started = runs.start_run(target.pk)
    left = [["invoice_no", "precision"]] if marked else []
    right = [["stock_code", "spelling"]] if marked else []
    with runs.run_write(started.run.pk, started.claim_token) as run:
        _policy(run, first, key_marks=left).save()
    with runs.run_write(started.run.pk, started.claim_token) as run:
        _policy(run, second, duplicate_of=first, key_marks=right).save()
        _repeat(
            run,
            second,
            first,
            duplicate_basis="NOT_CONFIRMED" if marked else "CONFIRMED",
            unconfirmed_fields=right + left,
        ).save()
    done = _finish_stored(started)
    assert runs.completed_row_results(done.pk).get().first_staged_record_id == first.pk


def test_dataset_subjects_and_statuses_are_constrained_even_for_bulk_inserts():
    run = runs.start_run(factories.sealed_import().pk).run
    for code, subject, status in (
        ("DS01", "extra", "PASSED"),
        ("DS02", "extra", "WARNING"),
        ("DS03", "", "PASSED"),
        ("DS03", "POSSIBLE_DUPLICATE", "PASSED"),
        ("DS02", "", "INVALID"),
        ("DS00", "", "PASSED"),
    ):
        invalid = DatasetCheckResult(run=run, check_code=code, subject=subject, status=status)
        with pytest.raises(IntegrityError), transaction.atomic():
            DatasetCheckResult.objects.bulk_create([invalid])
    for code in ("DS01", "DS02"):
        DatasetCheckResult.objects.create(run=run, check_code=code, status="PASSED")
    for check in (CheckCode.VALUE_UNREADABLE, CheckCode.UNIT_PRICE_NEGATIVE):
        DatasetCheckResult.objects.create(
            run=run, check_code="DS03", subject=check, status="NOT_ASSESSED"
        )
    assert runs.completed_dataset_results(run.pk).count() == 0


def test_failed_runs_cannot_publish_counts_or_accept_inconsistent_error_details():
    run = runs.start_run(factories.sealed_import().pk).run
    for code, error_class, rows in (
        (FailureCode.INTERNAL_ERROR, None, None),
        (FailureCode.INTERNAL_ERROR, "not a class", None),
        (FailureCode.HANDOFF_RECONCILIATION_FAILED, "KeyError", None),
        (FailureCode.LEASE_EXPIRED, None, 2),
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            ValidationRun.objects.filter(pk=run.pk).update(
                status=RunStatus.FAILED,
                finished_at=factories.WHEN,
                failure_code=code,
                failure_error_class=error_class,
                row_count=rows,
            )
