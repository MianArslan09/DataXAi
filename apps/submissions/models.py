"""Submission and Execution records (api-10a-v1, docs/backend-api-integration.md §4).

A Submission is one uploaded file. An Execution is the single processing request
for that file. The ETL's own records (StagingIngestion, IngestionCompletionProof,
batches, attempts) stay the source of truth for what was processed: an Execution
only links to its ingestion and tracks the worker that runs it.
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

# The ETL's sanitized-label rule (etl.models._REFERENCE_PATTERN); a test pins the
# two together so a submission's label is always acceptable to the ETL binding.
SOURCE_REFERENCE_PATTERN = r"\A[A-Za-z0-9][A-Za-z0-9_. -]{0,254}\Z"
SHA256_PATTERN = r"\A[0-9a-f]{64}\Z"


class Submission(models.Model):
    """One uploaded CSV or XLSX file, kept unchanged after upload."""

    class SourceKind(models.TextChoices):
        CSV = "CSV", "CSV"
        EXCEL = "EXCEL", "Excel"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="submissions"
    )
    original_filename = models.CharField(max_length=255)
    source_reference = models.CharField(max_length=255)
    source_kind = models.CharField(max_length=8, choices=SourceKind.choices)
    profile = models.CharField(max_length=64)
    size_bytes = models.PositiveBigIntegerField()
    content_sha256 = models.CharField(max_length=64)
    # Relative to SUBMISSIONS_UPLOAD_ROOT ("<id>/<source_reference>"); never returned by the API.
    storage_path = models.CharField(max_length=300)
    client_request_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(source_kind__in=["CSV", "EXCEL"]),
                name="sub_submission_source_kind",
            ),
            models.CheckConstraint(
                condition=Q(source_reference__regex=SOURCE_REFERENCE_PATTERN),
                name="sub_submission_source_reference",
            ),
            models.CheckConstraint(
                condition=Q(content_sha256__regex=SHA256_PATTERN),
                name="sub_submission_sha256",
            ),
            models.CheckConstraint(condition=Q(size_bytes__gt=0), name="sub_submission_size"),
            models.CheckConstraint(condition=~Q(profile=""), name="sub_submission_profile"),
            models.CheckConstraint(
                condition=~Q(storage_path=""), name="sub_submission_storage_path"
            ),
            models.UniqueConstraint(
                fields=["submitted_by", "client_request_id"],
                condition=Q(client_request_id__isnull=False),
                name="sub_submission_request_key",
            ),
        ]

    def __str__(self):
        return f"Submission({self.pk}, {self.source_reference})"


class Execution(models.Model):
    """The one processing request for a submission, and the worker running it."""

    class State(models.TextChoices):
        QUEUED = "QUEUED", "Queued"
        RUNNING = "RUNNING", "Running"
        SUCCEEDED = "SUCCEEDED", "Succeeded"
        FAILED = "FAILED", "Failed"
        INTERRUPTED = "INTERRUPTED", "Interrupted"

    class DispatchMode(models.TextChoices):
        CELERY = "celery", "Celery"
        DB_POLL = "db_poll", "Database poller"

    class FailureCategory(models.TextChoices):
        CONTENT = "CONTENT", "Content"
        CONFIGURATION = "CONFIGURATION", "Configuration"
        INTEGRITY = "INTEGRITY", "Integrity"
        TRANSIENT = "TRANSIENT", "Transient"
        INTERNAL = "INTERNAL", "Internal"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    submission = models.OneToOneField(
        Submission, on_delete=models.PROTECT, related_name="execution"
    )
    ingestion = models.OneToOneField(
        "etl.StagingIngestion", on_delete=models.PROTECT, related_name="submission_execution"
    )
    # Passed to the ETL binding and reused unchanged on every later attempt.
    execution_key = models.UUIDField(unique=True)
    transformation_version = models.CharField(max_length=128)
    profile = models.CharField(max_length=64)
    batch_size = models.PositiveIntegerField()
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="requested_executions"
    )
    dispatch_mode = models.CharField(max_length=8, choices=DispatchMode.choices)
    state = models.CharField(max_length=12, choices=State.choices, default=State.QUEUED)
    attempt_count = models.PositiveSmallIntegerField(default=0)
    # Set on each worker claim; every later state write is conditional on it.
    worker_token = models.UUIDField(null=True, blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    heartbeat_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    failure_code = models.CharField(max_length=64, blank=True, default="")
    failure_category = models.CharField(
        max_length=16, blank=True, default="", choices=FailureCategory.choices
    )
    failure_retryable = models.BooleanField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(state__in=["QUEUED", "RUNNING", "SUCCEEDED", "FAILED", "INTERRUPTED"]),
                name="sub_execution_state",
            ),
            models.CheckConstraint(
                condition=Q(dispatch_mode__in=["celery", "db_poll"]),
                name="sub_execution_dispatch_mode",
            ),
            models.CheckConstraint(condition=Q(batch_size__gte=1), name="sub_execution_batch"),
            models.CheckConstraint(
                condition=~Q(transformation_version="") & ~Q(profile=""),
                name="sub_execution_inputs",
            ),
            models.CheckConstraint(
                condition=Q(
                    failure_category__in=[
                        "",
                        "CONTENT",
                        "CONFIGURATION",
                        "INTEGRITY",
                        "TRANSIENT",
                        "INTERNAL",
                    ]
                ),
                name="sub_execution_failure_category",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        state="QUEUED",
                        worker_token__isnull=True,
                        finished_at__isnull=True,
                        failure_code="",
                        failure_category="",
                        failure_retryable__isnull=True,
                    )
                    | Q(
                        state="RUNNING",
                        worker_token__isnull=False,
                        started_at__isnull=False,
                        heartbeat_at__isnull=False,
                        finished_at__isnull=True,
                        failure_code="",
                        failure_category="",
                        failure_retryable__isnull=True,
                    )
                    | Q(
                        state="SUCCEEDED",
                        finished_at__isnull=False,
                        failure_code="",
                        failure_category="",
                        failure_retryable__isnull=True,
                    )
                    | (
                        Q(
                            state__in=["FAILED", "INTERRUPTED"],
                            finished_at__isnull=False,
                            failure_retryable__isnull=False,
                        )
                        & ~Q(failure_code="")
                        & ~Q(failure_category="")
                    )
                ),
                name="sub_execution_lifecycle",
            ),
        ]

    def __str__(self):
        return f"Execution({self.pk}, {self.state})"
