# Submission and Execution tables for the backend API integration (api-10a-v1).
# Adds two tables only; no ETL or accounts table is changed. Reversible.

import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("etl", "0004_ingestion_completion_proof"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Submission",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("original_filename", models.CharField(max_length=255)),
                ("source_reference", models.CharField(max_length=255)),
                (
                    "source_kind",
                    models.CharField(choices=[("CSV", "CSV"), ("EXCEL", "Excel")], max_length=8),
                ),
                ("profile", models.CharField(max_length=64)),
                ("size_bytes", models.PositiveBigIntegerField()),
                ("content_sha256", models.CharField(max_length=64)),
                ("storage_path", models.CharField(max_length=300)),
                ("client_request_id", models.UUIDField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "submitted_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="submissions",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(source_kind__in=["CSV", "EXCEL"]),
                        name="sub_submission_source_kind",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            source_reference__regex="\\A[A-Za-z0-9][A-Za-z0-9_. -]{0,254}\\Z"
                        ),
                        name="sub_submission_source_reference",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(content_sha256__regex="\\A[0-9a-f]{64}\\Z"),
                        name="sub_submission_sha256",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(size_bytes__gt=0), name="sub_submission_size"
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("profile", ""), _negated=True),
                        name="sub_submission_profile",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("storage_path", ""), _negated=True),
                        name="sub_submission_storage_path",
                    ),
                    models.UniqueConstraint(
                        condition=models.Q(client_request_id__isnull=False),
                        fields=("submitted_by", "client_request_id"),
                        name="sub_submission_request_key",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="Execution",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("execution_key", models.UUIDField(unique=True)),
                ("transformation_version", models.CharField(max_length=128)),
                ("profile", models.CharField(max_length=64)),
                ("batch_size", models.PositiveIntegerField()),
                (
                    "dispatch_mode",
                    models.CharField(
                        choices=[("celery", "Celery"), ("db_poll", "Database poller")],
                        max_length=8,
                    ),
                ),
                (
                    "state",
                    models.CharField(
                        choices=[
                            ("QUEUED", "Queued"),
                            ("RUNNING", "Running"),
                            ("SUCCEEDED", "Succeeded"),
                            ("FAILED", "Failed"),
                            ("INTERRUPTED", "Interrupted"),
                        ],
                        default="QUEUED",
                        max_length=12,
                    ),
                ),
                ("attempt_count", models.PositiveSmallIntegerField(default=0)),
                ("worker_token", models.UUIDField(blank=True, null=True)),
                ("requested_at", models.DateTimeField(auto_now_add=True)),
                ("started_at", models.DateTimeField(blank=True, null=True)),
                ("heartbeat_at", models.DateTimeField(blank=True, null=True)),
                ("finished_at", models.DateTimeField(blank=True, null=True)),
                ("failure_code", models.CharField(blank=True, default="", max_length=64)),
                (
                    "failure_category",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("CONTENT", "Content"),
                            ("CONFIGURATION", "Configuration"),
                            ("INTEGRITY", "Integrity"),
                            ("TRANSIENT", "Transient"),
                            ("INTERNAL", "Internal"),
                        ],
                        default="",
                        max_length=16,
                    ),
                ),
                ("failure_retryable", models.BooleanField(blank=True, null=True)),
                (
                    "ingestion",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="submission_execution",
                        to="etl.stagingingestion",
                    ),
                ),
                (
                    "requested_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="requested_executions",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "submission",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="execution",
                        to="submissions.submission",
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(
                            state__in=["QUEUED", "RUNNING", "SUCCEEDED", "FAILED", "INTERRUPTED"]
                        ),
                        name="sub_execution_state",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(dispatch_mode__in=["celery", "db_poll"]),
                        name="sub_execution_dispatch_mode",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(batch_size__gte=1), name="sub_execution_batch"
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(("transformation_version", ""), _negated=True),
                            models.Q(("profile", ""), _negated=True),
                        ),
                        name="sub_execution_inputs",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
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
                        condition=models.Q(
                            models.Q(
                                ("failure_category", ""),
                                ("failure_code", ""),
                                ("failure_retryable__isnull", True),
                                ("finished_at__isnull", True),
                                ("state", "QUEUED"),
                                ("worker_token__isnull", True),
                            ),
                            models.Q(
                                ("failure_category", ""),
                                ("failure_code", ""),
                                ("failure_retryable__isnull", True),
                                ("finished_at__isnull", True),
                                ("heartbeat_at__isnull", False),
                                ("started_at__isnull", False),
                                ("state", "RUNNING"),
                                ("worker_token__isnull", False),
                            ),
                            models.Q(
                                ("failure_category", ""),
                                ("failure_code", ""),
                                ("failure_retryable__isnull", True),
                                ("finished_at__isnull", False),
                                ("state", "SUCCEEDED"),
                            ),
                            models.Q(
                                ("failure_retryable__isnull", False),
                                ("finished_at__isnull", False),
                                ("state__in", ["FAILED", "INTERRUPTED"]),
                                models.Q(("failure_code", ""), _negated=True),
                                models.Q(("failure_category", ""), _negated=True),
                            ),
                            _connector="OR",
                        ),
                        name="sub_execution_lifecycle",
                    ),
                ],
            },
        ),
    ]
