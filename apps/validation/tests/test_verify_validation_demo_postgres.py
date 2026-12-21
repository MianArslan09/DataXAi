"""Gate 5.5: the demo comparison against a real sealed import of the 198-row sample (T9)."""

import csv
import json
import shutil
from collections import Counter
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from scripts import verify_validation_demo as demo

from etl import ingestion_completion as completion
from etl.models import StagingIngestion
from etl.tests.test_row_conversion_postgres import activated as activated
from etl.tests.test_row_conversion_postgres import version as version
from etl.tests.test_source_snapshots import store as store
from etl.tests.test_staging_constraints import staging_postgres as staging_postgres
from etl.tests.test_staging_persistence import application_postgres as application_postgres
from validation import service
from validation.tests.test_runs_postgres import supported as supported

from .row_imports import REGISTERED_PK

FIXTURES = Path(__file__).resolve().parents[2] / "etl" / "tests" / "fixtures"
SIZE = 64  # four batches, so positions cross batch boundaries


def test_t9_sample_matches_its_answer_key_entry_by_entry(store, tmp_path, supported, monkeypatch):
    path = tmp_path / "pk_presentation_sample.csv"
    shutil.copyfile(FIXTURES / path.name, path)
    ingestion = StagingIngestion.objects.create(source_kind="CSV", source_reference=path.name)
    completion.bind_file_ingestion(
        ingestion_id=ingestion.pk,
        input_path=path,
        scope=completion.CsvScope(path.name, SIZE),
        execution_key=uuid4(),
        profile=REGISTERED_PK,
        transformation_version=supported,
        expected_batch_count=4,
        expected_row_count=198,
    )
    completion.complete_bound_ingestion(ingestion_id=ingestion.pk, claim_ttl_seconds=600)
    monkeypatch.setattr(demo, "BATCH_SIZE", SIZE)
    monkeypatch.setattr(demo.verification, "VERSION", supported)
    digest = sha256(path.read_bytes()).hexdigest()
    demo.require_demo_binding(ingestion.pk, path, "csv", digest, 198, {})
    report = service.validate_ingestion(ingestion.pk)
    assert report["status"] == "COMPLETE"
    run_id = UUID(report["run_id"])

    with (FIXTURES / "pk_presentation_sample_manifest.csv").open(encoding="utf-8") as handle:
        lines = list(csv.DictReader(handle))
    rows = demo.read_rows(path, "csv")
    demo.check_manifest_coordinates(lines, rows, "csv")
    places = demo.locator(rows, "csv", {}, SIZE)
    expected = demo.expected_entries(lines, rows, places)
    actual = demo.saved_entries(run_id)

    assert demo.stored_locations_agree(run_id, ingestion.pk)
    for kind, same in demo.KINDS.items():
        result = demo.compare_multisets(expected[kind], actual[kind], same)
        assert result["passed"], (kind, result)
    # The sample exercises every kind the full file does except R01-on-quantity and dates.
    assert expected["duplicate_results"] and expected["not_assessed_results"]
    assert Counter(code for _, code in expected["classifications"]) == Counter(
        code for _, code in actual["classifications"]
    )
    assert report["summary"]["duplicates"]["confirmed"] == len(expected["duplicate_links"])
    assert demo.planted_copy_detected(
        expected["field_findings"], actual["field_findings"], demo.KINDS["field_findings"]
    )
    # One finding moved to another row is reported as misplaced, not as a pass.
    moved = actual["field_findings"].copy()
    entry = min(moved, key=repr)
    moved[entry] -= 1
    moved[((9, 9), *entry[1:])] += 1
    shifted = demo.compare_multisets(
        expected["field_findings"], +moved, demo.KINDS["field_findings"]
    )
    assert (shifted["misplaced"], shifted["passed"]) == (1, False)


def test_same_name_and_coordinates_but_different_bytes_refuse_before_claim(
    store, tmp_path, supported, monkeypatch
):
    path = tmp_path / "pk_presentation_sample.csv"
    manifest = FIXTURES / "pk_presentation_sample_manifest.csv"
    shutil.copyfile(FIXTURES / path.name, path)
    ingestion = StagingIngestion.objects.create(source_kind="CSV", source_reference=path.name)
    completion.bind_file_ingestion(
        ingestion_id=ingestion.pk,
        input_path=path,
        scope=completion.CsvScope(path.name, demo.BATCH_SIZE),
        execution_key=uuid4(),
        profile=REGISTERED_PK,
        transformation_version=supported,
        expected_batch_count=1,
        expected_row_count=198,
    )
    completion.complete_bound_ingestion(ingestion_id=ingestion.pk, claim_ttl_seconds=600)
    # A blank line changes the digest but leaves every row and manifest position intact.
    with path.open("ab") as handle:
        handle.write(b"\n\n")
    summary = tmp_path / "summary.json"
    files = {p.name: sha256(p.read_bytes()).hexdigest() for p in (path, manifest)}
    summary.write_text(json.dumps({"files": files, "counts": {"file_rows": 198}}), encoding="utf-8")
    args = SimpleNamespace(
        authorize_writes=True,
        expected_db="dataxai_completion_sample",
        file=path,
        manifest=manifest,
        summary=summary,
        ingestion_id=ingestion.pk,
    )
    monkeypatch.setattr(demo, "_database_guard", lambda args: None)
    monkeypatch.setattr(demo.dataset, "gx_unavailable", lambda: None)
    monkeypatch.setattr(demo.verification, "VERSION", supported)
    monkeypatch.setattr(service, "validate_ingestion", lambda *a: pytest.fail("Unexpected claim"))
    with pytest.raises(ValueError, match="^INGESTION_FILE_DIFFERS$"):
        demo.run(args, {})
