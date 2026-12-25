"""Django system checks for the submissions settings (run by `manage.py check`)."""

from pathlib import Path

from django.conf import settings
from django.core.checks import Error, register

DISPATCH_MODES = ("celery", "db_poll")
MAX_UPLOAD_ROOT_LENGTH = 80

_POSITIVE_INTEGER_SETTINGS = (
    "SUBMISSIONS_MAX_UPLOAD_BYTES",
    "SUBMISSIONS_DAILY_MAX_UPLOADS",
    "SUBMISSIONS_DAILY_MAX_BYTES",
    "SUBMISSIONS_MIN_FREE_BYTES",
    "SUBMISSIONS_XLSX_MAX_ENTRIES",
    "SUBMISSIONS_XLSX_MAX_UNCOMPRESSED_BYTES",
    "SUBMISSIONS_XLSX_MAX_COMPRESSION_RATIO",
    "SUBMISSIONS_CLAIM_TTL_SECONDS",
    "SUBMISSIONS_HEARTBEAT_SECONDS",
    "SUBMISSIONS_STALE_AFTER_SECONDS",
    "SUBMISSIONS_QUEUED_RECOVERY_SECONDS",
    "SUBMISSIONS_JOB_TIMEOUT_SECONDS",
)


def _inside(path: Path, other) -> bool:
    if not other:
        return False
    other = Path(other).resolve()
    return path == other or path.is_relative_to(other) or other.is_relative_to(path)


@register()
def check_submission_settings(app_configs, **kwargs):
    errors = []
    if settings.SUBMISSIONS_DISPATCH not in DISPATCH_MODES:
        errors.append(
            Error(
                "SUBMISSIONS_DISPATCH must be 'celery' or 'db_poll'.",
                id="submissions.E001",
            )
        )
    for name in _POSITIVE_INTEGER_SETTINGS:
        value = getattr(settings, name)
        if type(value) is not int or value < 1:
            errors.append(Error(f"{name} must be a positive integer.", id="submissions.E002"))
    heartbeat = settings.SUBMISSIONS_HEARTBEAT_SECONDS
    stale = settings.SUBMISSIONS_STALE_AFTER_SECONDS
    if type(heartbeat) is int and type(stale) is int and stale <= 2 * heartbeat:
        errors.append(
            Error(
                "SUBMISSIONS_STALE_AFTER_SECONDS must exceed twice the heartbeat interval.",
                id="submissions.E003",
            )
        )
    for name in ("DATAXAI_BUSINESS_ID", "DATAXAI_BUSINESS_NAME"):
        if not str(getattr(settings, name) or "").strip():
            errors.append(Error(f"{name} must not be empty.", id="submissions.E004"))
    root = str(settings.SUBMISSIONS_UPLOAD_ROOT or "")
    if root:
        path = Path(root)
        if not path.is_absolute():
            errors.append(
                Error("SUBMISSIONS_UPLOAD_ROOT must be an absolute path.", id="submissions.E005")
            )
        else:
            if len(root) > MAX_UPLOAD_ROOT_LENGTH:
                errors.append(
                    Error(
                        f"SUBMISSIONS_UPLOAD_ROOT must be at most {MAX_UPLOAD_ROOT_LENGTH} "
                        "characters so stored file paths stay within the Windows path limit.",
                        id="submissions.E007",
                    )
                )
            resolved = path.resolve()
            served = [settings.BASE_DIR, settings.STATIC_ROOT, getattr(settings, "MEDIA_ROOT", "")]
            served.extend(settings.STATICFILES_DIRS)
            served.extend(filter(None, [settings.ETL_SNAPSHOT_ROOT, settings.ETL_ACTIVATION_DIR]))
            if any(_inside(resolved, other) for other in served):
                errors.append(
                    Error(
                        "SUBMISSIONS_UPLOAD_ROOT must not overlap the repository, a served "
                        "directory, the snapshot root or the activation directory.",
                        id="submissions.E006",
                    )
                )
    return errors
