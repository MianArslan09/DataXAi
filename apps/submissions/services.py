"""Creating a submission from a received file (api-10a-v1 §5 steps 3 to 5).

A submission for an import source (import mapping S1.2) also gets its inspection
job in the same transaction; in Celery mode it is dispatched after the commit.
"""

import os
import uuid
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Count, Sum
from django.utils import timezone

from .exceptions import EmptyFile, IdempotencyKeyReused, UploadLimitReached
from .models import Submission, SubmissionJob
from .uploads import (
    IncomingFile,
    inspect_xlsx,
    original_filename_for,
    safe_source_reference,
    source_kind_for,
    stored_file_path,
)


def _same_upload(existing, incoming, source_kind, profile, import_source):
    return (
        existing.content_sha256 == incoming.sha256
        and existing.size_bytes == incoming.size
        and existing.source_kind == source_kind
        and existing.profile == profile
        and existing.import_source_id == (import_source.pk if import_source else None)
    )


def _repeat(user, client_request_id, incoming, source_kind, profile, import_source):
    """The submission an earlier request created with this key, if the file matches."""
    existing = Submission.objects.filter(
        submitted_by=user, client_request_id=client_request_id
    ).first()
    if existing is None:
        return None
    if not _same_upload(existing, incoming, source_kind, profile, import_source):
        raise IdempotencyKeyReused()
    return existing


def queue_job(submission, user, kind, **values):
    """Create a QUEUED submission job; in Celery mode dispatch it after the commit."""
    job = SubmissionJob.objects.create(
        submission=submission,
        kind=kind,
        requested_by=user,
        dispatch_mode=settings.SUBMISSIONS_DISPATCH,
        **values,
    )
    if job.dispatch_mode == "celery":
        transaction.on_commit(lambda: _dispatch_job(job.pk))
    return job


def _dispatch_job(job_id):
    # Imported here so the web process loads the worker code only when it dispatches.
    from .tasks import dispatch_job

    dispatch_job(job_id)


def _move_into_place(source: Path, target: Path):
    os.replace(source, target)


def _remove_stored(final: Path, created_dir: bool):
    """Undo a failed store. The folder is new and this request's own, so whatever is
    at `final` (the moved file, even when the failure came right after the move) is
    removed with it."""
    if not created_dir:
        return
    try:
        final.unlink()
    except FileNotFoundError:
        pass
    try:
        final.parent.rmdir()
    except OSError:
        pass


def _require_within_daily_limit(user, new_bytes):
    """Refuse an upload above the user's limit for the last 24 hours.

    The user's row is locked until the transaction ends, so simultaneous uploads are
    counted one after the other.
    """
    get_user_model().objects.select_for_update(no_key=True).get(pk=user.pk)
    recent = Submission.objects.filter(
        submitted_by=user, created_at__gt=timezone.now() - timedelta(hours=24)
    ).aggregate(count=Count("pk"), size=Sum("size_bytes"))
    if (
        recent["count"] >= settings.SUBMISSIONS_DAILY_MAX_UPLOADS
        or (recent["size"] or 0) + new_bytes > settings.SUBMISSIONS_DAILY_MAX_BYTES
    ):
        raise UploadLimitReached()


def create_submission(
    *, user, incoming: IncomingFile, profile, client_request_id, root, import_source=None
):
    """Store `incoming` as a new submission, or return the original for a repeated key.

    Returns (submission, created). The received temporary file is always gone
    afterwards: moved into place for a new submission, deleted otherwise. The
    move happens inside the database transaction and is undone if it fails.
    """
    try:
        source_kind = source_kind_for(incoming.name)
        if incoming.size == 0:
            raise EmptyFile()
        if source_kind == Submission.SourceKind.EXCEL:
            inspect_xlsx(incoming.path)
        if client_request_id is not None:
            existing = _repeat(
                user, client_request_id, incoming, source_kind, profile, import_source
            )
            if existing is not None:
                return existing, False

        submission_id = uuid.uuid4()
        reference = safe_source_reference(incoming.name, submission_id)
        storage_path = f"{submission_id}/{reference}"
        final = stored_file_path(root, storage_path)
        created_dir = False
        try:
            with transaction.atomic():
                _require_within_daily_limit(user, incoming.size)
                submission = Submission.objects.create(
                    id=submission_id,
                    submitted_by=user,
                    original_filename=original_filename_for(incoming.name) or reference,
                    source_reference=reference,
                    source_kind=source_kind,
                    profile=profile,
                    size_bytes=incoming.size,
                    content_sha256=incoming.sha256,
                    storage_path=storage_path,
                    client_request_id=client_request_id,
                    import_source=import_source,
                )
                if import_source is not None:
                    queue_job(submission, user, SubmissionJob.Kind.INSPECTION)
                final.parent.mkdir()
                created_dir = True
                _move_into_place(incoming.path, final)
        except IntegrityError:
            _remove_stored(final, created_dir)
            # Another request with the same key won the unique constraint.
            existing = None
            if client_request_id is not None:
                existing = _repeat(
                    user, client_request_id, incoming, source_kind, profile, import_source
                )
            if existing is None:
                raise
            return existing, False
        except BaseException:
            _remove_stored(final, created_dir)
            raise
        return submission, True
    finally:
        incoming.discard()
