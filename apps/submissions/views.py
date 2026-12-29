"""Submission endpoints S1 to S3 and execution endpoints E1 to E3 (api-10a-v1 §5 to §8),
and the import mapping endpoints M1 to M6 (docs/import-mapping-contract.md §10)."""

import uuid

from django.conf import settings
from django.db import IntegrityError, transaction
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from core.pagination import StandardResultsPagination
from etl.models import StagingIngestion

from .exceptions import (
    ImportSourceExists,
    ImportSourceKindMismatch,
    InvalidIdempotencyKey,
    InvalidImportSource,
    MappingDigestMismatch,
    MappingNotConfirmed,
    MappingNotExpected,
    NoFileUploaded,
    ProcessingStarted,
    ReceiptNotReady,
    UnknownImportSource,
    UnsupportedProfile,
    submissions_exception_handler,
)
from .mapping import (
    confirm_mapping,
    draft_mapping,
    inspection_of,
    latest_preview,
    remove_preview_rows,
)
from .models import Execution, ImportSource, MappingVersion, Submission, SubmissionJob
from .permissions import (
    CanMapSubmission,
    CanReadSubmissions,
    CanStartProcessing,
    CanUploadSubmission,
    visible_executions,
    visible_submissions,
)
from .processing import BATCH_SIZE, DEFAULT_MAPPED_PROFILE, MAPPED_PROFILES
from .processing import PROFILES as PROCESSING_PROFILES
from .processing import TRANSFORMATION_VERSION
from .progress import execution_body, execution_queryset, proof_of, receipt_body
from .serializers import SubmissionSerializer, import_source_body, job_body, mapping_version_body
from .services import create_submission, queue_job
from .state import filter_processing_state, submission_queryset
from .uploads import (
    FILE_FIELD,
    IncomingFile,
    IncomingFileHandler,
    require_free_space,
    source_kind_for,
    upload_root,
)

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


def _profile(request, import_source=None):
    values = [value for value in request.POST.getlist("profile") if value != ""]
    if import_source is not None:
        # A mapped submission takes its source's profile.
        if values and (len(values) > 1 or values[0] != import_source.profile):
            raise UnsupportedProfile()
        return import_source.profile
    if not values:
        return DEFAULT_PROFILE
    if len(values) > 1 or values[0] not in PROFILES:
        raise UnsupportedProfile()
    return values[0]


def _import_source(request, uploaded):
    """The optional import source named in the upload form, checked against the file."""
    values = [value for value in request.POST.getlist("import_source") if value != ""]
    if not values:
        return None
    pk = parse_uuid(values[0]) if len(values) == 1 else None
    source = ImportSource.objects.filter(pk=pk).first() if pk is not None else None
    if source is None:
        raise UnknownImportSource()
    if source_kind_for(uploaded.name) != source.source_kind:
        raise ImportSourceKindMismatch()
    return source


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
            import_source = _import_source(request, uploaded[0])
            profile = _profile(request, import_source)
        except BaseException:
            _discard_all(files)
            raise
        submission, created = create_submission(
            user=request.user,
            incoming=uploaded[0],
            profile=profile,
            client_request_id=client_request_id,
            root=root,
            import_source=import_source,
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


def _approved_mapping(submission, digest):
    """The confirmed mapping the Manager approves by starting, checked by its digest."""
    if submission.import_source_id is None:
        if digest not in (None, ""):
            raise MappingNotExpected()
        return None
    version = submission.mapping_version
    if version is None:
        raise MappingNotConfirmed()
    if digest != version.digest:
        raise MappingDigestMismatch()
    return version


def _visible_submission(request, submission_id, queryset=None):
    pk = parse_uuid(submission_id)
    submission = None
    if pk is not None:
        base = queryset if queryset is not None else Submission.objects
        submission = visible_submissions(base, request.user).filter(pk=pk).first()
    if submission is None:
        raise NotFound()
    return submission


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
        digest = request.data.get("mapping_digest") if hasattr(request.data, "get") else None
        with transaction.atomic():
            submission = Submission.objects.select_for_update().get(pk=pk)
            existing = Execution.objects.filter(submission=submission).first()
            if existing is None:
                version = _approved_mapping(submission, digest)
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
                    mapping_version=version,
                )
                remove_preview_rows(submission.pk)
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


# --- Import mapping (S1.2) ------------------------------------------------------------


IMPORT_SOURCE_KEYS = frozenset({"name", "source_kind", "sales_channel", "profile"})


def _source_name(value):
    if type(value) is not str:
        raise InvalidImportSource()
    name = " ".join(value.split())
    if not 1 <= len(name) <= 100 or not name.isprintable():
        raise InvalidImportSource()
    return name


class ImportSourceListView(SubmissionsAPIView):
    """M1 list (Seller, Manager, Admin) and M2 create (Seller only)."""

    parser_classes = [JSONParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [CanMapSubmission()]
        return [CanReadSubmissions()]

    def get(self, request):
        queryset = (
            ImportSource.objects.select_related("created_by")
            .prefetch_related("versions")
            .order_by("name", "id")
        )
        paginator = StandardResultsPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response([import_source_body(s) for s in page])

    def post(self, request):
        data = request.data
        if not isinstance(data, dict) or set(data) - IMPORT_SOURCE_KEYS:
            raise InvalidImportSource()
        name = _source_name(data.get("name"))
        kind = data.get("source_kind")
        profile = data.get("profile", DEFAULT_MAPPED_PROFILE)
        channel = data.get("sales_channel")
        if (
            kind not in Submission.SourceKind.values
            or profile not in MAPPED_PROFILES
            or channel not in ImportSource.SalesChannel.values
        ):
            raise InvalidImportSource()
        if ImportSource.objects.filter(name__iexact=name).exists():
            raise ImportSourceExists()
        try:
            with transaction.atomic():
                source = ImportSource.objects.create(
                    name=name,
                    source_kind=kind,
                    profile=profile,
                    sales_channel=channel,
                    created_by=request.user,
                )
        except IntegrityError:
            # Another request created the same name first.
            raise ImportSourceExists() from None
        source = (
            ImportSource.objects.select_related("created_by")
            .prefetch_related("versions")
            .get(pk=source.pk)
        )
        location = f"/api/import-sources/{source.pk}/"
        return Response(
            import_source_body(source),
            status=status.HTTP_201_CREATED,
            headers={"Location": location},
        )


class ImportSourceDetailView(SubmissionsAPIView):
    """M1 detail: one import source with its latest confirmed version."""

    permission_classes = [CanReadSubmissions]

    def get(self, request, source_id):
        pk = parse_uuid(source_id)
        source = (
            ImportSource.objects.select_related("created_by")
            .prefetch_related("versions")
            .filter(pk=pk)
            .first()
            if pk is not None
            else None
        )
        if source is None:
            raise NotFound()
        return Response(import_source_body(source))


def _jobs_queryset():
    return SubmissionJob.objects.select_related("submission__import_source").prefetch_related(
        "submission__import_source__versions"
    )


class SubmissionInspectionView(SubmissionsAPIView):
    """M3: the header the worker read from a mapped submission's file."""

    permission_classes = [CanReadSubmissions]

    def get(self, request, submission_id):
        submission = _visible_submission(request, submission_id)
        inspection = inspection_of(submission)
        if submission.import_source_id is None or inspection is None:
            raise NotFound()
        return Response(job_body(_jobs_queryset().get(pk=inspection.pk)))


class SubmissionPreviewView(SubmissionsAPIView):
    """M4 request a preview through a draft mapping (Seller, own submission) and
    M5 read the latest preview (Seller own, Manager, Admin)."""

    parser_classes = [JSONParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [CanMapSubmission()]
        return [CanReadSubmissions()]

    def get(self, request, submission_id):
        submission = _visible_submission(request, submission_id)
        preview = latest_preview(submission)
        if preview is None:
            raise NotFound()
        return Response(job_body(preview))

    def post(self, request, submission_id):
        submission = _visible_submission(request, submission_id)
        if submission.import_source_id is None:
            raise MappingNotExpected()
        with transaction.atomic():
            submission = Submission.objects.select_for_update().get(pk=submission.pk)
            if Execution.objects.filter(submission=submission).exists():
                raise ProcessingStarted()
            mapping, sheets = draft_mapping(submission, request.data)
            job = queue_job(
                submission,
                request.user,
                SubmissionJob.Kind.PREVIEW,
                request={
                    "mapping": mapping.content(),
                    "sheet_names": list(sheets) if sheets is not None else None,
                },
                mapping_digest=mapping.digest,
            )
        location = f"/api/submissions/{submission.pk}/preview/"
        return Response(
            job_body(SubmissionJob.objects.get(pk=job.pk)),
            status=status.HTTP_202_ACCEPTED,
            headers={"Location": location},
        )


class SubmissionMappingView(SubmissionsAPIView):
    """M6 confirm the latest preview's mapping (Seller, own submission) and read the
    confirmed mapping (Seller own, Manager, Admin)."""

    parser_classes = [JSONParser]

    def get_permissions(self):
        if self.request.method == "POST":
            return [CanMapSubmission()]
        return [CanReadSubmissions()]

    def _body(self, submission):
        version = (
            MappingVersion.objects.select_related("source", "confirmed_by")
            .filter(pk=submission.mapping_version_id)
            .first()
        )
        if version is None:
            raise NotFound()
        return mapping_version_body(version, submission)

    def get(self, request, submission_id):
        return Response(self._body(_visible_submission(request, submission_id)))

    def post(self, request, submission_id):
        submission = _visible_submission(request, submission_id)
        if submission.import_source_id is None:
            raise MappingNotExpected()
        confirm_mapping(submission.pk, request.user, request.data)
        return Response(self._body(Submission.objects.get(pk=submission.pk)))
