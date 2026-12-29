"""The queue in front of the engine (validation-api-v1): request, claim, run, sweep.

queue -> claim -> heartbeat -> engine -> final write. The engine decides everything
about results and fences its own writes; this module only records what became of a
request. Raw exception text goes to the server log only.
"""

import logging
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import InterfaceError, OperationalError, close_old_connections, transaction
from django.utils import timezone

from submissions.models import Execution, Submission
from submissions.worker import Heartbeat

from . import dataset, registries, runs, service
from .codes import FailureCode, RefusalCode, RunStatus
from .exceptions import ValidationRefused
from .models import ValidationRequest

logger = logging.getLogger(__name__)

State = ValidationRequest.State

UNAVAILABLE = "validation_unavailable"
WORKER_LOST = "worker_lost"
DATABASE_UNAVAILABLE = "database_unavailable"
INTERNAL = "internal_error"

# code -> the fixed message the API shows. Engine codes are stored in lower case.
FAILURES = {
    UNAVAILABLE: "Validation is not installed correctly on this server.",
    WORKER_LOST: "The worker stopped before validation finished. Try again.",
    DATABASE_UNAVAILABLE: "The database was unavailable during validation. Try again.",
    INTERNAL: "An unexpected error stopped validation.",
    FailureCode.LEASE_EXPIRED.value.lower(): (
        "Validation stopped responding and was released. Try again."
    ),
    FailureCode.EVIDENCE_SCHEMA_UNEXPECTED.value.lower(): (
        "The import's saved evidence has a format validation cannot read."
    ),
    FailureCode.HANDOFF_RECONCILIATION_FAILED.value.lower(): (
        "The stored rows do not match the import's sealed receipt."
    ),
    FailureCode.REGISTRY_DIGEST_CHANGED.value.lower(): (
        "The validation rules changed while the check was running."
    ),
    RefusalCode.INGESTION_NOT_COMPLETE.value.lower(): "The import has no sealed receipt.",
    RefusalCode.SOURCE_NOT_SUPPORTED.value.lower(): (
        "Only CSV and Excel imports can be validated."
    ),
    RefusalCode.TRANSFORMATION_VERSION_NOT_SUPPORTED.value.lower(): (
        "This import was processed with a version that validation does not support."
    ),
    RefusalCode.PROFILE_NOT_REGISTERED.value.lower(): (
        "This import's file profile is not registered for validation."
    ),
}


def failure_message(code):
    return FAILURES.get(code, FAILURES[INTERNAL])


def latest_request(ingestion_id):
    return (
        ValidationRequest.objects.select_related("requested_by", "run")
        .filter(ingestion_id=ingestion_id)
        .order_by("-requested_at", "-id")
        .first()
    )


def rules_active(request):
    return request.run.pinned_inputs["rules"]["version"] in registries.ACTIVE_RULES


def _reusable(request):
    """A failed request, or a result from a retired rule set, does not block a new one."""
    if request is None or request.state == State.FAILED:
        return False
    if request.state == State.SUCCEEDED:
        return rules_active(request)
    return True


def request_validation(submission, user):
    """Return (request, created). The submission row is locked, so clicks cannot race."""
    with transaction.atomic():
        Submission.objects.select_for_update().get(pk=submission.pk)
        ingestion_id = submission.execution.ingestion_id
        existing = latest_request(ingestion_id)
        if _reusable(existing):
            return existing, False
        created = ValidationRequest.objects.create(
            ingestion_id=ingestion_id, requested_by=user, queued_at=timezone.now()
        )
        if settings.SUBMISSIONS_DISPATCH == "celery":
            transaction.on_commit(lambda: _dispatch_after_commit(created.pk))
    return created, True


def _dispatch_after_commit(request_id):
    from .tasks import dispatch_request

    dispatch_request(request_id)


# --- Worker ---------------------------------------------------------------------------


def claim(request_id):
    """QUEUED -> RUNNING for exactly one worker. Returns the token, or None if not claimed."""
    token = uuid.uuid4()
    now = timezone.now()
    claimed = ValidationRequest.objects.filter(pk=request_id, state=State.QUEUED).update(
        state=State.RUNNING, worker_token=token, started_at=now, heartbeat_at=now
    )
    return token if claimed else None


def _owned(request_id, token):
    return ValidationRequest.objects.filter(pk=request_id, state=State.RUNNING, worker_token=token)


def _failed(code, run_id=None):
    if code not in FAILURES:
        code = INTERNAL
    return {
        "state": State.FAILED,
        "finished_at": timezone.now(),
        "failure_code": code,
        "run_id": run_id,
    }


def return_convention(ingestion_id):
    """The convention declared with the mapping this import was read with (S1.5).

    None for a template file, which keeps the template convention.
    """
    return (
        Execution.objects.filter(ingestion_id=ingestion_id)
        .values_list("mapping_version__return_convention", flat=True)
        .first()
    )


def _run_engine(ingestion_id):
    """Run or reuse a validation. Returns the fields of the request's next state."""
    unavailable = dataset.gx_unavailable()
    if unavailable:
        # Before any claim on the engine: a missing dependency must not cost a row pass.
        logger.error("Validation is unavailable: %s.", unavailable)
        return _failed(UNAVAILABLE)
    report = service.validate_ingestion(
        ingestion_id, return_convention=return_convention(ingestion_id)
    )
    if report["status"] == runs.IN_PROGRESS:
        # Another worker, or one that died less than a lease ago, still holds the run.
        return {
            "state": State.QUEUED,
            "worker_token": None,
            "queued_at": timezone.now(),
        }
    if report["status"] == RunStatus.FAILED:
        return _failed(report["failure_code"].lower(), report["run_id"])
    return {
        "state": State.SUCCEEDED,
        "finished_at": timezone.now(),
        "run_id": report["run_id"],
    }


def run_request(request_id):
    """Run one request if it can be claimed. Returns the state written, or None."""
    token = claim(request_id)
    if token is None:
        logger.info("Validation request %s: not QUEUED; nothing to do.", request_id)
        return None
    ingestion_id = ValidationRequest.objects.values_list("ingestion_id", flat=True).get(
        pk=request_id
    )
    heartbeat = Heartbeat(
        request_id,
        token,
        settings.SUBMISSIONS_HEARTBEAT_SECONDS,
        owned=_owned,
        label="Validation request",
    )
    heartbeat.start()
    try:
        fields = _run_engine(ingestion_id)
    except ValidationRefused as exc:
        logger.warning("Validation request %s refused: %s.", request_id, exc.code.value)
        fields = _failed(exc.code.value.lower())
    except (OperationalError, InterfaceError):
        logger.exception("Validation request %s: the database was unavailable.", request_id)
        close_old_connections()
        fields = _failed(DATABASE_UNAVAILABLE)
    except Exception:
        logger.exception("Validation request %s failed.", request_id)
        fields = _failed(INTERNAL)
    finally:
        heartbeat.finish()
    if not _owned(request_id, token).update(**fields):
        logger.warning("Validation request %s: ownership lost; state not written.", request_id)
        return None
    return fields["state"]


# --- Recovery ---------------------------------------------------------------------------


def stale_before(now=None):
    return (now or timezone.now()) - timedelta(seconds=settings.SUBMISSIONS_STALE_AFTER_SECONDS)


def next_queued():
    return (
        ValidationRequest.objects.filter(state=State.QUEUED)
        .order_by("queued_at")
        .values_list("pk", flat=True)
        .first()
    )


def sweep(now=None):
    """Fail requests whose worker is gone; return QUEUED ones that need dispatching again.

    The engine is not touched. If the lost worker's run still holds its lease, a new
    request waits in the queue until the engine releases or completes it.
    """
    now = now or timezone.now()
    lost = ValidationRequest.objects.filter(
        state=State.RUNNING, heartbeat_at__lt=stale_before(now)
    ).update(state=State.FAILED, finished_at=now, failure_code=WORKER_LOST)
    if lost:
        logger.warning("Validation sweep: %d request(s) lost their worker.", lost)
    waiting = now - timedelta(seconds=settings.SUBMISSIONS_QUEUED_RECOVERY_SECONDS)
    return list(
        ValidationRequest.objects.filter(state=State.QUEUED, queued_at__lt=waiting)
        .order_by("queued_at")
        .values_list("pk", flat=True)
    )
