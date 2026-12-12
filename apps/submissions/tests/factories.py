"""Small builders shared by the submissions tests."""

import uuid

from django.utils import timezone

from accounts.models import User
from etl.models import (
    IngestionCompletionProof,
    StagingBatch,
    StagingIngestion,
    TransformationAttempt,
)
from submissions.models import Execution, Submission


def make_user(name, role=User.Role.BUSINESS_ANALYST, active=True):
    return User.objects.create_user(username=name, password="x", role=role, is_active=active)


def make_submission(user, **overrides):
    values = {
        "submitted_by": user,
        "original_filename": "sales.csv",
        "source_reference": "sales.csv",
        "source_kind": "CSV",
        "profile": "pk-presentation",
        "size_bytes": 10,
        "content_sha256": "a" * 64,
        "storage_path": "folder/sales.csv",
    }
    values.update(overrides)
    return Submission.objects.create(**values)


def make_execution(submission, manager, **overrides):
    values = {
        "submission": submission,
        "execution_key": uuid.uuid4(),
        "transformation_version": "interpretation-v2",
        "profile": "pk-presentation",
        "batch_size": 50_000,
        "requested_by": manager,
        "dispatch_mode": "db_poll",
    }
    values.update(overrides)
    if "ingestion" not in values:
        values["ingestion"] = StagingIngestion.objects.create(
            source_kind="CSV", source_reference="sales.csv"
        )
    return Execution.objects.create(**values)


def make_proof(ingestion, sealed=True, sealed_at=None):
    """A completion proof for `ingestion`: bound only, or bound and sealed."""
    values = {
        "ingestion": ingestion,
        "bound_at": timezone.now(),
        "source_kind": ingestion.source_kind,
        "source_reference": ingestion.source_reference,
        "snapshot_sha256": "b" * 64,
        "snapshot_size": 10,
        "parser_recipe": {},
        "batch_size": 50_000,
        "execution_key": uuid.uuid4(),
        "transformation_version": "interpretation-v2",
        "configuration": {},
        "configuration_hash": "c" * 64,
        "binding_digest": "d" * 64,
    }
    if sealed:
        values.update(
            source_batches=1,
            source_rows=3,
            staged_batches=1,
            staged_rows=3,
            successful_batches=1,
            safe_rows=2,
            unresolved_rows=1,
            manifest_digest="e" * 64,
            coverage={},
            sealed_at=sealed_at or timezone.now(),
            receipt_digest="f" * 64,
        )
    return IngestionCompletionProof.objects.create(**values)


def seal_proof(proof, sealed_at=None):
    """Seal an existing bound proof the way a completed ingestion would."""
    IngestionCompletionProof.objects.filter(pk=proof.pk).update(
        source_batches=1,
        source_rows=3,
        staged_batches=1,
        staged_rows=3,
        successful_batches=1,
        safe_rows=2,
        unresolved_rows=1,
        manifest_digest="e" * 64,
        coverage={},
        sealed_at=sealed_at or timezone.now(),
        receipt_digest="f" * 64,
    )
    proof.refresh_from_db()
    return proof


def make_batch(ingestion, number, rows, source_name="csv:sales.csv"):
    return StagingBatch.objects.create(
        ingestion=ingestion,
        batch_number=number,
        source_name=source_name,
        header={},
        row_count=rows,
        content_hash="a" * 64,
    )


def make_attempt(batch, attempt_key, status="SUCCEEDED", finished_at=None):
    values = {
        "batch": batch,
        "attempt_key": attempt_key,
        "configuration_hash": "a" * 64,
        "transformation_version": "interpretation-v2",
        "status": status,
    }
    now = finished_at or timezone.now()
    if status == "SUCCEEDED":
        values.update(started_at=now, finished_at=now, safe_row_count=1, unresolved_row_count=0)
    elif status == "FAILED":
        values.update(
            finished_at=now,
            failure_code="TYPE_CONVERSION_ERROR",
            failure_stage="INTERPRETATION",
            failure_diagnostics={},
        )
    return TransformationAttempt.objects.create(**values)
