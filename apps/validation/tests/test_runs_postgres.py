"""Gate 5.2 against disposable PostgreSQL: real sealed imports and simultaneous requests.

The imports are bound and sealed through the accepted ETL services with the
registered ``pk-presentation`` form, under a per-test activated row-conversion
version. The validation registry maps that version name to the
``interpretation-outcome-v2`` schema for the test only.

- T7a: refusals on real ingestion and proof records write nothing.
- T6 and N1: start, reuse and completion leave every ETL table and fingerprint as
  it was, and never write an ETL table.
- T15b: two simultaneous identical requests create exactly one run, even when
  both read "no run yet" before either creates one.
- T15c (lifecycle part): after the lease expires, a retry fails the abandoned
  run with LEASE_EXPIRED, and the old worker's writes are refused.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import fields
from datetime import timedelta
from threading import Barrier, local
from uuid import uuid4

import pytest
from django.db import IntegrityError, connection, connections, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test.utils import CaptureQueriesContext, override_settings

from etl import ingestion_completion as service
from etl.models import StagingIngestion, StagingRecord
from etl.tests.test_row_conversion_postgres import activated as activated
from etl.tests.test_row_conversion_postgres import version as version
from etl.tests.test_source_snapshots import store as store
from etl.tests.test_staging_constraints import staging_postgres as staging_postgres
from etl.tests.test_staging_persistence import application_postgres as application_postgres
from etl.tests.test_validation_handoff import CLEAN, E6, PK
from etl.tests.test_validation_handoff_postgres import stored_state, write_csv
from validation import registries, row_stage, runs
from validation.codes import FailureCode, RefusalCode, RunStatus
from validation.exceptions import RunOwnershipLost, ValidationRefused
from validation.models import DatasetCheckResult, FieldFinding, RowCheckResult, ValidationRun

from .row_imports import REGISTERED_PK, finish

WRITES = ("INSERT", "UPDATE", "DELETE")


@pytest.fixture
def supported(activated, monkeypatch):
    """Let the validation registry read this test's activated version like interpretation-v2."""
    monkeypatch.setattr(
        registries,
        "EVIDENCE_SCHEMAS",
        {
            **registries.EVIDENCE_SCHEMAS,
            activated: registries.EVIDENCE_SCHEMAS["interpretation-v2"],
        },
    )
    return activated


def sealed_csv(tmp_path, version, profile=REGISTERED_PK, name="sales.csv"):
    path = write_csv(tmp_path / name, [CLEAN, E6, CLEAN])
    ingestion = StagingIngestion.objects.create(source_kind="CSV", source_reference=path.name)
    service.bind_file_ingestion(
        ingestion_id=ingestion.pk,
        input_path=path,
        scope=service.CsvScope(path.name, 2),
        execution_key=uuid4(),
        profile=profile,
        transformation_version=version,
    )
    service.complete_bound_ingestion(ingestion_id=ingestion.pk, claim_ttl_seconds=60)
    return ingestion.pk


def etl_writes(queries):
    return [
        q["sql"]
        for q in queries
        if q["sql"].lstrip().upper().startswith(WRITES) and '"etl_' in q["sql"]
    ]


def test_t7a_refusals_on_real_records_write_nothing(store, tmp_path, supported):
    sealed_pk = sealed_csv(tmp_path, supported)
    unregistered = sealed_csv(tmp_path, supported, profile=PK, name="unregistered.csv")
    path = write_csv(tmp_path / "open.csv", [CLEAN])
    bound_only = StagingIngestion.objects.create(source_kind="CSV", source_reference=path.name)
    service.bind_file_ingestion(
        ingestion_id=bound_only.pk,
        input_path=path,
        scope=service.CsvScope(path.name, 2),
        execution_key=uuid4(),
        profile=REGISTERED_PK,
        transformation_version=supported,
    )
    database = StagingIngestion.objects.create(
        source_kind="POSTGRES", source_reference="raw_transactions"
    )
    cases = [
        (bound_only.pk, {}, RefusalCode.INGESTION_NOT_COMPLETE),
        (database.pk, {}, RefusalCode.SOURCE_NOT_SUPPORTED),
        (unregistered, {}, RefusalCode.PROFILE_NOT_REGISTERED),
        (
            sealed_pk,
            {"non_product_list": ("uci-online-retail-ii", 2)},
            RefusalCode.LIST_NOT_FOR_PROFILE,
        ),
    ]
    for ingestion_id, request, code in cases:
        with CaptureQueriesContext(connection) as queries:
            with pytest.raises(ValidationRefused) as caught:
                runs.start_run(ingestion_id, **request)
        assert caught.value.code == code
        assert [q for q in queries if q["sql"].lstrip().upper().startswith(WRITES)] == []
    ids = [case[0] for case in cases]
    assert not ValidationRun.objects.filter(ingestion_id__in=ids).exists()


def test_t6_start_reuse_and_completion_leave_etl_untouched(store, tmp_path, supported):
    ingestion_id = sealed_csv(tmp_path, supported)
    before = stored_state(ingestion_id)
    with CaptureQueriesContext(connection) as queries:
        started = runs.start_run(ingestion_id)
        assert started.outcome == runs.STARTED
        assert runs.start_run(ingestion_id).outcome == runs.IN_PROGRESS
        done = finish(row_stage._process_claim(started))
        assert runs.completed_dataset_results(done.pk).count() == 8
    assert etl_writes(queries) == []
    with CaptureQueriesContext(connection) as queries:
        reused = runs.start_run(ingestion_id)
    assert reused.outcome == runs.REUSED and reused.run.pk == started.run.pk
    assert [q for q in queries if q["sql"].lstrip().upper().startswith(WRITES)] == []
    assert stored_state(ingestion_id) == before
    pinned = reused.run.pinned_inputs
    assert pinned["source_profile"]["name"] == "pk-presentation"
    assert pinned["non_product_list"] == {
        "profile": "pk-presentation",
        "version": 1,
        "digest": registries.NON_PRODUCT_LISTS[("pk-presentation", 1)].digest,
    }


def test_completion_permission_survives_nested_settings_overrides(store, tmp_path, supported):
    ingestion_id = sealed_csv(tmp_path, supported)
    pending = row_stage.stage_rows(ingestion_id)
    with override_settings(ETL_SNAPSHOT_ROOT=store):
        # Even the flat lifecycle summary cannot bypass the default restriction.
        with pytest.raises(ValueError, match="row totals"):
            runs.complete_run(
                pending.run_id,
                pending.claim_token,
                row_count=3,
                summary={"rows": 3},
            )
        assert runs.completed_run(pending.run_id) is None
        assert not runs.completed_policy_rows(pending.run_id).exists()
        with override_settings(ETL_ACTIVATION_DIR=tmp_path):
            done = finish(pending)
    assert done.status == RunStatus.COMPLETE and done.row_count == 3
    assert runs.completed_policy_rows(done.pk).count() == 3
    assert runs.completed_dataset_results(done.pk).count() == 8
    reused = row_stage.stage_rows(ingestion_id)
    assert reused.outcome == runs.REUSED and reused.run.pk == done.pk
    assert reused.run.summary_digest == done.summary_digest


def test_t15b_two_simultaneous_identical_requests_create_one_run(
    store, tmp_path, supported, monkeypatch
):
    ingestion_id = sealed_csv(tmp_path, supported)
    gate = Barrier(2)
    seen = local()
    original = runs._active_run

    def read_then_wait(resolved):
        found = original(resolved)
        if not getattr(seen, "done", False):
            seen.done = True
            gate.wait(timeout=15)  # both requests have read "no run yet"
        return found

    monkeypatch.setattr(runs, "_active_run", read_then_wait)

    def request():
        try:
            with connections["default"].cursor() as cursor:
                cursor.execute("SET statement_timeout = '15s'")
            reply = runs.start_run(ingestion_id)
            if reply.outcome == runs.IN_PROGRESS:
                assert isinstance(reply, runs.InProgress)
                assert {field.name for field in fields(reply)} == {"run_id", "outcome"}
                return reply.outcome, reply.run_id
            assert reply.claim_token is not None
            return reply.outcome, reply.run.pk
        finally:
            connections["default"].close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(request), pool.submit(request)]
        replies = sorted(future.result(timeout=30) for future in futures)
    assert [outcome for outcome, _ in replies] == [runs.IN_PROGRESS, runs.STARTED]
    assert replies[0][1] == replies[1][1]
    assert ValidationRun.objects.filter(ingestion_id=ingestion_id).count() == 1
    assert ValidationRun.objects.get(ingestion_id=ingestion_id).status == RunStatus.RUNNING


def test_t15c_an_expired_run_is_taken_over_and_its_worker_fenced(
    store, tmp_path, supported, monkeypatch
):
    ingestion_id = sealed_csv(tmp_path, supported)
    old = runs.start_run(ingestion_id)
    later = old.run.lease_expires_at + timedelta(seconds=1)
    monkeypatch.setattr(runs, "_now", lambda: later)
    new = runs.start_run(ingestion_id)
    assert new.outcome == runs.STARTED and new.run.pk != old.run.pk
    abandoned = ValidationRun.objects.get(pk=old.run.pk)
    assert (abandoned.status, abandoned.failure_code) == (
        RunStatus.FAILED,
        FailureCode.LEASE_EXPIRED,
    )
    with pytest.raises(RunOwnershipLost):
        with runs.run_write(old.run.pk, old.claim_token) as run:
            DatasetCheckResult.objects.create(run=run, check_code="DS02", status="NOT_ASSESSED")
    with pytest.raises(RunOwnershipLost):
        runs.complete_run(old.run.pk, old.claim_token, row_count=3, summary={})
    assert not DatasetCheckResult.objects.filter(run_id=old.run.pk).exists()
    done = finish(row_stage._process_claim(new))
    assert runs.completed_run(done.pk).summary_digest == registries.sha256_hex(done.summary)


def test_a_bulk_finding_must_reference_the_same_flagged_result(store, tmp_path, supported):
    ingestion_id = sealed_csv(tmp_path, supported)
    before = stored_state(ingestion_id)
    # The second staged sale has a real negative-price finding.
    other, affected = StagingRecord.objects.filter(batch__ingestion_id=ingestion_id).order_by(
        "batch__batch_number", "row_position"
    )[:2]
    old = runs.start_run(ingestion_id)
    row_stage._process_claim(old)
    abandoned = RowCheckResult.objects.get(run=old.run, check_code="UNIT_PRICE_NEGATIVE")
    runs.fail_run(old.run.pk, old.claim_token, FailureCode.HANDOFF_RECONCILIATION_FAILED)
    retry = runs.start_run(ingestion_id)
    pending = row_stage._process_claim(retry)
    with runs.run_write(retry.run.pk, retry.claim_token) as run:
        result = RowCheckResult.objects.get(run=run, check_code="UNIT_PRICE_NEGATIVE")
        original = FieldFinding.objects.get(result=result)
        finding = {
            "run": run,
            "result": result,
            "staged_record": affected,
            "check_code": result.check_code,
            "field": "unit_price",
            "fault_type": original.fault_type,
            "input_value": original.input_value,
        }
        original.delete()
        for change in (
            {"result": abandoned},
            {"staged_record": other},
            {"check_code": "VALUE_UNREADABLE"},
        ):
            invalid = FieldFinding(**{**finding, **change})
            with pytest.raises(IntegrityError), transaction.atomic():
                FieldFinding.objects.bulk_create([invalid])
        FieldFinding.objects.bulk_create([FieldFinding(**finding)])
        with pytest.raises(IntegrityError), transaction.atomic():
            RowCheckResult.objects.filter(pk=result.pk).update(status="NOT_ASSESSED")
    done = finish(pending)
    finding = runs.completed_field_findings(done.pk).get(check_code="UNIT_PRICE_NEGATIVE")
    assert finding.result_id == result.pk
    assert not runs.completed_field_findings(old.run.pk).exists()
    assert stored_state(ingestion_id) == before


def test_integrity_migration_reverses_and_reapplies_in_disposable_postgres(staging_postgres):
    database = connections[staging_postgres]
    assert database.settings_dict["NAME"].startswith("test_dataxai_staging_")
    assert database.vendor == "postgresql"

    def constraints():
        with database.cursor() as cursor:
            return database.introspection.get_constraints(cursor, FieldFinding._meta.db_table)

    assert "val_finding_parent_fk" in constraints()
    MigrationExecutor(database).migrate([("validation", "0001_initial")])
    assert "val_finding_parent_fk" not in constraints()
    MigrationExecutor(database).migrate([("validation", "0002_validation_integrity")])
    assert "val_finding_parent_fk" in constraints()
