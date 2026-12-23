"""Submission endpoints S1 to S3 and execution endpoints E1 to E3 (api-10a-v1 §5 to §8)."""

import uuid

from django.conf import settings
from django.db import transaction
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from core.pagination import StandardResultsPagination
from etl.models import StagingIngestion

from .exceptions import (
    InvalidIdempotencyKey,
    NoFileUploaded,
    ReceiptNotReady,
    UnsupportedProfile,
    submissions_exception_handler,
)
from .models import Execution, Submission
from .permissions import (
    CanReadSubmissions,
    CanStartProcessing,
    CanUploadSubmission,
    visible_executions,
    visible_submissions,
)
from .processing import BATCH_SIZE
from .processing import PROFILES as PROCESSING_PROFILES
from .processing import TRANSFORMATION_VERSION
from .progress import execution_body, execution_queryset, proof_of, receipt_body
from .serializers import SubmissionSerializer
from .services import create_submission
from .state import filter_processing_state, submission_queryset
from .uploads import FILE_FIELD, IncomingFile, IncomingFileHandler, require_free_space, upload_root

PROFILES = tuple(PROCESSING_PROFILES)
DEFAULT_PROFILE = "pk-presentation"


def parse_uuid(value):
    """A canonical UUID string, or None."""
    try:
        parsed = uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if str(parsed) == str(value).lower() else None


def _idempotency_key(request):
    value = request.headers.get("Idempotency-Key")
    if value is None:
        return None
    key = parse_uuid(value.strip())
    if key is None:
        raise InvalidIdempotencyKey()
    return key


def _profile(request):
    values = [value for value in request.POST.getlist("profile") if value != ""]
    if not values:
        return DEFAULT_PROFILE
    if len(values) > 1 or values[0] not in PROFILES:
        raise UnsupportedProfile()
    return values[0]


def _discard_all(files):
    for _, items in files.lists():
        for item in items:
            if isinstance(item, IncomingFile):
                item.discard()


class SubmissionsAPIView(APIView):
    def get_exception_handler(self):
        return submissions_exception_handler


class SubmissionListView(SubmissionsAPIView):
    """S1 upload (Seller only) and S2 list (Seller: own; Manager and Admin: all)."""

    parser_classes = [MultiPartParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [CanUploadSubmission()]
        return [CanReadSubmissions()]

    def get(self, request):
        queryset = visible_submissions(submission_queryset(), request.user)
        state = request.query_params.get("processing_state")
        if state:
            queryset = filter_processing_state(queryset, state)
        queryset = queryset.order_by("-created_at", "-id")
        paginator = StandardResultsPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(SubmissionSerializer(page, many=True).data)

    def post(self, request):
        root = upload_root()
        client_request_id = _idempotency_key(request)
        require_free_space(root)
        handler = IncomingFileHandler(request._request, root, settings.SUBMISSIONS_MAX_UPLOAD_BYTES)
        request._request.upload_handlers = [handler]
        try:
            files = request.FILES
        except BaseException:
            handler.discard_partial()
            raise
        uploaded = files.getlist(FILE_FIELD)
        try:
            if len(uploaded) != 1 or not isinstance(uploaded[0], IncomingFile):
                raise NoFileUploaded()
            profile = _profile(request)
        except BaseException:
            _discard_all(files)
            raise
        submission, created = create_submission(
            user=request.user,
            incoming=uploaded[0],
            profile=profile,
            client_request_id=client_request_id,
            root=root,
        )
        body = SubmissionSerializer(submission_queryset().get(pk=submission.pk)).data
        if not created:
            return Response(body, status=status.HTTP_200_OK)
        location = f"/api/submissions/{submission.pk}/"
        return Response(body, status=status.HTTP_201_CREATED, headers={"Location": location})


class SubmissionDetailView(SubmissionsAPIView):
    """S3 detail. A submission outside the reader's scope is reported as not found."""

    permission_classes = [CanReadSubmissions]

    def get(self, request, submission_id):
        pk = parse_uuid(submission_id)
        submission = None
        if pk is not None:
            queryset = visible_submissions(submission_queryset(), request.user)
            submission = queryset.filter(pk=pk).first()
        if submission is None:
            raise NotFound()
        return Response(SubmissionSerializer(submission).data)


def _dispatch_after_commit(execution_id):
    # Imported here so the web process loads the ETL worker code only when it dispatches.
    from .tasks import dispatch_execution

    dispatch_execution(execution_id)


def _visible_execution(request, execution_id):
    pk = parse_uuid(execution_id)
    execution = None
    if pk is not None:
        queryset = visible_executions(execution_queryset(), request.user)
        execution = queryset.filter(pk=pk).first()
    if execution is None:
        raise NotFound()
    return execution


class ExecutionStartView(SubmissionsAPIView):
    """E1: the Manager starts processing. One execution per submission.

    202 with Location for a new execution, 200 with the existing one. The ETL
    ingestion and the execution are created in one transaction; the job is
    dispatched after commit (Celery) or picked up by the poller (db_poll). The
    request never waits for processing.
    """

    permission_classes = [CanStartProcessing]

    def post(self, request, submission_id):
        pk = parse_uuid(submission_id)
        if (
            pk is None
            or not visible_submissions(Submission.objects, request.user).filter(pk=pk).exists()
        ):
            raise NotFound()
        with transaction.atomic():
            submission = Submission.objects.select_for_update().get(pk=pk)
            existing = Execution.objects.filter(submission=submission).first()
            if existing is None:
                ingestion = StagingIngestion.objects.create(
                    source_kind=submission.source_kind,
                    source_reference=submission.source_reference,
                    initiated_by=request.user,
                )
                created = Execution.objects.create(
                    submission=submission,
                    ingestion=ingestion,
                    execution_key=uuid.uuid4(),
                    transformation_version=TRANSFORMATION_VERSION,
                    profile=submission.profile,
                    batch_size=BATCH_SIZE,
                    requested_by=request.user,
                    dispatch_mode=settings.SUBMISSIONS_DISPATCH,
                )
                if created.dispatch_mode == Execution.DispatchMode.CELERY:
                    transaction.on_commit(lambda: _dispatch_after_commit(created.pk))
        execution_id = existing.pk if existing is not None else created.pk
        body = execution_body(execution_queryset().get(pk=execution_id))
        if existing is not None:
            return Response(body, status=status.HTTP_200_OK)
        location = f"/api/executions/{execution_id}/"
        return Response(body, status=status.HTTP_202_ACCEPTED, headers={"Location": location})


class ExecutionDetailView(SubmissionsAPIView):
    """E2: status and progress. Outside the reader's scope it is reported as not found."""

    permission_classes = [CanReadSubmissions]

    def get(self, request, execution_id):
        return Response(execution_body(_visible_execution(request, execution_id)))


class ExecutionReceiptView(SubmissionsAPIView):
    """E3: the sealed completion receipt; 409 receipt_not_ready until it is sealed."""

    permission_classes = [CanReadSubmissions]

    def get(self, request, execution_id):
        execution = _visible_execution(request, execution_id)
        proof = proof_of(execution)
        if proof is None or proof.sealed_at is None:
            raise ReceiptNotReady()
        return Response(receipt_body(execution, proof))
