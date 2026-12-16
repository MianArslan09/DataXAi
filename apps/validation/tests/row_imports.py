"""Shared finalizer and real bound imports for the disposable PostgreSQL fixture."""

from uuid import uuid4

from etl import ingestion_completion as service
from etl.models import StagingIngestion
from etl.sources.contract import CANONICAL_COLUMNS
from etl.tests.test_source_snapshots import workbook
from etl.tests.test_validation_handoff_postgres import write_csv
from etl.transforms import SourceDateProfile
from validation import registries, runs
from validation.row_stage import PendingRows

REGISTERED_PK = SourceDateProfile(**registries.SOURCE_PROFILES[("pk-presentation", 1)].date_profile)


def seal(tmp_path, version, rows, *, kind="CSV", size=2, name="sales.csv"):
    if kind == "CSV":
        path = write_csv(tmp_path / name, rows)
        scope = service.CsvScope(path.name, size)
    else:
        path = workbook(tmp_path, {"Sales": [list(CANONICAL_COLUMNS), *rows]})
        scope = service.ExcelScope(path.name, size, ("Sales",))
    ingestion = StagingIngestion.objects.create(source_kind=kind, source_reference=path.name)
    service.bind_file_ingestion(
        ingestion_id=ingestion.pk,
        input_path=path,
        scope=scope,
        execution_key=uuid4(),
        profile=REGISTERED_PK,
        transformation_version=version,
    )
    service.complete_bound_ingestion(ingestion_id=ingestion.pk, claim_ttl_seconds=600)
    return ingestion.pk


def finish(pending):
    """Exercise the full dataset stage and the production finalizer."""
    assert isinstance(pending, PendingRows)
    return runs.complete_run(
        pending.run_id,
        pending.claim_token,
        row_count=pending.totals.rows,
        summary=pending.totals,
    )
