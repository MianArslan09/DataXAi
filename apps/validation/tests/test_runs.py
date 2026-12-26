"""Gate 5.2: refusals, pinning, reuse, claims, leases and failure codes (SRS §8.2–§8.5).

SQLite, with committed transactions (the lifecycle runs in autocommit mode). The
ETL rows are built directly by ``factories``; the PostgreSQL module repeats the
important cases on real sealed imports and adds the simultaneous-request case.
"""

from dataclasses import fields, replace
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import IntegrityError, connection, transaction
from django.test.utils import CaptureQueriesContext

from etl.models import StagingRecord
from validation import registries, row_stage, runs
from validation.codes import FailureCode, RefusalCode, RunStatus
from validation.exceptions import RunFailed, RunOwnershipLost, ValidationRefused
from validation.models import (
    DatasetCheckResult,
    FieldFinding,
    RowCheckResult,
    RowPolicyStatus,
    ValidationRun,
)
from validation.policy import Totals
from validation.tests import factories

from .row_cases import aligned, sale
from .row_imports import finish

pytestmark = pytest.mark.django_db(transaction=True)

WRITES = ("INSERT", "UPDATE", "DELETE")
VALIDATION_MODELS = (
    ValidationRun,
    RowCheckResult,
    FieldFinding,
    RowPolicyStatus,
    DatasetCheckResult,
)


def writes(queries):
    return [q["sql"] for q in queries if q["sql"].lstrip().upper().startswith(WRITES)]


def nothing_in_validation():
    return all(not model.objects.exists() for model in VALIDATION_MODELS)


@pytest.fixture
def clock(monkeypatch):
    """A controllable clock for runs._now."""
    state = {"now": factories.WHEN}
    monkeypatch.setattr(runs, "_now", lambda: state["now"])

    def advance(seconds):
        state["now"] = state["now"] + timedelta(seconds=seconds)
        return state["now"]

    return advance


def refused(code, ingestion_id, **request):
    with CaptureQueriesContext(connection) as queries:
        with pytest.raises(ValidationRefused) as caught:
            runs.start_run(ingestion_id, **request)
    assert caught.value.code == code
    assert writes(queries) == []
    assert nothing_in_validation()


# --- T7a: refused before a run, nothing written --------------------------------------


def test_missing_or_open_ingestions_are_refused():
    refused(RefusalCode.INGESTION_NOT_COMPLETE, uuid4())
    refused(RefusalCode.INGESTION_NOT_COMPLETE, "not-a-uuid")
    refused(RefusalCode.INGESTION_NOT_COMPLETE, factories.ingestion("CSV", "OPEN").pk)
    bound_only = factories.ingestion("CSV", "OPEN")
    factories.proof(bound_only, sealed=False)
    refused(RefusalCode.INGESTION_NOT_COMPLETE, bound_only.pk)
    refused(RefusalCode.INGESTION_NOT_COMPLETE, factories.ingestion("EXCEL", "ABORTED").pk)


def test_a_complete_ingestion_without_a_sealed_proof_is_refused():
    target = factories.ingestion("CSV", "COMPLETE")
    refused(RefusalCode.INGESTION_NOT_COMPLETE, target.pk)
    factories.proof(target, sealed=False)
    refused(RefusalCode.INGESTION_NOT_COMPLETE, target.pk)


def test_a_postgres_source_is_refused_as_unsupported():
    refused(RefusalCode.SOURCE_NOT_SUPPORTED, factories.ingestion("POSTGRES", "OPEN").pk)


@pytest.mark.parametrize("rows", [2, 0])
def test_an_unknown_transformation_version_is_refused_even_with_zero_batches(rows):
    target = factories.ingestion("EXCEL", "COMPLETE", batches=0 if rows == 0 else 1, rows=rows)
    factories.proof(target, version="interpretation-v9", rows=rows)
    refused(RefusalCode.TRANSFORMATION_VERSION_NOT_SUPPORTED, target.pk)


@pytest.mark.parametrize(
    "date_profile",
    [factories.UNREGISTERED_FORM, factories.LEGACY_UNCONFIGURED_FORM],
    ids=["test-profile", "legacy-unconfigured"],
)
def test_an_unregistered_bound_profile_is_refused(date_profile):
    refused(
        RefusalCode.PROFILE_NOT_REGISTERED,
        factories.sealed_import(date_profile=date_profile).pk,
    )


def test_t20_a_list_from_another_profile_is_refused():
    pk = factories.sealed_import(date_profile=factories.PK_FORM)
    refused(RefusalCode.LIST_NOT_FOR_PROFILE, pk.pk, non_product_list=("uci-online-retail-ii", 2))


def test_a_list_version_the_profile_does_not_permit_is_refused():
    uci = factories.sealed_import(date_profile=factories.UCI_FORM)
    refused(
        RefusalCode.LIST_VERSION_NOT_PERMITTED, uci.pk, non_product_list=("uci-online-retail-ii", 3)
    )
    pk = factories.sealed_import(date_profile=factories.PK_FORM)
    refused(RefusalCode.LIST_VERSION_NOT_PERMITTED, pk.pk, non_product_list=("pk-presentation", 2))


@pytest.mark.parametrize(
    "request_",
    [
        {"rules_version": "rules-v1"},
        {"rules_version": "rules-v1.1"},
        {"return_convention": "NEGATIVE_QUANTITY"},
        {"return_convention": "MINUS_SIGN"},
        {"rules_version": "rules-v2"},
        {"thresholds_version": "thresholds-v0"},
        {"contract_version": "etl-validation-handoff-v2"},
        {"non_product_list": ["pk-presentation", 1]},
        {"non_product_list": ("pk-presentation", "1")},
    ],
)
def test_unknown_versions_are_refused(request_):
    refused(RefusalCode.UNKNOWN_VERSION, factories.sealed_import().pk, **request_)


# --- Pinning (§8.2) ---------------------------------------------------------------------


def test_defaults_are_resolved_and_pinned_at_request_time():
    pk = runs.resolve_inputs(factories.sealed_import(date_profile=factories.PK_FORM).pk)
    uci = runs.resolve_inputs(factories.sealed_import(date_profile=factories.UCI_FORM).pk)
    assert pk.as_dict()["non_product_list"]["version"] == 1
    assert uci.as_dict()["non_product_list"]["version"] == 2
    pinned = pk.as_dict()
    assert pinned["rules"] == {
        "version": "rules-v1.2",
        "digest": registries.RULES["rules-v1.2"].digest,
    }
    assert pinned["return_convention"] == "INVOICE_PREFIX_C"
    assert pinned["contract_version"] == "etl-validation-handoff-v1"
    assert pinned["row_key_version"] == "row-key-v1"
    assert pinned["evidence_schema"] == "interpretation-outcome-v2"
    assert pinned["source_profile"]["name"] == "pk-presentation"
    assert pinned["thresholds"]["version"] == "thresholds-v1"
    assert pk.input_digest == registries.sha256_hex(pinned)


def test_the_input_digest_is_deterministic_and_changes_with_any_input():
    uci = factories.sealed_import(date_profile=factories.UCI_FORM)
    default = runs.resolve_inputs(uci.pk)
    assert runs.resolve_inputs(uci.pk).input_digest == default.input_digest
    named = runs.resolve_inputs(uci.pk, non_product_list=("uci-online-retail-ii", 2))
    assert named.input_digest == default.input_digest
    older = runs.resolve_inputs(uci.pk, non_product_list=("uci-online-retail-ii", 1))
    assert older.input_digest != default.input_digest
    other = factories.sealed_import(date_profile=factories.UCI_FORM)
    assert runs.resolve_inputs(other.pk).input_digest != default.input_digest


def test_a_mapped_import_pins_its_declared_return_convention():
    retail = factories.sealed_import(
        date_profile=registries.SOURCE_PROFILES[("pk-retail", 1)].date_profile
    )
    refused(RefusalCode.UNKNOWN_VERSION, retail.pk)
    refused(RefusalCode.UNKNOWN_VERSION, retail.pk, return_convention="MINUS_SIGN")
    digests = set()
    for convention in registries.RETURN_CONVENTIONS:
        resolved = runs.resolve_inputs(retail.pk, return_convention=convention)
        assert resolved.as_dict()["return_convention"] == convention
        digests.add(resolved.input_digest)
    # A different convention is a different run, never a reused one.
    assert len(digests) == len(registries.RETURN_CONVENTIONS)


def test_a_legacy_import_pins_its_legacy_evidence_schema():
    legacy = runs.resolve_inputs(factories.sealed_import(version="pipeline-v1").pk)
    assert legacy.as_dict()["evidence_schema"] == "date-outcome-v1"


# --- Start, reuse and in progress (§8.2, §8.3) -----------------------------------------


def test_a_first_request_starts_one_running_run_with_its_pinned_inputs(clock):
    target = factories.sealed_import()
    started = runs.start_run(target.pk)
    assert started.outcome == runs.STARTED and started.claim_token is not None
    run = ValidationRun.objects.get()
    assert run.status == RunStatus.RUNNING
    assert run.claim_token == started.claim_token
    assert run.pinned_inputs == runs.resolve_inputs(target.pk).as_dict()
    assert run.lease_expires_at == factories.WHEN + timedelta(seconds=600)
    assert runs.completed_run(run.pk) is None


def _stage(started, rows=None):
    """Use real policy, duplicate and dataset processing on a synthetic batch."""
    target = started.run.ingestion
    records = list(StagingRecord.objects.filter(batch__ingestion=target).order_by("row_position"))
    if not records:
        records = factories.staged_records(target)
    batch = aligned(rows or [sale(), sale(invoice_no="PK-2")])
    batch.source = replace(batch.source, source_name="synthetic.csv")
    batch.ids = [record.pk for record in records]
    with patch.object(row_stage, "read_batch", return_value=batch):
        return row_stage._process_claim(started)


def test_an_identical_request_while_running_reports_in_progress_and_writes_nothing(clock):
    target = factories.sealed_import()
    first = runs.start_run(target.pk)
    pending = _stage(first)
    clock(599)
    with CaptureQueriesContext(connection) as queries:
        again = runs.start_run(target.pk)
    assert again.outcome == runs.IN_PROGRESS
    assert isinstance(again, runs.InProgress)
    assert again.run_id == first.run.pk
    assert {field.name for field in fields(again)} == {"run_id", "outcome"}
    assert not hasattr(again, "run") and not hasattr(again, "claim_token")
    assert not runs.completed_dataset_results(again.run_id).exists()
    assert writes(queries) == []
    assert not runs.completed_policy_rows(again.run_id).exists()
    finish(pending)
    assert runs.completed_dataset_results(again.run_id).count() == 8


def test_t6_a_completed_run_is_reused_without_writing(clock):
    target = factories.sealed_import()
    started = runs.start_run(target.pk)
    done = finish(_stage(started))
    assert done.status == RunStatus.COMPLETE
    assert done.summary_digest == registries.sha256_hex(done.summary)
    with CaptureQueriesContext(connection) as queries:
        reused = runs.start_run(target.pk)
    assert reused.outcome == runs.REUSED and reused.run.pk == started.run.pk
    assert writes(queries) == []
    assert ValidationRun.objects.count() == 1


def test_historical_rules_are_readable_but_never_reused_for_typed_x01():
    target = factories.sealed_import()
    pin = runs.resolve_inputs(target.pk).as_dict()
    pin["rules"] = {"version": "rules-v1", "digest": registries.RULES["rules-v1"].digest}
    historical = {"rows": 2, "classified": 1}
    previous = ValidationRun.objects.create(
        ingestion=target,
        input_digest=registries.sha256_hex(pin),
        pinned_inputs=pin,
        status=RunStatus.COMPLETE,
        claim_token=uuid4(),
        lease_expires_at=factories.WHEN + timedelta(minutes=10),
        started_at=factories.WHEN,
        finished_at=factories.WHEN,
        row_count=2,
        summary=historical,
        summary_digest=registries.sha256_hex(historical),
    )
    with CaptureQueriesContext(connection) as queries, pytest.raises(ValidationRefused) as caught:
        runs.start_run(target.pk, rules_version="rules-v1")
    assert caught.value.code == RefusalCode.UNKNOWN_VERSION and writes(queries) == []
    current = runs.start_run(target.pk)
    assert current.outcome == runs.STARTED and current.run.input_digest != previous.input_digest
    assert runs.completed_run(previous.pk).summary == historical


def test_t15a_shape_a_changed_list_gives_a_new_run_and_keeps_the_old_one(clock):
    uci = factories.sealed_import(date_profile=factories.UCI_FORM)
    first = runs.start_run(uci.pk, non_product_list=("uci-online-retail-ii", 1))
    rows = [sale(stock_code="B"), sale(stock_code="22016")]
    counts = finish(_stage(first, rows)).summary
    second = runs.start_run(uci.pk, non_product_list=("uci-online-retail-ii", 2))
    assert second.outcome == runs.STARTED and second.run.pk != first.run.pk
    changed = finish(_stage(second, rows)).summary
    assert counts["classifications"]["EXCLUDED_NON_PRODUCT"]["excluded"] == 1
    assert changed["classifications"]["EXCLUDED_NON_PRODUCT"]["excluded"] == 2
    kept = runs.completed_run(first.run.pk)
    assert kept.summary == counts
    assert kept.summary_digest == registries.sha256_hex(counts)
    assert runs.start_run(uci.pk).run.pk == second.run.pk  # default v2 reuses the second
    assert ValidationRun.objects.count() == 2


def test_the_database_allows_one_active_run_per_input_digest(clock):
    target = factories.sealed_import()
    started = runs.start_run(target.pk)
    with pytest.raises(IntegrityError), transaction.atomic():
        ValidationRun.objects.create(
            ingestion=target,
            input_digest=started.run.input_digest,
            pinned_inputs={},
            status=RunStatus.RUNNING,
            claim_token=uuid4(),
            lease_expires_at=factories.WHEN,
            started_at=factories.WHEN,
        )


# --- Leases, takeover and fencing (§8.4) -----------------------------------------------


def test_an_expired_lease_is_failed_and_a_new_run_takes_over(clock):
    target = factories.sealed_import()
    old = runs.start_run(target.pk)
    clock(600)
    new = runs.start_run(target.pk)
    assert new.outcome == runs.STARTED and new.run.pk != old.run.pk
    abandoned = ValidationRun.objects.get(pk=old.run.pk)
    assert abandoned.status == RunStatus.FAILED
    assert abandoned.failure_code == FailureCode.LEASE_EXPIRED
    assert abandoned.summary is None


def test_a_late_worker_from_an_abandoned_run_is_refused_everywhere(clock):
    target = factories.sealed_import()
    old = runs.start_run(target.pk)
    clock(601)
    new = runs.start_run(target.pk)
    with pytest.raises(RunOwnershipLost):
        with runs.run_write(old.run.pk, old.claim_token):
            pytest.fail("the old worker must not get the write block")
    with pytest.raises(RunOwnershipLost):
        runs.renew_lease(old.run.pk, old.claim_token)
    with pytest.raises(RunOwnershipLost):
        runs.fail_run(old.run.pk, old.claim_token, FailureCode.INTERNAL_ERROR, error=KeyError())
    with pytest.raises(RunOwnershipLost):
        runs.complete_run(old.run.pk, old.claim_token, row_count=0, summary={})
    with pytest.raises(RunOwnershipLost):
        runs.complete_run(new.run.pk, old.claim_token, row_count=0, summary={})
    assert ValidationRun.objects.get(pk=new.run.pk).status == RunStatus.RUNNING
    assert ValidationRun.objects.get(pk=old.run.pk).failure_code == FailureCode.LEASE_EXPIRED


def test_a_write_chunk_commits_with_a_lease_renewal_or_not_at_all(clock):
    target = factories.sealed_import()
    started = runs.start_run(target.pk)
    clock(300)
    with runs.run_write(started.run.pk, started.claim_token) as run:
        DatasetCheckResult.objects.create(run=run, check_code="DS02", status="NOT_ASSESSED")
    renewed = ValidationRun.objects.get(pk=started.run.pk).lease_expires_at
    assert renewed == factories.WHEN + timedelta(seconds=900)
    clock(100)
    with pytest.raises(ZeroDivisionError):
        with runs.run_write(started.run.pk, started.claim_token) as run:
            DatasetCheckResult.objects.create(run=run, check_code="DS01", status="PASSED")
            raise ZeroDivisionError
    assert list(DatasetCheckResult.objects.values_list("check_code", flat=True)) == ["DS02"]
    assert ValidationRun.objects.get(pk=started.run.pk).lease_expires_at == renewed
    assert runs.renew_lease(started.run.pk, started.claim_token) == factories.WHEN + timedelta(
        seconds=1000
    )


# --- Failure during a run and retry (§8.4) ---------------------------------------------


def test_a_failed_run_is_kept_with_its_code_and_location_and_a_retry_starts_anew(clock):
    target = factories.sealed_import()
    first = runs.start_run(target.pk)
    runs.fail_run(
        first.run.pk,
        first.claim_token,
        FailureCode.EVIDENCE_SCHEMA_UNEXPECTED,
        batch_number=2,
        position=7,
    )
    failed = ValidationRun.objects.get(pk=first.run.pk)
    assert (failed.status, failed.failure_code) == (
        RunStatus.FAILED,
        FailureCode.EVIDENCE_SCHEMA_UNEXPECTED,
    )
    assert (failed.failure_batch_number, failed.failure_position) == (2, 7)
    assert failed.summary is None and failed.row_count is None
    retry = runs.start_run(target.pk)
    assert retry.outcome == runs.STARTED and retry.run.pk != first.run.pk
    assert ValidationRun.objects.filter(status=RunStatus.FAILED).count() == 1


def test_an_internal_error_records_only_the_exception_class(clock):
    started = runs.start_run(factories.sealed_import().pk)
    runs.fail_run(
        started.run.pk, started.claim_token, FailureCode.INTERNAL_ERROR, error=KeyError("private")
    )
    assert ValidationRun.objects.get().failure_error_class == "KeyError"


@pytest.mark.parametrize(
    ("code", "options"),
    [
        (FailureCode.LEASE_EXPIRED, {}),
        (FailureCode.HANDOFF_RECONCILIATION_FAILED, {"error": KeyError()}),
        (FailureCode.INTERNAL_ERROR, {}),
        (FailureCode.INTERNAL_ERROR, {"error": "IdentifierLikeText"}),
        (FailureCode.INTERNAL_ERROR, {"error": KeyError(), "position": 3}),
        (FailureCode.INTERNAL_ERROR, {"error": KeyError(), "batch_number": -1}),
    ],
)
def test_failure_details_are_controlled(clock, code, options):
    started = runs.start_run(factories.sealed_import().pk)
    with pytest.raises(ValueError):
        runs.fail_run(started.run.pk, started.claim_token, code, **options)
    assert ValidationRun.objects.get().status == RunStatus.RUNNING


def test_a_changed_registry_entry_fails_the_run_at_completion(clock, monkeypatch):
    started = runs.start_run(factories.sealed_import().pk)
    changed = registries.ThresholdsEntry("thresholds-v1", "0.30", "0.05")
    monkeypatch.setattr(
        registries, "THRESHOLDS", {**registries.THRESHOLDS, "thresholds-v1": changed}
    )
    with pytest.raises(RunFailed) as caught:
        runs.complete_run(started.run.pk, started.claim_token, row_count=2, summary=Totals())
    assert caught.value.code == FailureCode.REGISTRY_DIGEST_CHANGED
    run = ValidationRun.objects.get()
    assert (run.status, run.failure_code) == (
        RunStatus.FAILED,
        FailureCode.REGISTRY_DIGEST_CHANGED,
    )
    assert run.summary is None and run.summary_digest is None


def test_completion_rejects_values_that_cannot_be_digested(clock):
    started = runs.start_run(factories.sealed_import().pk)
    with pytest.raises(ValueError):
        runs.complete_run(
            started.run.pk, started.claim_token, row_count=1, summary={"rate": float("nan")}
        )
    with pytest.raises(ValueError):
        runs.complete_run(started.run.pk, started.claim_token, row_count=-1, summary={})
    assert ValidationRun.objects.get().status == RunStatus.RUNNING


# --- The read service and the records' own guarantees ---------------------------------


def test_readers_see_rows_only_from_complete_runs(clock):
    target = factories.sealed_import()
    started = runs.start_run(target.pk)
    pending = _stage(started, [sale(), sale(unit_price="-1250")])
    readers = (
        runs.completed_row_results,
        runs.completed_field_findings,
        runs.completed_policy_rows,
        runs.completed_dataset_results,
    )
    assert all(not reader(started.run.pk).exists() for reader in readers)
    assert not runs.completed_runs(target.pk).exists()
    finish(pending)
    assert [reader(started.run.pk).count() for reader in readers] == [1, 1, 2, 8]
    assert runs.completed_runs(target.pk).get().pk == started.run.pk


def test_rows_of_a_failed_run_stay_invisible(clock):
    target = factories.sealed_import()
    started = runs.start_run(target.pk)
    with runs.run_write(started.run.pk, started.claim_token) as run:
        DatasetCheckResult.objects.create(run=run, check_code="DS02", status="NOT_ASSESSED")
    runs.fail_run(started.run.pk, started.claim_token, FailureCode.HANDOFF_RECONCILIATION_FAILED)
    assert not runs.completed_dataset_results(started.run.pk).exists()
    assert DatasetCheckResult.objects.filter(run_id=started.run.pk).count() == 1


def test_lifecycle_calls_refuse_to_run_inside_a_transaction():
    target = factories.sealed_import()
    with transaction.atomic(), pytest.raises(RuntimeError):
        runs.start_run(target.pk)
    with transaction.atomic(), pytest.raises(RuntimeError):
        runs.renew_lease(uuid4(), uuid4())


def test_manual_transaction_mode_blocks_every_lifecycle_write():
    target = factories.sealed_import()
    started = runs.start_run(target.pk)
    claim = (started.run.pk, started.claim_token)
    assert transaction.get_autocommit()
    transaction.set_autocommit(False)
    try:
        assert not connection.in_atomic_block
        with CaptureQueriesContext(connection) as queries:
            with pytest.raises(RuntimeError, match="autocommit"):
                runs.start_run(target.pk)
            with pytest.raises(RuntimeError, match="autocommit"):
                runs.renew_lease(*claim)
            with pytest.raises(RuntimeError, match="autocommit"):
                with runs.run_write(*claim):
                    pytest.fail("a chunk must not open in manual transaction mode")
            with pytest.raises(RuntimeError, match="autocommit"):
                runs.fail_run(*claim, FailureCode.HANDOFF_RECONCILIATION_FAILED)
            with pytest.raises(RuntimeError, match="autocommit"):
                runs.complete_run(*claim, row_count=2, summary={"rows": 2})
        assert writes(queries) == []
    finally:
        transaction.rollback()
        transaction.set_autocommit(True)


def test_an_unrelated_integrity_error_is_not_retried(monkeypatch):
    target = factories.sealed_import()
    calls = []

    def unrelated(**kwargs):
        calls.append(1)
        raise IntegrityError("unrelated constraint")

    monkeypatch.setattr(ValidationRun.objects, "create", unrelated)
    with pytest.raises(IntegrityError, match="unrelated constraint"):
        runs.start_run(target.pk)
    assert calls == [1]
    assert nothing_in_validation()


def test_a_real_unique_conflict_returns_only_the_observer_reply(monkeypatch):
    target = factories.sealed_import()
    first = runs.start_run(target.pk)
    original = runs._active_run
    missed = False

    def miss_once(resolved):
        nonlocal missed
        if not missed:
            missed = True
            return None
        return original(resolved)

    monkeypatch.setattr(runs, "_active_run", miss_once)
    assert runs.start_run(target.pk) == runs.InProgress(first.run.pk)
    assert ValidationRun.objects.count() == 1


def test_a_new_list_grant_preserves_the_old_request_and_its_digest(monkeypatch):
    target = factories.sealed_import()
    old = runs.start_run(target.pk)
    name = "pk-presentation"
    extra = registries.NonProductList(name, 2, frozenset({"SYNTHETIC"}))
    monkeypatch.setattr(
        registries, "NON_PRODUCT_LISTS", {**registries.NON_PRODUCT_LISTS, (name, 2): extra}
    )
    grant = registries.ListGrant(name, 1, 2, make_default=True)
    monkeypatch.setattr(registries, "LIST_GRANTS", (grant,))
    assert len(registries.profiles_matching(factories.PK_FORM)) == 1
    explicit = runs.resolve_inputs(target.pk, non_product_list=(name, 1))
    assert explicit.input_digest == old.run.input_digest
    changed = runs.resolve_inputs(target.pk)
    assert changed.input_digest != old.run.input_digest
    assert changed.pinned["non_product_list"]["digest"] == extra.digest
    finish(_stage(old))
    assert runs.start_run(target.pk, non_product_list=(name, 1)).outcome == runs.REUSED
    assert runs.start_run(target.pk).outcome == runs.STARTED


def test_bad_grants_cannot_redefine_a_list_or_select_an_unregistered_version(monkeypatch):
    profile = registries.SOURCE_PROFILES[("pk-presentation", 1)]
    for version in (1, 99):
        grant = registries.ListGrant(profile.name, profile.version, version)
        monkeypatch.setattr(registries, "LIST_GRANTS", (grant,))
        with pytest.raises(ValueError, match="grant"):
            registries.list_policy(profile)


def test_only_aggregate_counts_enter_the_summary_and_digest():
    started = runs.start_run(factories.sealed_import().pk)
    claim = (started.run.pk, started.claim_token)
    for bad in (
        {"run_id": str(started.run.pk)},
        {"finished_at": "today"},
        {"external_customer_id": "synthetic"},
        {"classified": {"value": "synthetic"}},
        {"classified": True},
        {"classified": -1},
        {"classified": 3},
        {"rows": 1},
    ):
        with pytest.raises(ValueError):
            runs.complete_run(*claim, row_count=2, summary={"rows": 2, **bad})
    assert runs.completed_run(started.run.pk) is None
    first = finish(_stage(started))
    other = runs.start_run(factories.sealed_import().pk)
    second = finish(_stage(other))
    assert len(first.summary["dataset_checks"]) == 8
    assert first.pk != second.pk
    assert first.summary_digest == second.summary_digest


def _policy(run, record, **overrides):
    fields = {
        "run": run,
        "staged_record": record,
        "batch_number": 0,
        "position": record.row_position,
        "passes_v5_publication_checks": True,
        "passes_v5_product_demand_checks": True,
        "passes_v5_customer_value_checks": True,
        "duplicate_key": bytes([record.row_position]) * 32,
    }
    fields.update(overrides)
    return RowPolicyStatus(**fields)


def test_policy_rows_enforce_one_first_occurrence_and_consistent_flags(clock):
    target = factories.sealed_import(rows=3)
    first, second, third = factories.staged_records(target, count=3)
    started = runs.start_run(target.pk)
    run = started.run
    _policy(run, first, duplicate_key=b"k" * 32).save()
    with pytest.raises(IntegrityError), transaction.atomic():
        _policy(run, second, duplicate_key=b"k" * 32).save()  # a second first occurrence
    _policy(run, second, duplicate_key=b"k" * 32, duplicate_of=first).save()  # a repeat
    for bad in (
        {"duplicate_key": b"short"},
        {"passes_v5_publication_checks": False},  # product demand passes, publication not
        {"passes_v5_product_demand_checks": False},  # customer value passes, demand not
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            _policy(run, third, **bad).save()
    with pytest.raises(IntegrityError), transaction.atomic():
        _policy(run, first, duplicate_key=b"z" * 32).save()  # one status per staged row


def test_row_results_enforce_the_shape_of_each_kind(clock):
    target = factories.sealed_import()
    first, second = factories.staged_records(target, count=2)
    run = runs.start_run(target.pk).run
    base = {
        "run": run,
        "staged_record": second,
        "batch_number": 0,
        "position": 1,
        "source_name": "synthetic.csv",
    }
    RowCheckResult.objects.create(
        **base,
        check_code="POSSIBLE_DUPLICATE",
        status="POSSIBLE_DUPLICATE",
        first_staged_record=first,
        duplicate_basis="NOT_CONFIRMED",
        unconfirmed_fields=[["external_customer_id", "precision"]],
    )
    for bad in (
        {"check_code": "POSSIBLE_DUPLICATE", "status": "POSSIBLE_DUPLICATE"},  # no link
        {  # a link without a basis
            "check_code": "POSSIBLE_DUPLICATE",
            "status": "POSSIBLE_DUPLICATE",
            "first_staged_record": second,
        },
        {"check_code": "UNIT_PRICE_NEGATIVE", "status": "POSSIBLE_DUPLICATE"},
        {
            "check_code": "UNIT_PRICE_NEGATIVE",
            "status": "FLAGGED",
            "duplicate_basis": "CONFIRMED",
        },
        {"check_code": "NOT_A_CHECK", "status": "FLAGGED"},
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            RowCheckResult.objects.create(**{**base, "staged_record": first, **bad})
    RowCheckResult.objects.create(
        **base, check_code="SIGN_CONFLICT_UNEXPLAINED", status="NOT_ASSESSED"
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        RowCheckResult.objects.create(
            **base, check_code="SIGN_CONFLICT_UNEXPLAINED", status="FLAGGED"
        )


def test_run_states_are_enforced_by_the_database(clock):
    target = factories.sealed_import()
    run = runs.start_run(target.pk).run
    for bad in (
        {"status": RunStatus.COMPLETE},  # no summary, digest, count or finish time
        {"status": RunStatus.FAILED, "finished_at": factories.WHEN},  # no failure code
        {"summary": {"rows": 1}},  # a RUNNING run has no summary
        {"failure_position": 1},  # a location without a failure
        {  # complete without a summary digest
            "status": RunStatus.COMPLETE,
            "finished_at": factories.WHEN,
            "row_count": 1,
            "summary": {"rows": 1},
        },
    ):
        with pytest.raises(IntegrityError), transaction.atomic():
            ValidationRun.objects.filter(pk=run.pk).update(**bad)
