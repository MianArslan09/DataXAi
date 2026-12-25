"""Validation records (Volume 5 SRS Draft 5, §7, §8.1, §8.3, §10 N3).

Volume 5 owns these tables. They reference ETL staging records with PROTECT
links but never write ETL tables (contract C7, C9). Results are written once:
a run is RUNNING, then COMPLETE or FAILED, and is never edited or deleted after
that. Readers see only COMPLETE runs (see ``validation.runs``).
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models.functions import Length
from django.db.models.lookups import Exact

from core.choices import FaultType

from .codes import (
    CheckCode,
    CheckStatus,
    DatasetCheckCode,
    DatasetCheckStatus,
    DuplicateBasis,
    FailureCode,
    RunStatus,
)

_DIGEST_PATTERN = r"^[0-9a-f]{64}$"


class ValidationRun(models.Model):
    """One validation of one import under one set of pinned inputs (§8.1, §8.2).

    SQL CHECK constraints pass when a term is NULL, so every IN or regex term on a
    nullable column is paired with an explicit NOT NULL term.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ingestion = models.ForeignKey(
        "etl.StagingIngestion", on_delete=models.PROTECT, related_name="validation_runs"
    )
    input_digest = models.CharField(max_length=64)
    pinned_inputs = models.JSONField()
    status = models.CharField(max_length=8, choices=RunStatus.choices)
    failure_code = models.CharField(
        max_length=32, choices=FailureCode.choices, null=True, blank=True
    )
    failure_batch_number = models.PositiveBigIntegerField(null=True, blank=True)
    failure_position = models.PositiveBigIntegerField(null=True, blank=True)
    # For INTERNAL_ERROR: the exception class name only, never a message or raw value.
    failure_error_class = models.CharField(max_length=128, null=True, blank=True)
    claim_token = models.UUIDField()
    lease_expires_at = models.DateTimeField()
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    row_count = models.PositiveBigIntegerField(null=True, blank=True)
    summary = models.JSONField(null=True, blank=True)
    summary_digest = models.CharField(max_length=64, null=True, blank=True)

    class Meta:
        constraints = [
            # §8.3: at most one RUNNING or COMPLETE run per import and input digest.
            models.UniqueConstraint(
                fields=["ingestion", "input_digest"],
                condition=models.Q(status__in=["RUNNING", "COMPLETE"]),
                name="val_run_active_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(input_digest__regex=_DIGEST_PATTERN),
                name="val_run_input_digest",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        status="RUNNING",
                        finished_at__isnull=True,
                        row_count__isnull=True,
                        summary__isnull=True,
                        summary_digest__isnull=True,
                        failure_code__isnull=True,
                    )
                    | models.Q(
                        status="COMPLETE",
                        finished_at__isnull=False,
                        row_count__isnull=False,
                        summary__isnull=False,
                        summary_digest__isnull=False,
                        summary_digest__regex=_DIGEST_PATTERN,
                        failure_code__isnull=True,
                    )
                    | models.Q(
                        status="FAILED",
                        finished_at__isnull=False,
                        summary__isnull=True,
                        summary_digest__isnull=True,
                        failure_code__isnull=False,
                        failure_code__in=[code.value for code in FailureCode],
                    )
                ),
                name="val_run_state",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(failure_code__isnull=False)
                    | models.Q(
                        failure_batch_number__isnull=True,
                        failure_position__isnull=True,
                        failure_error_class__isnull=True,
                    )
                ),
                name="val_run_failure_detail",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(failure_position__isnull=True)
                    | models.Q(failure_batch_number__isnull=False)
                ),
                name="val_run_failure_location",
            ),
            models.CheckConstraint(
                condition=~models.Q(status="FAILED") | models.Q(row_count__isnull=True),
                name="val_failed_no_count",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        failure_code="INTERNAL_ERROR",
                        failure_code__isnull=False,
                        failure_error_class__isnull=False,
                        failure_error_class__regex=r"^[A-Za-z_][A-Za-z0-9_]{0,127}$",
                    )
                    | (
                        ~models.Q(failure_code="INTERNAL_ERROR")
                        & models.Q(failure_error_class__isnull=True)
                    )
                ),
                name="val_internal_error_class",
            ),
        ]

    def __str__(self) -> str:
        return f"ValidationRun {self.pk} ({self.status})"


class RowCheckResult(models.Model):
    """One per (run, row, check) that is not PASSED (§8.1). PASSED is not stored."""

    id = models.BigAutoField(primary_key=True)
    run = models.ForeignKey(ValidationRun, on_delete=models.PROTECT, related_name="row_results")
    staged_record = models.ForeignKey(
        "etl.StagingRecord", on_delete=models.PROTECT, related_name="+"
    )
    batch_number = models.PositiveBigIntegerField()
    position = models.PositiveBigIntegerField()
    source_name = models.TextField()
    check_code = models.CharField(max_length=32, choices=CheckCode.choices)
    status = models.CharField(max_length=20, choices=CheckStatus.choices)
    # Each blocking (check, field) for NOT_ASSESSED; empty otherwise.
    blocked_by = models.JSONField(default=list)
    first_staged_record = models.ForeignKey(
        "etl.StagingRecord",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    duplicate_basis = models.CharField(
        max_length=16, choices=DuplicateBasis.choices, null=True, blank=True
    )
    # Distinct (field, reason) pairs from both rows' key marks; empty when confirmed.
    unconfirmed_fields = models.JSONField(default=list)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["run", "staged_record", "check_code"], name="val_result_unique"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        check_code="POSSIBLE_DUPLICATE",
                        status="POSSIBLE_DUPLICATE",
                        first_staged_record__isnull=False,
                        duplicate_basis__isnull=False,
                        duplicate_basis__in=["CONFIRMED", "NOT_CONFIRMED"],
                    )
                    | models.Q(
                        check_code__in=[
                            c.value for c in CheckCode if c != CheckCode.POSSIBLE_DUPLICATE
                        ],
                        status__in=["FLAGGED", "NOT_ASSESSED"],
                        first_staged_record__isnull=True,
                        duplicate_basis__isnull=True,
                    )
                ),
                name="val_result_kind",
            ),
            # Target of the finding's composite foreign key in migration 0002.
            models.UniqueConstraint(
                fields=["id", "run", "staged_record", "check_code", "status"],
                name="val_result_parent_identity",
            ),
            models.CheckConstraint(
                condition=~models.Q(first_staged_record=models.F("staged_record")),
                name="val_result_no_self_link",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(duplicate_basis__isnull=True, unconfirmed_fields=[])
                    | models.Q(duplicate_basis="CONFIRMED", unconfirmed_fields=[])
                    | (
                        models.Q(duplicate_basis="NOT_CONFIRMED", duplicate_basis__isnull=False)
                        & ~models.Q(unconfirmed_fields=[])
                    )
                ),
                name="val_result_marks",
            ),
        ]
        indexes = [models.Index(fields=["run", "check_code"], name="val_result_run_check")]


class FieldFinding(models.Model):
    """One per field of a FLAGGED row check result (§4.1, §8.1). Every finding is a fault."""

    id = models.BigAutoField(primary_key=True)
    result = models.ForeignKey(
        RowCheckResult, on_delete=models.PROTECT, related_name="field_findings"
    )
    # The database binds these four copies to the same result, including its status.
    result_status = models.CharField(max_length=20, default="FLAGGED", editable=False)
    run = models.ForeignKey(ValidationRun, on_delete=models.PROTECT, related_name="+")
    staged_record = models.ForeignKey(
        "etl.StagingRecord", on_delete=models.PROTECT, related_name="+"
    )
    check_code = models.CharField(max_length=32, choices=CheckCode.choices)
    field = models.CharField(max_length=32)
    # The raw staged value in a type-preserving form (§7). Stored only here, never
    # in logs or reports (N5).
    input_value = models.JSONField(null=True)
    detail = models.CharField(max_length=64, null=True, blank=True)
    fault_type = models.CharField(max_length=32, choices=FaultType.choices)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["run", "staged_record", "check_code", "field"], name="val_finding_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(fault_type__in=[code.value for code in FaultType]),
                name="val_finding_fault_type",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    check_code__in=[c.value for c in CheckCode if c != CheckCode.POSSIBLE_DUPLICATE]
                ),
                name="val_finding_check",
            ),
            models.CheckConstraint(
                condition=models.Q(result_status="FLAGGED"),
                name="val_finding_flagged",
            ),
        ]


class RowPolicyStatus(models.Model):
    """Exactly one per staged row of a run (§6, §8.1, D5), including R07's key (N3)."""

    id = models.BigAutoField(primary_key=True)
    run = models.ForeignKey(ValidationRun, on_delete=models.PROTECT, related_name="policy_rows")
    staged_record = models.ForeignKey(
        "etl.StagingRecord", on_delete=models.PROTECT, related_name="+"
    )
    batch_number = models.PositiveBigIntegerField()
    position = models.PositiveBigIntegerField()
    holds = models.JSONField(default=list)
    exclusions = models.JSONField(default=list)
    classifications_not_assessed = models.JSONField(default=list)
    passes_v5_publication_checks = models.BooleanField()
    passes_v5_product_demand_checks = models.BooleanField()
    passes_v5_customer_value_checks = models.BooleanField()
    duplicate_key = models.BinaryField(max_length=32)
    duplicate_of = models.ForeignKey(
        "etl.StagingRecord",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    # This row's own row-key-v1 marks, kept for comparison with later chunks (§8.1).
    key_marks = models.JSONField(default=list)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["run", "staged_record"], name="val_policy_unique"),
            # N3: one first occurrence per digest in a run.
            models.UniqueConstraint(
                fields=["run", "duplicate_key"],
                condition=models.Q(duplicate_of__isnull=True),
                name="val_policy_first_key_unique",
            ),
            models.CheckConstraint(
                condition=Exact(Length("duplicate_key"), 32), name="val_policy_key_length"
            ),
            # Passing a narrower use implies passing the wider one (§6).
            models.CheckConstraint(
                condition=(
                    models.Q(passes_v5_product_demand_checks=False)
                    | models.Q(passes_v5_publication_checks=True)
                ),
                name="val_policy_product_implies_publication",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(passes_v5_customer_value_checks=False)
                    | models.Q(passes_v5_product_demand_checks=True)
                ),
                name="val_policy_customer_implies_product",
            ),
            models.CheckConstraint(
                condition=~models.Q(duplicate_of=models.F("staged_record")),
                name="val_policy_no_self_link",
            ),
        ]


class DatasetCheckResult(models.Model):
    """One per dataset check (§5.5). DS03 has one row per row check it measures."""

    id = models.BigAutoField(primary_key=True)
    run = models.ForeignKey(ValidationRun, on_delete=models.PROTECT, related_name="dataset_results")
    check_code = models.CharField(max_length=8, choices=DatasetCheckCode.choices)
    # The row check a DS03 rate measures; empty for DS01 and DS02.
    subject = models.CharField(max_length=32, blank=True, default="")
    status = models.CharField(max_length=16, choices=DatasetCheckStatus.choices)
    measured_value = models.DecimalField(max_digits=12, decimal_places=8, null=True, blank=True)
    threshold = models.DecimalField(max_digits=12, decimal_places=8, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["run", "check_code", "subject"], name="val_dataset_unique"
            ),
            # A check that could not be performed has no measured value (§4.2 rule 4).
            models.CheckConstraint(
                condition=~models.Q(status="NOT_ASSESSED") | models.Q(measured_value__isnull=True),
                name="val_dataset_not_assessed_null",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["PASSED", "WARNING", "FAILED", "NOT_ASSESSED"]),
                name="val_dataset_status",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(check_code__in=["DS01", "DS02"], subject="")
                    | models.Q(
                        check_code="DS03",
                        subject__in=[
                            "VALUE_UNREADABLE",
                            "DATE_UNRESOLVED",
                            "INVOICE_NUMBER_REQUIRED",
                            "REQUIRED_VALUE_MISSING",
                            "UNIT_PRICE_NEGATIVE",
                            "SIGN_CONFLICT_UNEXPLAINED",
                        ],
                    )
                ),
                name="val_dataset_subject",
            ),
        ]


class ValidationRequest(models.Model):
    """One request from the website to validate an import (validation-api-v1).

    It only queues the engine and records who asked. ``ValidationRun`` stays the
    source of truth for results, and a request never holds counts or raw values.
    """

    class State(models.TextChoices):
        QUEUED = "QUEUED", "Queued"
        RUNNING = "RUNNING", "Running"
        SUCCEEDED = "SUCCEEDED", "Succeeded"
        FAILED = "FAILED", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ingestion = models.ForeignKey(
        "etl.StagingIngestion", on_delete=models.PROTECT, related_name="validation_requests"
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="validation_requests"
    )
    state = models.CharField(max_length=9, choices=State.choices, default=State.QUEUED)
    requested_at = models.DateTimeField(auto_now_add=True)
    # When it last entered the queue. It returns there if another worker holds the run.
    queued_at = models.DateTimeField()
    started_at = models.DateTimeField(null=True, blank=True)
    heartbeat_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    # Set on each worker claim; every later state write is conditional on it.
    worker_token = models.UUIDField(null=True, blank=True)
    # The engine's run: required for SUCCEEDED, present for FAILED when a run failed.
    run = models.ForeignKey(
        ValidationRun, on_delete=models.PROTECT, related_name="requests", null=True, blank=True
    )
    failure_code = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["ingestion"],
                condition=models.Q(state__in=["QUEUED", "RUNNING"]),
                name="val_request_active_unique",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        state="QUEUED",
                        worker_token__isnull=True,
                        finished_at__isnull=True,
                        run__isnull=True,
                        failure_code="",
                    )
                    | models.Q(
                        state="RUNNING",
                        worker_token__isnull=False,
                        started_at__isnull=False,
                        heartbeat_at__isnull=False,
                        finished_at__isnull=True,
                        run__isnull=True,
                        failure_code="",
                    )
                    | models.Q(
                        state="SUCCEEDED",
                        finished_at__isnull=False,
                        run__isnull=False,
                        failure_code="",
                    )
                    | (
                        models.Q(state="FAILED", finished_at__isnull=False)
                        & ~models.Q(failure_code="")
                    )
                ),
                name="val_request_lifecycle",
            ),
        ]
        indexes = [models.Index(fields=["state", "queued_at"], name="val_request_queue")]

    def __str__(self) -> str:
        return f"ValidationRequest {self.pk} ({self.state})"
