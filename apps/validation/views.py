"""Validation endpoints V1 to V4 (validation-api-v1, docs/validation-api.md)."""

import json

import pandas as pd
from django.db.models import F, OuterRef, Subquery
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from core.pagination import StandardResultsPagination
from core.serializer_fields import utc_timestamp
from etl.models import StagingIngestion
from etl.serialization import _read_scalar
from submissions.exceptions import ReceiptNotReady, SubmissionsError, submissions_exception_handler
from submissions.models import Submission
from submissions.state import SEALED_AT_LOOKUP
from submissions.views import parse_uuid

from . import jobs, runs, service
from .models import ValidationRequest
from .permissions import CanReadValidation, IsValidationManager
from .policy import CHECKS

NOT_REQUESTED = "NOT_REQUESTED"
# The customer reference never leaves the server through this API.
HIDDEN_FIELDS = ("external_customer_id",)
VALUE_LIMIT = 200


class InvalidCheck(SubmissionsError):
    default_detail = "check must be one of the row check codes."


class ValidationNotReady(SubmissionsError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "validation_not_ready"
    default_detail = "This import has no completed validation yet."


class ReportUnavailable(SubmissionsError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "validation_report_unavailable"
    default_detail = (
        "The saved validation result failed its integrity check, so it is not shown. "
        "Contact the administrator."
    )


class ReportOutdated(SubmissionsError):
    """Unlike a damaged result, this one can be replaced by a new request."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "validation_report_outdated"
    default_detail = "This result was made with an older set of rules. Run validation again."


def _submission(submission_id):
    pk = parse_uuid(submission_id)
    submission = None
    if pk is not None:
        submission = (
            Submission.objects.select_related("submitted_by", "execution__ingestion")
            .annotate(sealed_at=F(SEALED_AT_LOOKUP))
            .filter(pk=pk)
            .first()
        )
    if submission is None:
        raise NotFound()
    return submission


def _sealed(submission):
    execution = getattr(submission, "execution", None)
    return (
        execution is not None
        and submission.sealed_at is not None
        and execution.ingestion.status == StagingIngestion.Status.COMPLETE
    )


def _latest(submission):
    execution = getattr(submission, "execution", None)
    return None if execution is None else jobs.latest_request(execution.ingestion_id)


def _report(request):
    """The engine's committed counts, without the pinned digests a reader does not need."""
    if not jobs.rules_active(request):
        raise ReportOutdated()
    try:
        report = service.completed_report(request.run_id)
    except ValueError:
        raise ReportUnavailable() from None
    if report is None:
        raise ReportUnavailable()
    pinned = report["pinned_inputs"]
    return {
        "run_id": report["run_id"],
        "summary_digest": report["summary_digest"],
        "rules_version": pinned["rules"]["version"],
        "thresholds_version": pinned["thresholds"]["version"],
        "source_profile": pinned["source_profile"]["name"],
        "summary": report["summary"],
        "duplicate_samples": report["duplicate_samples"],
    }


def _body(submission, request):
    body = {
        "submission_id": str(submission.pk),
        "original_filename": submission.original_filename,
        "source_kind": submission.source_kind,
        "submitted_by": submission.submitted_by.username,
        "receipt_available": _sealed(submission),
        "state": NOT_REQUESTED,
        "stale": False,
        "requested_by": None,
        "requested_at": None,
        "started_at": None,
        "finished_at": None,
        "failure": None,
        "report": None,
    }
    if request is None:
        return body
    running = request.state == jobs.State.RUNNING
    body.update(
        state=request.state,
        stale=running and request.heartbeat_at < jobs.stale_before(),
        requested_by=request.requested_by.username,
        requested_at=utc_timestamp(request.requested_at),
        started_at=utc_timestamp(request.started_at),
        finished_at=utc_timestamp(request.finished_at),
    )
    if request.failure_code:
        body["failure"] = {
            "code": request.failure_code,
            "message": jobs.failure_message(request.failure_code),
        }
    if request.state == jobs.State.SUCCEEDED:
        body["report"] = _report(request)
    return body


class ValidationAPIView(APIView):
    def get_exception_handler(self):
        return submissions_exception_handler


class ValidationListView(ValidationAPIView):
    """V1: imports with a sealed receipt, newest first, and the state of their validation."""

    permission_classes = [CanReadValidation]

    def get(self, request):
        latest = ValidationRequest.objects.filter(
            ingestion_id=OuterRef("execution__ingestion_id")
        ).order_by("-requested_at", "-id")
        queryset = (
            Submission.objects.filter(
                **{f"{SEALED_AT_LOOKUP}__isnull": False},
                execution__ingestion__status=StagingIngestion.Status.COMPLETE,
            )
            .select_related("submitted_by")
            .annotate(
                sealed_at=F(SEALED_AT_LOOKUP),
                rows=F("execution__ingestion__completion_proof__staged_rows"),
                validation_state=Subquery(latest.values("state")[:1]),
                validated_at=Subquery(latest.values("finished_at")[:1]),
            )
            .order_by("-sealed_at", "-id")
        )
        paginator = StandardResultsPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(
            [
                {
                    "submission_id": str(item.pk),
                    "original_filename": item.original_filename,
                    "source_kind": item.source_kind,
                    "submitted_by": item.submitted_by.username,
                    "rows": item.rows,
                    "sealed_at": utc_timestamp(item.sealed_at),
                    "state": item.validation_state or NOT_REQUESTED,
                    "finished_at": utc_timestamp(item.validated_at),
                }
                for item in page
            ]
        )


class ValidationView(ValidationAPIView):
    """V2 status and result; V3 start. One active request per import."""

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsValidationManager()]
        return [CanReadValidation()]

    def get(self, request, submission_id):
        submission = _submission(submission_id)
        return Response(_body(submission, _latest(submission)))

    def post(self, request, submission_id):
        submission = _submission(submission_id)
        if not _sealed(submission):
            raise ReceiptNotReady()
        wanted, created = jobs.request_validation(submission, request.user)
        body = _body(submission, wanted)
        if not created:
            return Response(body, status=status.HTTP_200_OK)
        location = f"/api/submissions/{submission.pk}/validation/"
        return Response(body, status=status.HTTP_202_ACCEPTED, headers={"Location": location})


def display_value(field, cell):
    """The value as the file gave it, for reading only. Never used to repair anything."""
    if field in HIDDEN_FIELDS:
        return {"value": None, "value_hidden": True}
    if cell is None:
        return {"value": None, "value_hidden": False}
    if "ser_v1_json" in cell:
        cell = json.loads(cell["ser_v1_json"])
    value = _read_scalar(cell, "value")
    if value is None or value is pd.NA or value is pd.NaT:
        return {"value": None, "value_hidden": False}
    text = str(value).replace("\x00", "\u2400")
    if len(text) > VALUE_LIMIT:
        text = text[:VALUE_LIMIT] + "\u2026"
    return {"value": text, "value_hidden": False}


class FindingListView(ValidationAPIView):
    """V4: the flagged rows of the completed validation, in file order. Manager only."""

    permission_classes = [IsValidationManager]

    def get(self, request, submission_id):
        wanted = _latest(_submission(submission_id))
        if wanted is None or wanted.state != jobs.State.SUCCEEDED:
            raise ValidationNotReady()
        findings = runs.completed_field_findings(wanted.run_id)
        check = request.query_params.get("check")
        if check:
            if check not in {code.value for code in CHECKS}:
                raise InvalidCheck()
            findings = findings.filter(check_code=check)
        findings = findings.order_by("result__batch_number", "result__position", "id").values(
            "id",
            "check_code",
            "field",
            "detail",
            "input_value",
            batch_number=F("result__batch_number"),
            position=F("result__position"),
        )
        paginator = StandardResultsPagination()
        page = paginator.paginate_queryset(findings, request, view=self)
        return paginator.get_paginated_response(
            [
                {
                    "id": item["id"],
                    "batch_number": item["batch_number"],
                    "position": item["position"],
                    "check": item["check_code"],
                    "field": item["field"],
                    "reason": item["detail"],
                    **display_value(item["field"], item["input_value"]),
                }
                for item in page
            ]
        )
