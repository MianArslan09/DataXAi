"""The worker job for one execution (api-10a-v1 §7.4 and §10).

claim -> heartbeat -> preflight -> bind (only if no proof) -> complete -> final write.

- Every state write after the claim is conditional on this worker's token, so a
  worker that lost ownership (the sweep marked it INTERRUPTED) writes nothing more.
- The accepted ETL is used only through bind_file_ingestion, complete_bound_ingestion
  and activation_time. Its own claim fencing protects staging and attempts.
- Failures are stored as a fixed code, category and retry flag (processing.FAILURES).
  Raw exception text goes only to the server log.
"""

import hashlib
import logging
import threading
import uuid

from django.conf import settings
from django.db import InterfaceError, OperationalError, connections
from django.db.models import F
from django.utils import timezone

from etl.column_mapping import ColumnMapping, ColumnMappingError
from etl.exceptions import (
    AmbiguousColumnsError,
    AttemptConflictError,
    AttemptIntegrityError,
    AttemptRegistrationError,
    MalformedSourceError,
    MissingColumnsError,
    SerializationError,
    SourceNotFoundError,
    StagingConflictError,
    StagingIngestionError,
    StagingIntegrityError,
    TypeConversionError,
)
from etl.import_preview import count_prefix_c_orders
from etl.ingestion_completion import (
    CsvScope,
    ExcelScope,
    bind_file_ingestion,
    complete_bound_ingestion,
)
from etl.models import IngestionCompletionProof, TransformationAttempt
from etl.source_snapshots import SnapshotError
from etl.transformation_attempts import activation_time

from .exceptions import InvalidXlsx, UploadsNotConfigured, XlsxLimitsExceeded
from .models import Execution, Submission
from .processing import PROFILES, failure
from .uploads import inspect_xlsx, stored_file_path, upload_root

logger = logging.getLogger(__name__)

RUNNING = Execution.State.RUNNING

# Checked in order; the first match wins.
_ERROR_CODES = (
    ((OperationalError, InterfaceError), "database_unavailable"),
    (TypeConversionError, "type_conversion_error"),
    (MissingColumnsError, "missing_columns"),
    (AmbiguousColumnsError, "ambiguous_columns"),
    # A mapping refusal is a malformed-source error; it has its own code (S1.2).
    (ColumnMappingError, "mapping_mismatch"),
    (MalformedSourceError, "malformed_source"),
    (SourceNotFoundError, "upload_missing"),
    (SnapshotError, "snapshot_unavailable"),
    (SerializationError, "serialization_error"),
    (StagingConflictError, "staging_conflict"),
    (StagingIngestionError, "staging_ingestion_error"),
    (AttemptConflictError, "attempt_conflict"),
    (AttemptIntegrityError, "attempt_integrity_error"),
    (AttemptRegistrationError, "attempt_registration_error"),
)


class ExecutionFailure(Exception):
    """A failure the worker detected itself, with its contract code."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def claim(execution_id):
    """QUEUED -> RUNNING for exactly one worker. Returns the token, or None if not claimed."""
    token = uuid.uuid4()
    now = timezone.now()
    claimed = Execution.objects.filter(pk=execution_id, state=Execution.State.QUEUED).update(
        state=RUNNING,
        worker_token=token,
        started_at=now,
        heartbeat_at=now,
        attempt_count=F("attempt_count") + 1,
    )
    return token if claimed else None


def _owned(execution_id, token):
    return Execution.objects.filter(pk=execution_id, state=RUNNING, worker_token=token)


class Heartbeat(threading.Thread):
    """Refreshes heartbeat_at while the job runs; stops for good once ownership is lost.

    `owned(job_id, token)` selects the job's row; validation jobs pass their own.
    """

    def __init__(self, execution_id, token, interval, owned=_owned, label="Execution"):
        super().__init__(name=f"heartbeat-{execution_id}", daemon=True)
        self.execution_id = execution_id
        self.token = token
        self.interval = interval
        self.owned = owned
        self.label = label
        self.lost = False
        self._finished = threading.Event()

    def beat(self):
        """One conditional heartbeat. Returns False when this worker no longer owns the row."""
        if not self.owned(self.execution_id, self.token).update(heartbeat_at=timezone.now()):
            self.lost = True
        return not self.lost

    def run(self):
        try:
            while not self._finished.wait(self.interval):
                try:
                    if not self.beat():
                        logger.warning(
                            "%s %s: ownership lost; heartbeat stopped.",
                            self.label,
                            self.execution_id,
                        )
                        return
                except Exception:
                    logger.exception("%s %s: heartbeat failed.", self.label, self.execution_id)
        finally:
            connections.close_all()

    def finish(self):
        self._finished.set()
        if self.is_alive():
            self.join(timeout=self.interval + 5)


def _file_digest(path):
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
            size += len(block)
    return digest.hexdigest(), size


def preflight(execution, submission):
    """Refuse to start unless processing is activated and the stored file is unchanged."""
    try:
        activation_time(execution.transformation_version)
    except AttemptRegistrationError:
        raise ExecutionFailure("etl_not_activated") from None
    try:
        path = stored_file_path(upload_root(), submission.storage_path)
    except UploadsNotConfigured:
        raise ExecutionFailure("upload_missing") from None
    if not path.is_file():
        raise ExecutionFailure("upload_missing")
    digest, size = _file_digest(path)
    if digest != submission.content_sha256 or size != submission.size_bytes:
        raise ExecutionFailure("upload_changed")
    if submission.source_kind == Submission.SourceKind.EXCEL:
        try:
            inspect_xlsx(path)
        except (InvalidXlsx, XlsxLimitsExceeded):
            raise ExecutionFailure("malformed_source") from None
    return path


def _scope(execution, submission):
    version = execution.mapping_version
    if version is None:
        # A canonical file: exactly the Volume 10a scope (recipe file-parser-v1).
        if submission.source_kind == Submission.SourceKind.EXCEL:
            return ExcelScope(filename=submission.source_reference, batch_size=execution.batch_size)
        return CsvScope(filename=submission.source_reference, batch_size=execution.batch_size)
    # A confirmed mapping (S1.2). Only the first binding uses it: a retry or recovery
    # reads the mapping from the bound recipe (file-parser-v2).
    mapping = ColumnMapping.from_content(version.content, version=version.version)
    if submission.source_kind == Submission.SourceKind.EXCEL:
        sheets = submission.selected_sheets
        return ExcelScope(
            filename=submission.source_reference,
            batch_size=execution.batch_size,
            sheet_names=tuple(sheets) if sheets is not None else None,
            mapping=mapping,
        )
    return CsvScope(
        filename=submission.source_reference, batch_size=execution.batch_size, mapping=mapping
    )


def _check_order_numbers(execution, submission, path):
    """Before the first binding of a mapped file: refuse order numbers starting with "C"
    unless the shop declared that convention (they would be read as cancellations)."""
    version = execution.mapping_version
    if version is None or version.return_convention == "INVOICE_PREFIX_C":
        return
    scope = _scope(execution, submission)
    count = count_prefix_c_orders(
        path,
        source_kind=submission.source_kind,
        filename=submission.source_reference,
        mapping=scope.mapping,
        sheet_names=getattr(scope, "sheet_names", None),
    )
    if count:
        logger.info("Execution %s: %d order numbers start with C.", execution.pk, count)
        raise ExecutionFailure("order_id_prefix_c")


def process(execution):
    """Bind (only if there is no proof yet) and complete. Returns the sealed proof."""
    submission = execution.submission
    path = preflight(execution, submission)
    if not IngestionCompletionProof.objects.filter(pk=execution.ingestion_id).exists():
        _check_order_numbers(execution, submission, path)
        bind_file_ingestion(
            ingestion_id=execution.ingestion_id,
            input_path=path,
            scope=_scope(execution, submission),
            execution_key=execution.execution_key,
            profile=PROFILES[execution.profile],
            transformation_version=execution.transformation_version,
            expected_sha256=submission.content_sha256,
        )
    proof = complete_bound_ingestion(
        ingestion_id=execution.ingestion_id,
        claim_ttl_seconds=settings.SUBMISSIONS_CLAIM_TTL_SECONDS,
    )
    if proof.sealed_at is None:
        raise ExecutionFailure("receipt_missing")
    return proof


def failed_attempt_code(execution):
    """The failure code of a failed ETL attempt of this execution, if there is one."""
    return (
        TransformationAttempt.objects.filter(
            batch__ingestion_id=execution.ingestion_id,
            attempt_key=execution.execution_key,
            status="FAILED",
        )
        .values_list("failure_code", flat=True)
        .first()
    )


def classify(exc, execution):
    """The contract failure code for an exception raised while processing."""
    if isinstance(exc, ExecutionFailure):
        return exc.code
    if isinstance(exc, StagingIntegrityError):
        # A batch whose interpretation failed surfaces as a staging integrity error;
        # the failed attempt says why.
        try:
            attempt_code = failed_attempt_code(execution)
        except Exception:
            logger.exception("Execution %s: could not read the failed attempt.", execution.pk)
            attempt_code = None
        if attempt_code == "TYPE_CONVERSION_ERROR":
            return "type_conversion_error"
        if attempt_code is not None:
            return "attempt_failed"
        return "staging_integrity_error"
    for types, code in _ERROR_CODES:
        if isinstance(exc, types):
            return code
    return "internal_error"


def _finish_success(execution_id, token, sealed_at):
    return _owned(execution_id, token).update(
        state=Execution.State.SUCCEEDED, finished_at=sealed_at
    )


def _finish_failure(execution_id, token, code):
    code, category, retryable, _ = failure(code)
    return _owned(execution_id, token).update(
        state=Execution.State.FAILED,
        finished_at=timezone.now(),
        failure_code=code,
        failure_category=category,
        failure_retryable=retryable,
    )


def run_execution(execution_id):
    """Run one execution if it can be claimed. Returns the final state written, or None."""
    token = claim(execution_id)
    if token is None:
        logger.info("Execution %s: not QUEUED; nothing to do.", execution_id)
        return None
    execution = Execution.objects.select_related("submission", "mapping_version").get(
        pk=execution_id
    )
    heartbeat = Heartbeat(execution_id, token, settings.SUBMISSIONS_HEARTBEAT_SECONDS)
    heartbeat.start()
    try:
        try:
            proof = process(execution)
        except Exception as exc:
            code = classify(exc, execution)
            logger.exception("Execution %s failed with %s.", execution_id, code)
            heartbeat.finish()
            written = _finish_failure(execution_id, token, code)
            state = Execution.State.FAILED
        else:
            heartbeat.finish()
            written = _finish_success(execution_id, token, proof.sealed_at)
            state = Execution.State.SUCCEEDED
    finally:
        heartbeat.finish()
    if not written:
        logger.warning("Execution %s: ownership lost; final state not written.", execution_id)
        return None
    return state
