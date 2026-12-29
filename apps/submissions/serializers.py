"""Response shapes for submissions (api-10a-v1 §5 and §6) and import mapping
(docs/import-mapping-contract.md §10). Read-only: requests are validated by the
views, uploads.py and mapping.py, never by a serializer."""

from rest_framework import serializers

from core.serializer_fields import UTCDateTimeField, utc_timestamp

from .mapping import suggest, without_customer_ids
from .models import ImportSource, Submission, SubmissionJob
from .processing import failure
from .state import NOT_REQUESTED, effective_state

NOT_NEEDED = "NOT_NEEDED"
NEEDS_MAPPING = "NEEDS_MAPPING"
CONFIRMED = "CONFIRMED"


def source_summary(source):
    """`sales_channel` is None for a source created before the channel was recorded."""
    return {
        "id": str(source.id),
        "name": source.name,
        "sales_channel": source.sales_channel or None,
    }


class UserSummarySerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    username = serializers.CharField(read_only=True)
    role = serializers.CharField(read_only=True)


class SubmissionSerializer(serializers.ModelSerializer):
    """One submission. The instance must come from state.submission_queryset()."""

    submitted_by = UserSummarySerializer(read_only=True)
    created_at = UTCDateTimeField()
    processing_state = serializers.SerializerMethodField()
    execution = serializers.SerializerMethodField()
    import_source = serializers.SerializerMethodField()
    mapping_state = serializers.SerializerMethodField()
    mapping = serializers.SerializerMethodField()

    class Meta:
        model = Submission
        fields = (
            "id",
            "original_filename",
            "source_reference",
            "source_kind",
            "profile",
            "size_bytes",
            "content_sha256",
            "submitted_by",
            "created_at",
            "processing_state",
            "execution",
            "import_source",
            "mapping_state",
            "mapping",
            "selected_sheets",
        )
        read_only_fields = fields

    def get_import_source(self, submission):
        source = submission.import_source
        return None if source is None else source_summary(source)

    def get_mapping_state(self, submission):
        if submission.import_source_id is None:
            return NOT_NEEDED
        return NEEDS_MAPPING if submission.mapping_version_id is None else CONFIRMED

    def get_mapping(self, submission):
        version = submission.mapping_version
        if version is None:
            return None
        return {
            "id": str(version.id),
            "version": version.version,
            "digest": version.digest,
            "confirmed_at": utc_timestamp(version.confirmed_at),
        }

    @staticmethod
    def _effective(submission):
        execution = getattr(submission, "execution", None)
        if execution is None:
            return None, None
        return execution, effective_state(execution, submission.proof_sealed_at)

    def get_processing_state(self, submission):
        _, state = self._effective(submission)
        return NOT_REQUESTED if state is None else state.state

    def get_execution(self, submission):
        execution, state = self._effective(submission)
        if execution is None:
            return None
        return {
            "id": str(execution.id),
            "state": state.state,
            "requested_at": utc_timestamp(execution.requested_at),
            "receipt_available": state.receipt_available,
        }


def _latest(versions):
    return max(versions, key=lambda version: version.version, default=None)


def version_summary(version):
    if version is None:
        return None
    return {
        "id": str(version.id),
        "version": version.version,
        "digest": version.digest,
        "column_count": len(version.content["header"]),
        "confirmed_at": utc_timestamp(version.confirmed_at),
    }


def import_source_body(source):
    """One import source. Prefetch `versions` and select `created_by` for lists."""
    return {
        **source_summary(source),
        "source_kind": source.source_kind,
        "profile": source.profile,
        "created_by": UserSummarySerializer(source.created_by).data,
        "created_at": utc_timestamp(source.created_at),
        "latest_version": version_summary(_latest(source.versions.all())),
    }


def _failure_body(job):
    if job.state != SubmissionJob.State.FAILED:
        return None
    code, category, retryable, message = failure(job.failure_code)
    return {"code": code, "category": category, "retryable": retryable, "message": message}


def _inspection_result(job):
    """The stored headers, with suggestions and layout matches worked out on read."""
    submission = job.submission
    source = submission.import_source
    latest = _latest(source.versions.all()) if source is not None else None
    others = []
    if source is not None:
        for other in ImportSource.objects.filter(source_kind=source.source_kind).exclude(
            pk=source.pk
        ):
            other_latest = _latest(other.versions.all())
            if other_latest is not None:
                others.append((other, tuple(other_latest.content["header"])))
    sheets = []
    for sheet in job.result["sheets"]:
        header = tuple(sheet["columns"] or ())
        sheets.append(
            {
                **sheet,
                "suggestions": suggest(sheet["columns"]) if sheet["usable"] else {},
                "matches_latest_version": (
                    latest is not None and tuple(latest.content["header"]) == header
                ),
                "matching_sources": [
                    {"id": str(other.id), "name": other.name}
                    for other, other_header in others
                    if sheet["usable"] and other_header == header
                ],
            }
        )
    return {"sheets": sheets, "latest_version": version_summary(latest)}


def _preview_result(job):
    """The stored preview without customer IDs, also for previews saved before S1.6."""
    return {**job.result, "rows": without_customer_ids(job.result["rows"])}


def job_body(job):
    body = {
        "id": str(job.id),
        "kind": job.kind,
        "state": job.state,
        "requested_at": utc_timestamp(job.requested_at),
        "started_at": utc_timestamp(job.started_at) if job.started_at else None,
        "finished_at": utc_timestamp(job.finished_at) if job.finished_at else None,
        "failure": _failure_body(job),
        "result": None,
    }
    if job.kind == SubmissionJob.Kind.PREVIEW:
        body["mapping_digest"] = job.mapping_digest
        body["mapping"] = job.request["mapping"]
        body["sheet_names"] = job.request.get("sheet_names")
    if job.state == SubmissionJob.State.SUCCEEDED:
        body["result"] = (
            _inspection_result(job)
            if job.kind == SubmissionJob.Kind.INSPECTION
            else _preview_result(job)
        )
    return body


def mapping_version_body(version, submission=None):
    content = version.content
    body = {
        "id": str(version.id),
        "source": source_summary(version.source),
        "version": version.version,
        "digest": version.digest,
        "header": content["header"],
        "fields": content["fields"],
        "not_supplied": content["not_supplied"],
        "product_code_from_name": content["product_code_from_name"],
        "heading_row": version.heading_row,
        "unit_price_is_selling_price": version.unit_price_confirmed,
        "return_convention": version.return_convention,
        "currency": version.currency,
        "timezone": version.timezone,
        "date_order": version.date_order,
        "preview_id": str(version.preview_id),
        "confirmed_by": UserSummarySerializer(version.confirmed_by).data,
        "confirmed_at": utc_timestamp(version.confirmed_at),
    }
    if submission is not None:
        body["selected_sheets"] = submission.selected_sheets
    return body
