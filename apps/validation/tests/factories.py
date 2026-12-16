"""Test-only builders of ETL records in the shapes the validation engine reads.

They write ETL tables directly, so they are only for SQLite unit tests of the run
lifecycle. The PostgreSQL tests build real sealed imports through the accepted ETL
services instead.
"""

from datetime import UTC, datetime
from uuid import uuid4

from etl.models import IngestionCompletionProof, StagingBatch, StagingIngestion, StagingRecord
from validation import registries

PK_FORM = registries.SOURCE_PROFILES[("pk-presentation", 1)].date_profile
UCI_FORM = registries.SOURCE_PROFILES[("uci-online-retail-ii", 2)].date_profile
UNREGISTERED_FORM = {
    "name": "pk-test",
    "date_order": "DMY",
    "timezone": "Asia/Karachi",
    "provenance": "Synthetic test specification",
}
LEGACY_UNCONFIGURED_FORM = {
    "name": "unconfigured",
    "date_order": None,
    "timezone": None,
    "provenance": None,
}
WHEN = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)


def _hex(seed: str) -> str:
    return (seed * 64)[:64]


def ingestion(kind="CSV", status="OPEN", batches=1, rows=2):
    fields = {"source_kind": kind, "source_reference": f"synthetic-{uuid4().hex[:8]}.csv"}
    if status == "COMPLETE":
        fields.update(final_batch_count=batches, final_row_count=rows, completed_at=WHEN)
    elif status == "ABORTED":
        fields.update(aborted_at=WHEN)
    return StagingIngestion.objects.create(status=status, **fields)


def proof(target, *, sealed=True, version="interpretation-v2", date_profile=None, rows=2):
    """A completion proof; sealed means every receipt field is set consistently."""
    date_profile = PK_FORM if date_profile is None else date_profile
    batches = target.final_batch_count if target.final_batch_count is not None else 1
    fields = {
        "ingestion": target,
        "bound_at": WHEN,
        "source_kind": "CSV" if target.source_kind == "POSTGRES" else target.source_kind,
        "source_reference": target.source_reference,
        "snapshot_sha256": _hex("a"),
        "snapshot_size": 100,
        "parser_recipe": {"schema": "synthetic"},
        "batch_size": 50_000,
        "execution_key": uuid4(),
        "transformation_version": version,
        "configuration": {"schema": "interpretation-config-v1", "date_profile": date_profile},
        "configuration_hash": _hex("b"),
        "binding_digest": _hex("c"),
    }
    if sealed:
        fields.update(
            source_batches=batches,
            source_rows=rows,
            staged_batches=batches,
            staged_rows=rows,
            successful_batches=batches,
            safe_rows=rows,
            unresolved_rows=0,
            manifest_digest=_hex("d"),
            coverage={"synthetic": True},
            sealed_at=WHEN,
            receipt_digest=_hex("e"),
        )
    return IngestionCompletionProof.objects.create(**fields)


def sealed_import(kind="CSV", *, version="interpretation-v2", date_profile=None, rows=2):
    target = ingestion(kind, "COMPLETE", batches=1, rows=rows)
    proof(target, version=version, date_profile=date_profile, rows=rows)
    return target


def staged_records(target, count=2, batch_number=0):
    batch = StagingBatch.objects.create(
        ingestion=target,
        batch_number=batch_number,
        source_name="synthetic.csv",
        header={"synthetic": True},
        row_count=count,
        content_hash=_hex("f"),
    )
    return [
        StagingRecord.objects.create(
            batch=batch, row_position=position, record_payload={"position": position}
        )
        for position in range(count)
    ]
