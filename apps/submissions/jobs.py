"""Worker jobs that read a submission's file before processing (import mapping S1.2).

claim -> check the stored file -> inspect or preview -> final write.

- INSPECTION reads the header (or every worksheet's header) through
  etl.import_preview.inspect_file.
- PREVIEW reads the first rows through the job's draft mapping and interprets them
  with the submission's profile, through etl.import_preview.preview_file.

Both write nothing to the ETL tables. Every state write after the claim is
conditional on this worker's token. Results may hold the file's column names and
sample values (shown only to readers of the submission); failures keep a fixed
code, and raw exception text goes only to the server log, as for executions.
"""

import logging
import uuid

from django.db import InterfaceError, OperationalError
from django.db.models import F
from django.utils import timezone

from etl.column_mapping import ColumnMapping, ColumnMappingError
from etl.exceptions import MalformedSourceError, SourceNotFoundError
from etl.import_preview import inspect_file, preview_file
from etl.source_snapshots import SnapshotError

from .exceptions import InvalidXlsx, UploadsNotConfigured, XlsxLimitsExceeded
from .mapping import phone_like_customer_ids, remove_preview_rows, without_customer_ids
from .models import Execution, SubmissionJob
from .processing import PROFILES, TRANSFORMATION_VERSION
from .uploads import inspect_xlsx, stored_file_path, upload_root
from .worker import ExecutionFailure, _file_digest

logger = logging.getLogger(__name__)

RUNNING = SubmissionJob.State.RUNNING

# Checked in order; the first match wins.
_ERROR_CODES = (
    ((OperationalError, InterfaceError), "database_unavailable"),
    (ColumnMappingError, "mapping_mismatch"),
    (MalformedSourceError, "malformed_source"),
    (SourceNotFoundError, "upload_missing"),
    (SnapshotError, "snapshot_unavailable"),
)


def claim_job(job_id):
    """QUEUED -> RUNNING for exactly one worker. Returns the token, or None."""
    token = uuid.uuid4()
    claimed = SubmissionJob.objects.filter(pk=job_id, state=SubmissionJob.State.QUEUED).update(
        state=RUNNING,
        worker_token=token,
        started_at=timezone.now(),
        attempt_count=F("attempt_count") + 1,
    )
    return token if claimed else None


def _owned(job_id, token):
    return SubmissionJob.objects.filter(pk=job_id, state=RUNNING, worker_token=token)


def stored_file(submission):
    """The submission's stored file, unchanged since upload."""
    try:
        path = stored_file_path(upload_root(), submission.storage_path)
    except UploadsNotConfigured:
        raise ExecutionFailure("upload_missing") from None
    if not path.is_file():
        raise ExecutionFailure("upload_missing")
    digest, size = _file_digest(path)
    if digest != submission.content_sha256 or size != submission.size_bytes:
        raise ExecutionFailure("upload_changed")
    if submission.source_kind == "EXCEL":
        try:
            inspect_xlsx(path)
        except (InvalidXlsx, XlsxLimitsExceeded):
            raise ExecutionFailure("malformed_source") from None
    return path


def _same_snapshot(snapshot, submission):
    if snapshot.sha256 != submission.content_sha256 or snapshot.size_bytes != submission.size_bytes:
        raise ExecutionFailure("upload_changed")


def inspection_result(path, submission):
    inspection = inspect_file(path, source_kind=submission.source_kind)
    _same_snapshot(inspection.snapshot, submission)
    return {
        "sheets": [
            {
                "name": sheet.sheet,
                "columns": list(sheet.columns) if sheet.columns is not None else None,
                "column_count": sheet.column_count,
                "usable": sheet.usable,
            }
            for sheet in inspection.sheets
        ]
    }


def preview_result(path, job):
    submission = job.submission
    mapping = ColumnMapping.from_content(job.request["mapping"], version=1)
    if mapping.digest != job.mapping_digest:
        raise ExecutionFailure("internal_error")
    sheets = job.request.get("sheet_names")
    preview = preview_file(
        path,
        source_kind=submission.source_kind,
        filename=submission.source_reference,
        mapping=mapping,
        profile=PROFILES[submission.profile],
        transformation_version=TRANSFORMATION_VERSION,
        sheet_names=tuple(sheets) if sheets is not None else None,
    )
    _same_snapshot(preview.snapshot, submission)
    rows = list(preview.rows)
    return {
        # The phone check below needs the customer IDs; the stored rows do not.
        "rows": without_customer_ids(rows),
        "row_count": len(rows),
        "safe_rows": preview.safe_rows,
        "unresolved_rows": preview.unresolved_rows,
        "interpretation_failed": preview.interpretation_failed,
        "customer_id_phone_like": phone_like_customer_ids(rows),
        "order_id_prefix_c_rows": preview.prefix_c_rows,
        "rows_removed": False,
    }


def classify_job(exc):
    if isinstance(exc, ExecutionFailure):
        return exc.code
    for types, code in _ERROR_CODES:
        if isinstance(exc, types):
            return code
    return "internal_error"


def run_job(job_id):
    """Run one job if it can be claimed. Returns the final state written, or None."""
    token = claim_job(job_id)
    if token is None:
        logger.info("Submission job %s: not QUEUED; nothing to do.", job_id)
        return None
    job = SubmissionJob.objects.select_related("submission").get(pk=job_id)
    try:
        path = stored_file(job.submission)
        if job.kind == SubmissionJob.Kind.INSPECTION:
            result = inspection_result(path, job.submission)
        else:
            result = preview_result(path, job)
    except Exception as exc:
        code = classify_job(exc)
        logger.exception("Submission job %s failed with %s.", job_id, code)
        written = _owned(job_id, token).update(
            state=SubmissionJob.State.FAILED, finished_at=timezone.now(), failure_code=code
        )
        state = SubmissionJob.State.FAILED
    else:
        written = _owned(job_id, token).update(
            state=SubmissionJob.State.SUCCEEDED, finished_at=timezone.now(), result=result
        )
        state = SubmissionJob.State.SUCCEEDED
    if not written:
        logger.warning("Submission job %s: ownership lost; final state not written.", job_id)
        return None
    if (
        state == SubmissionJob.State.SUCCEEDED
        and job.kind == SubmissionJob.Kind.PREVIEW
        and Execution.objects.filter(submission_id=job.submission_id).exists()
    ):
        # Processing started while the preview ran: its sample rows are not kept.
        remove_preview_rows(job.submission_id)
    return state
