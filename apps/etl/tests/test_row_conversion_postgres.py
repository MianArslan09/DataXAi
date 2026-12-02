"""Volume 4.9 Gate 4: row-level conversion outcomes against disposable PostgreSQL.

Covers docs/etl-row-conversion-outcomes.md test plan 6.2: a three-fault row
through persistence and retry (12), tampered evidence (13), re-running a batch
that failed under a legacy version (14, 15), bound CSV and XLSX ingestion with
receipt recheck and unchanged fingerprints (16), first activation and the
activation guard (17), the staging baseline (19), a direct call on an
unactivated database (20), the guarded binding and completion entry points (21,
22), a direct call to the ledger writer (24) and a retried failed binding (25).

Each test activates its own unique row-conversion version name in its own
activation folder, so tests sharing the module's disposable database never see
each other's records as collisions.
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pandas as pd
import pytest
from django.db import connections
from django.test.utils import CaptureQueriesContext
from scripts import run_presentation_ingestion as runner

from etl import ingestion_completion as service
from etl import transformation_attempts as attempts
from etl.attempt_claims import claim_attempt
from etl.exceptions import (
    AttemptConflictError,
    AttemptIntegrityError,
    AttemptRegistrationError,
    StagingIntegrityError,
)
from etl.models import (
    IngestionCompletionProof,
    PipelineRun,
    StagingBatch,
    StagingIngestion,
    StagingRecord,
    TransformationAttempt,
    TransformationRecordResult,
)
from etl.pipeline_runs import run_staged_batch, stage_and_run_batch
from etl.sources.contract import CANONICAL_COLUMNS, SourceBatch
from etl.staging import stage_source_batch
from etl.staging_reader import load_source_batch
from etl.tests.test_source_snapshots import store as store
from etl.tests.test_source_snapshots import workbook
from etl.tests.test_staging_constraints import staging_postgres as staging_postgres
from etl.tests.test_staging_persistence import application_postgres as application_postgres
from etl.transformation_attempts import activate_version, complete_attempt, register_attempt
from etl.transforms import AliasMapper, DateNormalizer, date_contract
from etl.transforms.date_contract import SourceDateProfile

PROFILE = SourceDateProfile(
    name="pk-test",
    date_order="DMY",
    timezone="Asia/Karachi",
    provenance="Synthetic test specification",
)
LEGACY = "pipeline-v1"
CLEAN = ["PK-1", "APP-1", "Kurta", "2", "2025-03-04 21:30:00", "2500", "PKC-1", "Pakistan"]
# One row, three faults: an impossible date, an unreadable quantity and price.
TRIPLE = ["PK-2", "APP-1", "Kurta", "two", "2025-02-30 10:00:00", "Rs. 1,250", "PKC-1", "Pakistan"]
CLEAN_EVIDENCE = {
    "schema": "interpretation-outcome-v2",
    "timezone_status": "UTC_NORMALIZED",
    "timezone_origin": "source_profile",
    "issue_code": None,
    "conversion_issues": [],
}
TRIPLE_EVIDENCE = {
    "schema": "interpretation-outcome-v2",
    "timezone_status": "UNRESOLVED",
    "timezone_origin": "unspecified",
    "issue_code": "INVALID_CALENDAR_DATE",
    "conversion_issues": [
        {"field": "quantity", "code": "QUANTITY_UNPARSEABLE"},
        {"field": "unit_price", "code": "PRICE_UNPARSEABLE"},
    ],
}


@pytest.fixture
def version(monkeypatch, settings, tmp_path):
    """A unique, registered but not yet activated row-conversion version."""
    name = f"interpretation-v2-t{uuid4().hex[:12]}"
    monkeypatch.setattr(
        date_contract, "ROW_CONVERSION_VERSIONS", date_contract.ROW_CONVERSION_VERSIONS | {name}
    )
    folder = tmp_path / "activation"
    folder.mkdir()
    settings.ETL_ACTIVATION_DIR = str(folder)
    return name


@pytest.fixture
def activated(version):
    record = activate_version(transformation_version=version)
    assert record["already_activated"] is False
    return version


@pytest.fixture
def ingestion():
    return StagingIngestion.objects.create(source_kind="CSV", source_reference="dirty.csv")


def source(rows, number=0):
    frame = pd.DataFrame(rows, columns=list(CANONICAL_COLUMNS), dtype=object)
    return SourceBatch(frame, "csv:dirty.csv", number, datetime(2026, 12, 2, tzinfo=timezone.utc))


def run(ingestion, batch, key, version):
    return stage_and_run_batch(
        ingestion_id=ingestion.pk,
        batch=batch,
        attempt_key=key,
        profile=PROFILE,
        transformation_version=version,
        claim_ttl_seconds=60,
    )


def rerun(ingestion, number, key, version):
    return run_staged_batch(
        ingestion_id=ingestion.pk,
        batch_number=number,
        attempt_key=key,
        profile=PROFILE,
        transformation_version=version,
        claim_ttl_seconds=60,
    )


def ledger(key):
    return list(
        TransformationRecordResult.objects.filter(attempt__attempt_key=key)
        .order_by("batch__batch_number", "staged_record__row_position")
        .values_list("pk", "staged_record__row_position", "outcome", "interpretation_evidence")
    )


def attempt_state(pk):
    return TransformationAttempt.objects.filter(pk=pk).values().get()


def staging_snapshot(ingestion, number):
    staged = StagingBatch.objects.get(ingestion=ingestion, batch_number=number)
    records = StagingRecord.objects.filter(batch=staged).order_by("row_position")
    return (
        staged.header,
        staged.content_hash,
        list(records.values_list("row_position", "record_payload")),
    )


# --- 12: three faults on one row survive persistence and retry ------------------------


def test_three_faults_on_one_row_survive_persistence_and_retry(ingestion, activated):
    key = uuid4()
    assert run(ingestion, source([CLEAN, TRIPLE]), key, activated).status == "succeeded"
    saved = ledger(key)
    assert [(position, outcome) for _, position, outcome, _ in saved] == [
        (0, "SAFE"),
        (1, "UNRESOLVED"),
    ]
    assert [evidence for *_, evidence in saved] == [CLEAN_EVIDENCE, TRIPLE_EVIDENCE]
    attempt = TransformationAttempt.objects.get(attempt_key=key)
    assert (attempt.safe_row_count, attempt.unresolved_row_count) == (1, 1)

    assert rerun(ingestion, 0, key, activated).status == "succeeded"
    assert ledger(key) == saved  # identical evidence, same records, no duplicates
    attempt.refresh_from_db()
    assert (attempt.safe_row_count, attempt.unresolved_row_count) == (1, 1)
    assert TransformationRecordResult.objects.filter(attempt=attempt).count() == 2


# --- 13: tampered evidence is rejected on retry ---------------------------------------


@pytest.mark.parametrize(
    "tamper",
    [
        lambda e: {k: v for k, v in e.items() if k != "conversion_issues"}
        | {"schema": "date-outcome-v1"},
        lambda e: {**e, "conversion_issues": [{"field": "quantity", "code": "PRICE_UNPARSEABLE"}]},
        lambda e: {
            **e,
            "conversion_issues": [
                {"field": "quantity", "code": "QUANTITY_FRACTIONAL"},
                {"field": "unit_price", "code": "PRICE_UNPARSEABLE"},
            ],
        },
    ],
    ids=["v1-under-v2", "code-on-wrong-field", "altered-code"],
)
def test_tampered_v2_evidence_is_rejected(ingestion, activated, tamper):
    key = uuid4()
    run(ingestion, source([CLEAN, TRIPLE]), key, activated)
    result_pk, _, _, evidence = ledger(key)[1]
    TransformationRecordResult.objects.filter(pk=result_pk).update(
        interpretation_evidence=tamper(evidence)
    )
    with pytest.raises((AttemptIntegrityError, AttemptConflictError)):
        rerun(ingestion, 0, key, activated)


def test_v2_evidence_under_a_legacy_version_is_rejected(ingestion):
    key = uuid4()
    assert run(ingestion, source([CLEAN]), key, LEGACY).status == "succeeded"
    result_pk, _, _, evidence = ledger(key)[0]
    assert evidence["schema"] == "date-outcome-v1"
    TransformationRecordResult.objects.filter(pk=result_pk).update(
        interpretation_evidence={
            **evidence,
            "schema": "interpretation-outcome-v2",
            "conversion_issues": [],
        }
    )
    with pytest.raises((AttemptIntegrityError, AttemptConflictError)):
        rerun(ingestion, 0, key, LEGACY)


# --- 14, 15: a legacy failure, then the same unbound batch under the new version -------


def test_legacy_failure_then_rerun_under_the_new_version(ingestion, activated):
    old_key, new_key = uuid4(), uuid4()
    failed = run(ingestion, source([CLEAN, TRIPLE]), old_key, LEGACY)
    assert failed.status == "failed"
    old = TransformationAttempt.objects.get(attempt_key=old_key)
    assert (old.status, old.failure_code) == ("FAILED", "TYPE_CONVERSION_ERROR")
    assert not TransformationRecordResult.objects.filter(attempt=old).exists()
    before = attempt_state(old.pk)

    assert rerun(ingestion, 0, new_key, activated).status == "succeeded"
    assert [outcome for _, _, outcome, _ in ledger(new_key)] == ["SAFE", "UNRESOLVED"]
    assert attempt_state(old.pk) == before  # the failed attempt is untouched


# --- 16, and 17's clean case: bound CSV then XLSX in one activated database -------------


def _bind_and_complete(path, kind, scope, version):
    ingestion = StagingIngestion.objects.create(source_kind=kind, source_reference=path.name)
    key = uuid4()
    service.bind_file_ingestion(
        ingestion_id=ingestion.pk,
        input_path=path,
        scope=scope,
        execution_key=key,
        profile=PROFILE,
        transformation_version=version,
    )
    proof = service.complete_bound_ingestion(ingestion_id=ingestion.pk, claim_ttl_seconds=60)
    return ingestion, key, proof


def _check_bound(ingestion, key, proof, version):
    proof.refresh_from_db()
    ingestion.refresh_from_db()
    assert ingestion.status == "COMPLETE"
    assert (proof.source_rows, proof.safe_rows, proof.unresolved_rows) == (3, 2, 1)
    assert proof.successful_batches == proof.staged_batches == 2
    assert [outcome for _, _, outcome, _ in ledger(key)] == ["SAFE", "UNRESOLVED", "SAFE"]

    fingerprints = dict(
        StagingBatch.objects.filter(ingestion=ingestion).values_list("batch_number", "content_hash")
    )
    for number in sorted(fingerprints):
        assert rerun(ingestion, number, key, version).status == "succeeded"
    assert (
        dict(
            StagingBatch.objects.filter(ingestion=ingestion).values_list(
                "batch_number", "content_hash"
            )
        )
        == fingerprints
    )
    with CaptureQueriesContext(connections["default"]) as activity:
        again = service.complete_bound_ingestion(ingestion_id=ingestion.pk, claim_ttl_seconds=60)
    assert again.receipt_digest == proof.receipt_digest
    assert not any(
        q["sql"].lstrip().split()[0].upper() in ("UPDATE", "INSERT", "DELETE") for q in activity
    )


def test_bound_csv_then_xlsx_complete_in_one_activated_database(store, tmp_path, activated):
    header = list(CANONICAL_COLUMNS)
    rows = [
        CLEAN,
        TRIPLE,
        ["PK-3", "APP-1", "Kurta", "1", "2025-03-05 10:00:00", "990", "", "Pakistan"],
    ]
    path = tmp_path / "dirty.csv"
    lines = [",".join(header)] + [
        ",".join(f'"{value}"' if "," in value else value for value in row) for row in rows
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ingestion, key, proof = _bind_and_complete(
        path, "CSV", service.CsvScope(path.name, 2), activated
    )
    _check_bound(ingestion, key, proof, activated)

    # The CSV run's own attempts and proof must not block the next run.
    book = workbook(
        tmp_path, {"Year 2024": [header, rows[0], rows[1]], "Year 2025": [header, rows[2]]}
    )
    ingestion, key, proof = _bind_and_complete(
        book, "EXCEL", service.ExcelScope(book.name, 2), activated
    )
    _check_bound(ingestion, key, proof, activated)


# --- 17: first activation refuses historical uses; the guard refuses old records -----


def test_a_historical_attempt_blocks_first_activation(ingestion, version, settings):
    stage_source_batch(ingestion_id=ingestion.pk, batch=source([CLEAN]))
    register_attempt(
        ingestion_id=ingestion.pk,
        batch_number=0,
        attempt_key=uuid4(),
        profile=PROFILE,
        transformation_version=version,
    )
    with pytest.raises(AttemptRegistrationError, match="already used in this database"):
        activate_version(transformation_version=version)
    assert list(Path(settings.ETL_ACTIVATION_DIR).iterdir()) == []


def _old_csv(tmp_path, name="old.csv"):
    path = tmp_path / name
    path.write_text(",".join(CANONICAL_COLUMNS) + "\n" + ",".join(CLEAN) + "\n", encoding="utf-8")
    return path


def _bind(path, version, key=None):
    ingestion = StagingIngestion.objects.create(source_kind="CSV", source_reference=path.name)
    service.bind_file_ingestion(
        ingestion_id=ingestion.pk,
        input_path=path,
        scope=service.CsvScope(path.name, 2),
        execution_key=key or uuid4(),
        profile=PROFILE,
        transformation_version=version,
    )
    return ingestion


def test_a_historical_proof_blocks_first_activation(store, tmp_path, version, monkeypatch):
    # A binding made before the activation guard existed: seed it with the guard off.
    with monkeypatch.context() as patch:
        patch.setattr(service, "activation_time", lambda version: None)
        _bind(_old_csv(tmp_path), version)
    with pytest.raises(AttemptRegistrationError, match="already used in this database"):
        activate_version(transformation_version=version)


# --- 21, 22 (Codex Gate 4 review, B1): the lower-level completion API is guarded too ---


def test_binding_an_unactivated_version_writes_nothing(store, tmp_path, version):
    ingestion = StagingIngestion.objects.create(source_kind="CSV", source_reference="old.csv")
    snapshots_before = sorted(p.name for p in store.rglob("*"))
    with pytest.raises(AttemptRegistrationError, match="not activated"):
        service.bind_file_ingestion(
            ingestion_id=ingestion.pk,
            input_path=_old_csv(tmp_path),
            scope=service.CsvScope("old.csv", 2),
            execution_key=uuid4(),
            profile=PROFILE,
            transformation_version=version,
        )
    assert not IngestionCompletionProof.objects.filter(pk=ingestion.pk).exists()
    assert sorted(p.name for p in store.rglob("*")) == snapshots_before  # no snapshot captured
    # The name is still unused, so first activation remains possible.
    assert activate_version(transformation_version=version)["already_activated"] is False


def test_completion_refuses_before_staging_when_not_activated(store, tmp_path, activated, settings):
    ingestion = _bind(_old_csv(tmp_path), activated)
    for record in Path(settings.ETL_ACTIVATION_DIR).iterdir():
        record.unlink()  # the activation record is gone (wrong folder, lost file)
    with pytest.raises(AttemptRegistrationError, match="not activated"):
        service.complete_bound_ingestion(ingestion_id=ingestion.pk, claim_ttl_seconds=60)
    assert not StagingBatch.objects.filter(ingestion=ingestion).exists()


def test_completion_refuses_a_binding_older_than_activation(store, tmp_path, version, monkeypatch):
    # Bindings are immutable (a database trigger), so the old binding is made the way
    # it really arises: bound first, with no guard, and an activation record written
    # afterwards, as a backup restored over an activated database would leave it.
    with monkeypatch.context() as patch:
        patch.setattr(service, "activation_time", lambda version: None)
        ingestion = _bind(_old_csv(tmp_path), version)
    monkeypatch.setattr(attempts, "version_usage", lambda **kw: {"attempts": 0, "proofs": 0})
    record = activate_version(transformation_version=version)
    proof = IngestionCompletionProof.objects.get(pk=ingestion.pk)
    assert proof.bound_at < datetime.fromisoformat(record["activated_at"])
    with pytest.raises(StagingIntegrityError, match="bound before"):
        service.complete_bound_ingestion(ingestion_id=ingestion.pk, claim_ttl_seconds=60)
    assert not StagingBatch.objects.filter(ingestion=ingestion).exists()
    ingestion.refresh_from_db()
    assert ingestion.status == "OPEN"


def test_a_record_older_than_activation_is_refused(ingestion, activated):
    stage_source_batch(ingestion_id=ingestion.pk, batch=source([CLEAN]))
    key = uuid4()
    old = register_attempt(
        ingestion_id=ingestion.pk,
        batch_number=0,
        attempt_key=key,
        profile=PROFILE,
        transformation_version=activated,
    )
    TransformationAttempt.objects.filter(pk=old.pk).update(
        registered_at=old.registered_at - timedelta(days=1)
    )
    before = attempt_state(old.pk)
    with pytest.raises(AttemptIntegrityError, match="registered before"):
        rerun(ingestion, 0, key, activated)
    assert attempt_state(old.pk) == before
    assert not PipelineRun.objects.filter(attempt_id=old.pk).exists()
    assert not TransformationRecordResult.objects.filter(attempt_id=old.pk).exists()


# --- 19: staging is unchanged from the moment it was staged -------------------------


def test_staging_matches_its_post_staging_baseline(ingestion, activated):
    stage_source_batch(ingestion_id=ingestion.pk, batch=source([CLEAN, TRIPLE]))
    baseline = staging_snapshot(ingestion, 0)

    key = uuid4()
    assert rerun(ingestion, 0, key, activated).status == "succeeded"
    assert staging_snapshot(ingestion, 0) == baseline  # after the first interpretation
    assert rerun(ingestion, 0, key, activated).status == "succeeded"
    assert staging_snapshot(ingestion, 0) == baseline  # after the retry
    assert rerun(ingestion, 0, uuid4(), LEGACY).status == "failed"
    assert staging_snapshot(ingestion, 0) == baseline  # a failed legacy attempt too


# --- 20: a direct call on an unactivated database ------------------------------------


def test_direct_calls_on_an_unactivated_database_stop_first(ingestion, version, monkeypatch):
    stage_source_batch(ingestion_id=ingestion.pk, batch=source([CLEAN, TRIPLE]))
    old = register_attempt(
        ingestion_id=ingestion.pk,
        batch_number=0,
        attempt_key=uuid4(),
        profile=PROFILE,
        transformation_version=version,
    )
    before = attempt_state(old.pk)
    attempts_before = TransformationAttempt.objects.count()
    batches_before = StagingBatch.objects.count()

    with pytest.raises(AttemptRegistrationError, match="not activated"):
        rerun(ingestion, 0, old.attempt_key, version)
    with pytest.raises(AttemptRegistrationError, match="not activated"):
        rerun(ingestion, 0, uuid4(), version)
    with pytest.raises(AttemptRegistrationError, match="not activated"):
        run(ingestion, source([CLEAN], number=1), uuid4(), version)
    assert attempt_state(old.pk) == before
    assert TransformationAttempt.objects.count() == attempts_before
    assert StagingBatch.objects.count() == batches_before
    assert not PipelineRun.objects.filter(attempt_id=old.pk).exists()
    assert not TransformationRecordResult.objects.filter(attempt_id=old.pk).exists()

    # First activation is refused here, because the old attempt uses the name. If a
    # record exists anyway (a backup restored over an activated database), the old
    # attempt still stops: it predates the activation time.
    with pytest.raises(AttemptRegistrationError):
        activate_version(transformation_version=version)
    monkeypatch.setattr(attempts, "version_usage", lambda **kw: {"attempts": 0, "proofs": 0})
    activate_version(transformation_version=version)
    with pytest.raises(AttemptIntegrityError, match="registered before"):
        rerun(ingestion, 0, old.attempt_key, version)
    assert attempt_state(old.pk) == before


# --- 24 (Codex second review, B1): the ledger writer checks activation itself ---------


def _claimed(ingestion, version):
    attempt = register_attempt(
        ingestion_id=ingestion.pk,
        batch_number=0,
        attempt_key=uuid4(),
        profile=PROFILE,
        transformation_version=version,
    )
    return attempt, claim_attempt(attempt_id=attempt.pk, ttl_seconds=60)


def test_completing_directly_needs_activation(ingestion, version, monkeypatch):
    stage_source_batch(ingestion_id=ingestion.pk, batch=source([CLEAN, TRIPLE]))
    mapped = AliasMapper().transform(load_source_batch(ingestion_id=ingestion.pk, batch_number=0))
    result = DateNormalizer(PROFILE, row_conversion=True).apply(mapped)

    def complete(attempt, claim):
        return complete_attempt(
            attempt_id=attempt.pk, result=result, transformation_version=version, claim=claim
        )

    # A running, claimed attempt with a valid result, completed without the pipeline.
    old, old_claim = _claimed(ingestion, version)
    before = attempt_state(old.pk)
    with pytest.raises(AttemptRegistrationError, match="not activated"):
        complete(old, old_claim)
    assert attempt_state(old.pk) == before
    assert not TransformationRecordResult.objects.filter(attempt_id=old.pk).exists()

    # Activated afterwards (as a restored backup would leave it): the attempt is older.
    monkeypatch.setattr(attempts, "version_usage", lambda **kw: {"attempts": 0, "proofs": 0})
    activate_version(transformation_version=version)
    with pytest.raises(AttemptIntegrityError, match="registered before"):
        complete(old, old_claim)
    assert attempt_state(old.pk) == before
    assert not TransformationRecordResult.objects.filter(attempt_id=old.pk).exists()

    # Control: the same direct calls succeed for an attempt registered after activation,
    # so the refusals above come from the activation check, not from the setup.
    new, new_claim = _claimed(ingestion, version)
    assert complete(new, new_claim).status == "SUCCEEDED"
    assert ledger(new.attempt_key)[1][1:] == (1, "UNRESOLVED", TRIPLE_EVIDENCE)


# --- 25 (Codex second review, B2): the runner can retry a failed binding ---------------


def test_a_failed_binding_can_be_retried_with_the_same_ingestion_id(store, tmp_path, activated):
    path = _old_csv(tmp_path, "retry.csv")
    original = path.read_bytes()
    declared = runner.sha256(path)  # what the runner's digest check accepted
    ingestion_id, key = uuid4(), uuid4()

    def bind():
        return service.bind_file_ingestion(
            ingestion_id=ingestion_id,
            input_path=path,
            scope=service.CsvScope(path.name, 2),
            execution_key=key,
            profile=PROFILE,
            transformation_version=activated,
            expected_sha256=declared,
        )

    assert runner.open_ingestion(ingestion_id, "CSV", path.name)[1] is False
    path.write_bytes(original + ",".join(CLEAN).encode("utf-8") + b"\n")  # changed after the check
    with pytest.raises(StagingIntegrityError, match="differs from the declared snapshot"):
        bind()
    assert not IngestionCompletionProof.objects.filter(pk=ingestion_id).exists()

    # Only the exact empty leftover is reused: not under another file name or type.
    with pytest.raises(ValueError, match="INGESTION_EXISTS"):
        runner.open_ingestion(ingestion_id, "CSV", "other.csv")
    with pytest.raises(ValueError, match="INGESTION_EXISTS"):
        runner.open_ingestion(ingestion_id, "EXCEL", path.name)

    path.write_bytes(original)  # the correct file is back
    ingestion, reused = runner.open_ingestion(ingestion_id, "CSV", path.name)
    assert reused is True and ingestion.pk == ingestion_id
    bind()
    proof = service.complete_bound_ingestion(ingestion_id=ingestion_id, claim_ttl_seconds=60)
    assert (proof.staged_rows, proof.safe_rows, proof.unresolved_rows) == (1, 1, 0)

    # Once bound and staged, the ingestion is never reused.
    with pytest.raises(ValueError, match="INGESTION_EXISTS"):
        runner.open_ingestion(ingestion_id, "CSV", path.name)
