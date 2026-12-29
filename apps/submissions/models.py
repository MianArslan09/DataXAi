"""Submission and Execution records (api-10a-v1, docs/backend-api-integration.md §4),
and the import mapping records (docs/import-mapping-contract.md §10).

A Submission is one uploaded file. An Execution is the single processing request
for that file. The ETL's own records (StagingIngestion, IngestionCompletionProof,
batches, attempts) stay the source of truth for what was processed: an Execution
only links to its ingestion and tracks the worker that runs it.

An ImportSource is a named file layout of this business. Each confirmed column
mapping of it is a MappingVersion, which is never changed: a change creates a new
version. A SubmissionJob reads a submission's file in the worker before
processing, to find its header or to preview it through a draft mapping.
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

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
    # Import mapping (S1.2). A submission without a source keeps the canonical headers.
    import_source = models.ForeignKey(
        "ImportSource",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="submissions",
    )
    mapping_version = models.ForeignKey(
        "MappingVersion",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="submissions",
    )
    # The worksheets chosen when the mapping was confirmed; None means every worksheet.
    selected_sheets = models.JSONField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(mapping_version__isnull=True) | Q(import_source__isnull=False),
                name="sub_submission_mapping_needs_source",
            ),
            models.CheckConstraint(
                condition=Q(selected_sheets__isnull=True) | Q(mapping_version__isnull=False),
                name="sub_submission_sheets_need_mapping",
            ),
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
    # The confirmed mapping this execution reads with (S1.2); None for canonical files.
    mapping_version = models.ForeignKey(
        "MappingVersion",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="executions",
    )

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


class ImportSource(models.Model):
    """A named file layout of this business, such as "Shop POS export"."""

    class SalesChannel(models.TextChoices):
        POS = "POS", "Shop counter (POS)"
        WHATSAPP = "WHATSAPP", "WhatsApp"
        INSTAGRAM = "INSTAGRAM", "Instagram"
        OTHER = "OTHER", "Another channel"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100)
    source_kind = models.CharField(max_length=8, choices=Submission.SourceKind.choices)
    profile = models.CharField(max_length=64)
    # Where these sales were made, declared by the Seller. Blank means it was never
    # stated: only sources created before this field have that.
    sales_channel = models.CharField(
        max_length=10, choices=SalesChannel.choices, blank=True, default=""
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="import_sources"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("name"), name="sub_import_source_name"),
            models.CheckConstraint(condition=~Q(name=""), name="sub_import_source_name_set"),
            models.CheckConstraint(
                condition=Q(source_kind__in=["CSV", "EXCEL"]),
                name="sub_import_source_kind",
            ),
            models.CheckConstraint(condition=~Q(profile=""), name="sub_import_source_profile"),
            models.CheckConstraint(
                condition=Q(sales_channel__in=["", "POS", "WHATSAPP", "INSTAGRAM", "OTHER"]),
                name="sub_import_source_channel",
            ),
        ]

    def __str__(self):
        return f"ImportSource({self.pk})"


class SubmissionJob(models.Model):
    """A worker job that reads a submission's file before processing.

    INSPECTION reads the header (one per submission, queued at upload). PREVIEW reads
    the first rows through a draft mapping; each new request is a new job and the
    latest one counts. Sample rows in a preview result are removed when processing
    starts.
    """

    class Kind(models.TextChoices):
        INSPECTION = "INSPECTION", "Inspection"
        PREVIEW = "PREVIEW", "Preview"

    class State(models.TextChoices):
        QUEUED = "QUEUED", "Queued"
        RUNNING = "RUNNING", "Running"
        SUCCEEDED = "SUCCEEDED", "Succeeded"
        FAILED = "FAILED", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    submission = models.ForeignKey(Submission, on_delete=models.PROTECT, related_name="jobs")
    kind = models.CharField(max_length=10, choices=Kind.choices)
    state = models.CharField(max_length=10, choices=State.choices, default=State.QUEUED)
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="submission_jobs"
    )
    dispatch_mode = models.CharField(max_length=8, choices=Execution.DispatchMode.choices)
    # PREVIEW only: {"mapping": <column mapping content>, "sheet_names": [...] or null}.
    request = models.JSONField(null=True, blank=True)
    mapping_digest = models.CharField(max_length=64, blank=True, default="")
    result = models.JSONField(null=True, blank=True)
    failure_code = models.CharField(max_length=64, blank=True, default="")
    worker_token = models.UUIDField(null=True, blank=True)
    attempt_count = models.PositiveSmallIntegerField(default=0)
    requested_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(kind__in=["INSPECTION", "PREVIEW"]), name="sub_job_kind"
            ),
            models.CheckConstraint(
                condition=Q(state__in=["QUEUED", "RUNNING", "SUCCEEDED", "FAILED"]),
                name="sub_job_state",
            ),
            models.CheckConstraint(
                condition=Q(dispatch_mode__in=["celery", "db_poll"]),
                name="sub_job_dispatch_mode",
            ),
            models.UniqueConstraint(
                fields=["submission"],
                condition=Q(kind="INSPECTION"),
                name="sub_job_one_inspection",
            ),
            models.CheckConstraint(
                condition=(
                    Q(kind="INSPECTION", request__isnull=True, mapping_digest="")
                    | Q(
                        kind="PREVIEW",
                        request__isnull=False,
                        mapping_digest__regex=SHA256_PATTERN,
                    )
                ),
                name="sub_job_request",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        state="QUEUED",
                        worker_token__isnull=True,
                        finished_at__isnull=True,
                        result__isnull=True,
                        failure_code="",
                    )
                    | Q(
                        state="RUNNING",
                        worker_token__isnull=False,
                        started_at__isnull=False,
                        finished_at__isnull=True,
                        result__isnull=True,
                        failure_code="",
                    )
                    | Q(
                        state="SUCCEEDED",
                        finished_at__isnull=False,
                        result__isnull=False,
                        failure_code="",
                    )
                    | (Q(state="FAILED", finished_at__isnull=False) & ~Q(failure_code=""))
                ),
                name="sub_job_lifecycle",
            ),
        ]

    def __str__(self):
        return f"SubmissionJob({self.pk}, {self.kind}, {self.state})"


class MappingVersion(models.Model):
    """One confirmed column mapping of an import source. It is never changed."""

    class ReturnConvention(models.TextChoices):
        NEGATIVE_QUANTITY = "NEGATIVE_QUANTITY", "A return is a line with a negative quantity"
        INVOICE_PREFIX_C = "INVOICE_PREFIX_C", "A return's order number starts with C"
        STATUS_COLUMN = "STATUS_COLUMN", "The order status column marks returns"
        NO_RETURNS = "NO_RETURNS", "The file has no returns"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    source = models.ForeignKey(ImportSource, on_delete=models.PROTECT, related_name="versions")
    version = models.PositiveIntegerField()
    # etl.column_mapping.ColumnMapping.content(); the digest is its SHA-256.
    content = models.JSONField()
    digest = models.CharField(max_length=64)
    heading_row = models.PositiveSmallIntegerField()
    unit_price_confirmed = models.BooleanField()
    return_convention = models.CharField(max_length=24, choices=ReturnConvention.choices)
    currency = models.CharField(max_length=3)
    timezone = models.CharField(max_length=64)
    date_order = models.CharField(max_length=3)
    # The preview made with exactly this mapping, which the Seller confirmed.
    preview = models.ForeignKey(
        SubmissionJob, on_delete=models.PROTECT, related_name="confirmed_versions"
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="confirmed_mappings"
    )
    confirmed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["source", "version"], name="sub_mapping_version"),
            models.CheckConstraint(condition=Q(version__gte=1), name="sub_mapping_version_min"),
            models.CheckConstraint(
                condition=Q(digest__regex=SHA256_PATTERN), name="sub_mapping_digest"
            ),
            # S1.2 reads the header from the first row only (S1.4 may add title rows).
            models.CheckConstraint(condition=Q(heading_row=1), name="sub_mapping_heading_row"),
            models.CheckConstraint(
                condition=Q(unit_price_confirmed=True), name="sub_mapping_unit_price"
            ),
            models.CheckConstraint(
                condition=Q(
                    return_convention__in=[
                        "NEGATIVE_QUANTITY",
                        "INVOICE_PREFIX_C",
                        "STATUS_COLUMN",
                        "NO_RETURNS",
                    ]
                ),
                name="sub_mapping_return_convention",
            ),
            models.CheckConstraint(
                condition=Q(currency__regex=r"\A[A-Z]{3}\Z"), name="sub_mapping_currency"
            ),
            models.CheckConstraint(
                condition=Q(date_order__in=["DMY", "MDY"]), name="sub_mapping_date_order"
            ),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("A confirmed mapping is never changed; confirm a new version.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"MappingVersion({self.pk}, v{self.version})"
