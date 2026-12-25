"""Volume S1.1: mapped CSV and XLSX imports through binding, sealing and recovery.

Runs against the project's UUID-named disposable PostgreSQL database. All shop
layouts, names, codes and phone numbers are invented (see test_column_mapping.py).
"""

import json
import logging
from copy import deepcopy
from uuid import uuid4

import pandas as pd
import pytest
from django.db import IntegrityError, connections, transaction
from django.test.utils import CaptureQueriesContext

from etl import ingestion_completion as service
from etl import source_snapshots as snapshots
from etl.column_mapping import ColumnMapping
from etl.exceptions import StagingIntegrityError
from etl.models import (
    IngestionCompletionProof,
    PipelineRun,
    StagingBatch,
    StagingIngestion,
    StagingRecord,
    TransformationRecordResult,
)
from etl.staging_reader import load_source_batch
from etl.tests.test_column_mapping import (
    LAYOUTS,
    PHONE,
    SHOP_NAMES,
    SPEND,
    UNITS,
    keys,
    layout_rows,
    mapping_for,
    totals,
    write_csv,
)
from etl.tests.test_row_conversion_postgres import activated as activated
from etl.tests.test_row_conversion_postgres import version as version
from etl.tests.test_source_snapshots import store as store
from etl.tests.test_source_snapshots import workbook
from etl.tests.test_staging_constraints import staging_postgres as staging_postgres
from etl.tests.test_staging_persistence import application_postgres as application_postgres
from etl.transforms.date_contract import SourceDateProfile

PROFILE = SourceDateProfile(
    name="pk-mapping-test",
    date_order="DMY",
    timezone="Asia/Karachi",
    provenance="Synthetic test specification",
)
HEADER = [column for column, _, _ in LAYOUTS["pos"]]


def core_mapping(version=1):
    """The POS layout without its optional city and status columns."""
    return ColumnMapping.create(
        header=HEADER,
        pairs=[(c, f) for c, f, _ in LAYOUTS["pos"] if f and f not in ("city", "order_status")],
        version=version,
    )


def pos_file(tmp_path, kind):
    if kind == "CSV":
        return write_csv(tmp_path, "pos.csv", HEADER, layout_rows("pos"))
    return workbook(tmp_path, {"Sales": [HEADER, *layout_rows("pos", native=True)]})


def scope_for(kind, path, mapping, batch_size=3):
    if kind == "CSV":
        return service.CsvScope(path.name, batch_size, mapping=mapping)
    return service.ExcelScope(path.name, batch_size, None, mapping)


def bind(path, kind, scope, version):
    ingestion = StagingIngestion.objects.create(source_kind=kind, source_reference=path.name)
    arguments = dict(
        ingestion_id=ingestion.pk,
        input_path=path,
        scope=scope,
        execution_key=uuid4(),
        profile=PROFILE,
        transformation_version=version,
    )
    return service.bind_file_ingestion(**arguments), arguments


def complete(ingestion_id):
    return service.complete_bound_ingestion(ingestion_id=ingestion_id, claim_ttl_seconds=60)


def staged(ingestion_id):
    numbers = (
        StagingBatch.objects.filter(ingestion_id=ingestion_id)
        .order_by("batch_number")
        .values_list("batch_number", flat=True)
    )
    return [load_source_batch(ingestion_id=ingestion_id, batch_number=n) for n in numbers]


def direct(path, kind, mapping, batch_size=3):
    identity = snapshots.capture_snapshot(path)
    opener = snapshots.open_snapshot_csv if kind == "CSV" else snapshots.open_snapshot_excel
    with opener(identity, filename=path.name, batch_size=batch_size, mapping=mapping) as reading:
        return list(reading)


def stored_text(ingestion_id):
    """Every staged column value and header for the ingestion, as text."""
    rows = StagingRecord.objects.filter(batch__ingestion_id=ingestion_id).values()
    headers = StagingBatch.objects.filter(ingestion_id=ingestion_id).values()
    return json.dumps([list(rows), list(headers)], default=str, ensure_ascii=False)


@pytest.mark.parametrize("kind", ["CSV", "EXCEL"])
def test_mapped_file_binds_completes_seals_and_is_recognised_again(
    store, tmp_path, activated, kind, monkeypatch, caplog
):
    caplog.set_level(logging.DEBUG)
    path = pos_file(tmp_path, kind)
    mapping = mapping_for("pos", version=1)
    proof, arguments = bind(path, kind, scope_for(kind, path, mapping), activated)
    recipe = proof.parser_recipe
    assert recipe["contract"] == "file-parser-v2" and proof.proof_version == 1
    assert (recipe["mapping_digest"], recipe["mapping_version"]) == (mapping.digest, 1)
    assert service.bind_file_ingestion(**arguments).bound_at == proof.bound_at

    sealed = complete(proof.pk)
    sealed.refresh_from_db()
    sealed.ingestion.refresh_from_db()
    assert sealed.ingestion.status == "COMPLETE" and sealed.sealed_at is not None
    assert (sealed.source_batches, sealed.source_rows, sealed.staged_rows) == (2, 4, 4)
    assert sealed.safe_rows + sealed.unresolved_rows == 4

    batches = staged(proof.pk)
    expected = direct(path, kind, mapping)
    source_kind = "CSV" if kind == "CSV" else "EXCEL"
    for stored, read in zip(batches, expected, strict=True):
        pd.testing.assert_frame_equal(stored.data, read.data)
        assert keys(stored, source_kind) == keys(read, source_kind)
        assert list(stored.data.columns) == list(mapping.staged_columns)
    assert totals(batches) == (UNITS, SPEND)
    assert batches[0].data["city"].tolist() == ["Lahore", "Lahore", "Karachi"]

    # Recognised again: the sealed receipt is checked without reopening the file.
    for name in ("open_snapshot_csv", "open_snapshot_excel"):
        monkeypatch.setattr(service, name, lambda *a, **k: pytest.fail("source reopened"))
    with CaptureQueriesContext(connections["default"]) as activity:
        assert complete(proof.pk).receipt_digest == sealed.receipt_digest
    assert not any(
        q["sql"].lstrip().split()[0].upper() in ("UPDATE", "INSERT", "DELETE") for q in activity
    )

    # Nothing personal or from unmapped columns was stored or logged.
    text = stored_text(proof.pk)
    assert PHONE not in text and "7777.77" not in text and "9,999.99" not in text
    assert PHONE not in json.dumps(recipe)
    logged = "\n".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)
    etl_logged = "\n".join(
        f"{r.getMessage()} {r.__dict__}" for r in caplog.records if r.name.startswith("etl")
    )
    assert any(r.getMessage() == "completion.traversal" for r in caplog.records)
    assert PHONE not in logged and not any(name in etl_logged for name in SHOP_NAMES)


@pytest.mark.parametrize("kind", ["CSV", "EXCEL"])
def test_binding_locks_the_mapping(store, tmp_path, activated, kind):
    path = pos_file(tmp_path, kind)
    proof, arguments = bind(path, kind, scope_for(kind, path, core_mapping()), activated)
    for other in (core_mapping(version=2), mapping_for("pos"), None):
        with pytest.raises(StagingIntegrityError, match="Conflicting ingestion binding"):
            service.bind_file_ingestion(**arguments | {"scope": scope_for(kind, path, other)})

    stored = IngestionCompletionProof.objects.get(pk=proof.pk)
    tampered = deepcopy(stored.parser_recipe)
    tampered["mapping"]["fields"]["unit_price"] = "Amount"
    with pytest.raises(IntegrityError), transaction.atomic():
        IngestionCompletionProof.objects.filter(pk=proof.pk).update(parser_recipe=tampered)
    # Even an in-memory change (or a privileged edit) is refused before any reading.
    for change in (
        {"mapping": tampered["mapping"]},
        {"mapping_digest": "0" * 64},
        {"mapping_version": 9},
        {"contract": "file-parser-v1"},
    ):
        copy = IngestionCompletionProof.objects.select_related("ingestion").get(pk=proof.pk)
        copy.parser_recipe = deepcopy(copy.parser_recipe) | change
        with pytest.raises(StagingIntegrityError):
            service._verify_binding(copy.ingestion, copy)
    _, scope, _ = service._verify_binding(stored.ingestion, stored)
    assert scope.mapping == core_mapping()


def test_interrupted_mapped_import_resumes_with_its_own_mapping(
    store, tmp_path, activated, monkeypatch
):
    path = pos_file(tmp_path, "CSV")
    proof, _ = bind(path, "CSV", scope_for("CSV", path, core_mapping(version=1)), activated)
    path.write_bytes(b"replaced after binding")  # recovery reads the retained snapshot
    real = service._stage_with_digest

    def interrupt(**kwargs):
        if kwargs["batch"].batch_number == 1:
            raise InterruptedError
        return real(**kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(service, "_stage_with_digest", interrupt)
        with pytest.raises(InterruptedError):
            complete(proof.pk)
    proof.refresh_from_db()
    assert proof.sealed_at is None and proof.ingestion.batches.count() == 1
    runs = PipelineRun.objects.filter(attempt__batch__ingestion_id=proof.pk)
    results = TransformationRecordResult.objects.filter(batch__ingestion_id=proof.pk)
    before = (
        set(proof.ingestion.batches.values_list("pk", "content_hash")),
        set(runs.values_list("pk", "updated_at")),
        set(results.values_list("pk", "staged_record_id")),
    )

    # A newer mapping version with extra fields now exists. The ETL never sees it:
    # recovery rebuilds version 1 from the stored recipe.
    newer = mapping_for("pos", version=2)
    assert newer.digest != core_mapping().digest
    sealed = complete(proof.pk)
    assert (sealed.source_rows, sealed.staged_batches) == (4, 2)
    assert before[0] <= set(proof.ingestion.batches.values_list("pk", "content_hash"))
    assert before[1] <= set(runs.values_list("pk", "updated_at"))
    assert before[2] <= set(results.values_list("pk", "staged_record_id"))
    for batch in staged(proof.pk):
        assert list(batch.data.columns) == list(core_mapping().staged_columns)
    sealed.refresh_from_db()
    assert sealed.parser_recipe["mapping_version"] == 1
