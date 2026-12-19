"""Integration against sealed files and the existing PostgreSQL lease protocol."""

from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from etl.models import TransformationRecordResult
from etl.row_keys import ReadingTracker
from etl.tests.test_row_conversion_postgres import activated as activated
from etl.tests.test_row_conversion_postgres import version as version
from etl.tests.test_source_snapshots import store as store
from etl.tests.test_staging_constraints import staging_postgres as staging_postgres
from etl.tests.test_staging_persistence import application_postgres as application_postgres
from etl.tests.test_validation_handoff import CLEAN, E6, PRICE_ONLY
from etl.tests.test_validation_handoff_postgres import stored_state
from validation import registries, row_stage, runs, writer
from validation.codes import FailureCode, RefusalCode, RunStatus
from validation.exceptions import RunFailed, RunOwnershipLost, ValidationRefused
from validation.handoff import read_batch, sealed_proof
from validation.models import FieldFinding, RowPolicyStatus, ValidationRun
from validation.policy import Totals
from validation.row_checks import R01, R02, R04, R05, R06, X01
from validation.tests.test_runs_postgres import WRITES, etl_writes, sealed_csv
from validation.tests.test_runs_postgres import supported as supported

from .row_cases import sale
from .row_imports import finish, seal


def test_t5_t6_t17_etl_read_only_reuse_and_private_summary(store, tmp_path, supported):
    secret = "private-synthetic-probe"
    pk = seal(tmp_path, supported, [sale(external_customer_id=secret), E6, CLEAN])
    before = stored_state(pk)
    with CaptureQueriesContext(connection) as queries:
        pending = row_stage.stage_rows(pk)
        assert not runs.completed_row_results(pending.run_id).exists()
        done = finish(pending)
    assert etl_writes(queries) == []
    assert stored_state(pk) == before
    assert done.summary["affected_rows"] == done.summary["held_rows"] == 1
    assert done.summary["field_findings"] == 2
    assert done.summary["safe"] == 2 and done.summary["unresolved"] == 1
    assert secret not in str(done.summary)
    assert str(pending.claim_token) not in str(done.summary)
    findings = runs.completed_field_findings(done.pk)
    assert set(findings.values_list("check_code", "field", "detail")) == {
        (R02, "invoice_date", "INVALID_CALENDAR_DATE"),
        (R05, "unit_price", None),
    }
    with CaptureQueriesContext(connection) as reuse_queries:
        reused = row_stage.stage_rows(pk)
    assert not any(q["sql"].lstrip().upper().startswith(WRITES) for q in reuse_queries)
    assert reused.outcome == runs.REUSED and reused.run.pk == done.pk
    assert reused.run.summary_digest == done.summary_digest


@pytest.mark.parametrize(
    "change, failure",
    [
        ({"schema": "unknown"}, FailureCode.EVIDENCE_SCHEMA_UNEXPECTED),
        ({"timezone_origin": "unspecified"}, FailureCode.HANDOFF_RECONCILIATION_FAILED),
    ],
)
def test_t7b_failure_at_batch_two_preserves_only_invisible_earlier_records(
    store, tmp_path, supported, change, failure
):
    pk = sealed_csv(tmp_path, supported)
    result = TransformationRecordResult.objects.get(batch__ingestion_id=pk, batch__batch_number=1)
    data = result.interpretation_evidence
    TransformationRecordResult.objects.filter(pk=result.pk).update(
        interpretation_evidence={**data, **change}
    )
    with pytest.raises(RunFailed) as caught:
        row_stage.stage_rows(pk)
    failed = ValidationRun.objects.get(pk=caught.value.run_id)
    assert failed.summary is None and failed.row_count is None and failed.summary_digest is None
    assert RowPolicyStatus.objects.filter(run=failed).count() == 2
    assert FieldFinding.objects.filter(run=failed).count() == 2
    assert not runs.completed_row_results(failed.pk).exists()
    assert not runs.completed_field_findings(failed.pk).exists()
    assert not runs.completed_policy_rows(failed.pk).exists()
    assert row_stage.failure_report(failed.pk) == {
        "run_id": str(failed.pk),
        "pinned_inputs": failed.pinned_inputs,
        "status": RunStatus.FAILED,
        "failure_code": failure,
        "failure_batch_number": 1,
        "failure_position": 0,
        "message": "No results: the run failed. No counts are published.",
    }
    TransformationRecordResult.objects.filter(pk=result.pk).update(interpretation_evidence=data)
    done = finish(row_stage.stage_rows(pk))
    assert done.pk != failed.pk and done.row_count == 3
    assert done.summary["duplicates"]["confirmed"] == 1


def test_t15b_c_expired_writer_cannot_resume_or_change_the_retry(
    store, tmp_path, supported, monkeypatch
):
    pk = sealed_csv(tmp_path, supported)
    original = runs.start_run(pk)
    proof = sealed_proof(original.run)
    batch = read_batch(proof, 0)
    rules = writer.Rules.pinned(original.run.pinned_inputs)
    writer.write_batch(
        original, batch, rules, ReadingTracker(), Totals(), source_kind=proof.source_kind
    )
    old_id = original.run.pk
    assert row_stage.stage_rows(pk) == runs.InProgress(old_id)
    assert not runs.completed_policy_rows(old_id).exists()
    future = runs._now() + timedelta(seconds=runs.LEASE_SECONDS + 1)
    monkeypatch.setattr(runs, "_now", lambda: future)
    retry = row_stage.stage_rows(pk)
    assert retry.run_id != old_id
    assert row_stage.failure_report(old_id)["failure_code"] == FailureCode.LEASE_EXPIRED
    with pytest.raises(RunOwnershipLost):
        writer.write_batch(
            original, batch, rules, ReadingTracker(), Totals(), source_kind=proof.source_kind
        )
    with pytest.raises(RunOwnershipLost):
        runs.fail_run(old_id, original.claim_token, FailureCode.HANDOFF_RECONCILIATION_FAILED)
    with pytest.raises(RunOwnershipLost):
        runs.complete_run(old_id, original.claim_token, row_count=2, summary={"rows": 2})
    done = finish(retry)
    control = sealed_csv(tmp_path, supported, name="control.csv")
    uninterrupted = finish(row_stage.stage_rows(control))
    assert uninterrupted.summary_digest == done.summary_digest
    assert uninterrupted.summary == done.summary
    assert RowPolicyStatus.objects.filter(run_id=old_id).count() == 2


@pytest.mark.parametrize("kind, expected", [("CSV", 1), ("EXCEL", 0)])
def test_t21_empty_receipt_shapes(store, tmp_path, supported, kind, expected):
    pk = seal(tmp_path, supported, [], kind=kind)
    done = finish(row_stage.stage_rows(pk))
    assert done.summary["batches"] == expected
    assert done.row_count == done.summary["rows"] == done.summary["field_findings"] == 0
    assert all(item["pass_rate"] is None for item in done.summary["checks"].values())
    assert not runs.completed_policy_rows(done.pk).exists()
    assert not runs.completed_row_results(done.pk).exists()
    results = runs.completed_dataset_results(done.pk)
    assert results.count() == 8 and results.get(check_code="DS01").status == "PASSED"
    assert results.filter(status="NOT_ASSESSED", measured_value__isnull=True).count() == 7
    rates = done.summary["dataset_checks"][1:]
    assert len(rates) == 7
    assert all(item["measured_value"] is None and item["denominator"] == 0 for item in rates)
    assert all(item["message"] == "No rows assessed" for item in rates)


def test_retry_after_last_row_uses_identical_pins_and_summary(
    store, tmp_path, supported, monkeypatch
):
    pk = sealed_csv(tmp_path, supported)
    pending = row_stage.stage_rows(pk)
    original = ValidationRun.objects.get(pk=pending.run_id)
    digest = registries.sha256_hex(pending.totals.summary())
    assert row_stage.duplicate_samples(original.pk) is None
    monkeypatch.setattr(runs, "_now", lambda: original.lease_expires_at + timedelta(seconds=1))
    retry = finish(row_stage.stage_rows(pk))
    assert retry.pk != original.pk and retry.input_digest == original.input_digest
    rows = {key: value for key, value in retry.summary.items() if key != "dataset_checks"}
    assert registries.sha256_hex(rows) == digest
    assert retry.summary_digest == registries.sha256_hex(retry.summary)
    assert not runs.completed_policy_rows(original.pk).exists()


def test_t8_legacy_date_outcome(store, tmp_path):
    pk = seal(tmp_path, "pipeline-v1", [CLEAN, E6])
    done = finish(row_stage.stage_rows(pk))
    assert done.summary["checks"][R01]["passed"] == 2
    assert done.summary["checks"][R02]["flagged"] == 1
    assert done.summary["checks"][R05]["flagged"] == 1


def test_t12_t18_t20_blocking_fields_and_list_binding(store, tmp_path, supported):
    rows = [
        sale(quantity="two", unit_price="Rs. 1,250"),
        sale(stock_code="  ", quantity=None, unit_price=None),
        sale(stock_code="COD-FEE", unit_price="wrong"),
        PRICE_ONLY,
    ]
    pk = seal(tmp_path, supported, rows)
    with pytest.raises(ValidationRefused) as caught:
        row_stage.stage_rows(pk, non_product_list=("uci-online-retail-ii", 2))
    assert caught.value.code == RefusalCode.LIST_NOT_FOR_PROFILE
    assert not ValidationRun.objects.filter(ingestion_id=pk).exists()
    done = finish(row_stage.stage_rows(pk))
    policy = runs.completed_policy_rows(done.pk)
    assert policy.get(batch_number=1, position=0).exclusions == [X01]
    assert policy.get(batch_number=0, position=1).classifications_not_assessed == [
        [X01, [[R04, "stock_code"]]]
    ]
    blocked = runs.completed_row_results(done.pk).get(batch_number=0, position=0, check_code=R06)
    assert blocked.blocked_by == [[R01, "quantity"]]
    assert done.summary["checks"][R05]["pass_rate"] is None
    assert done.summary["field_findings"] == 7
    price = runs.completed_dataset_results(done.pk).get(check_code="DS03", subject=R05)
    assert price.status == "NOT_ASSESSED" and price.measured_value is None
    rates = {item["subject"]: item for item in done.summary["dataset_checks"][2:]}
    assert rates[R05]["message"] == "No rows assessed"
    assert rates[R01]["numerator"] == 3 and rates[R01]["denominator"] == 4


def test_parent_without_findings_cannot_be_published(store, tmp_path, supported):
    pending = row_stage.stage_rows(sealed_csv(tmp_path, supported))
    FieldFinding.objects.filter(run_id=pending.run_id, check_code=R05).delete()
    with pytest.raises(RunFailed) as caught:
        finish(pending)
    assert caught.value.code == FailureCode.HANDOFF_RECONCILIATION_FAILED
    assert runs.completed_run(pending.run_id) is None
