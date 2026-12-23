"""Exact error codes for the submission and execution endpoints (api-10a-v1 §10).

Every error leaves in the project envelope {"error": {"code", "message"}} built
by core.exceptions.custom_exception_handler, which is not changed. Two gaps of
that handler are closed here, for these endpoints only:

- Django's Http404 and PermissionDenied are not DRF exceptions, so the core
  handler would label them with the generic code "error". They are converted to
  DRF's NotFound / PermissionDenied first, giving "not_found" / "permission_denied".
- For an exception with a plain string detail, DRF wraps it as {"detail": ...}, which
  the core handler flattens to "detail: ...". The message is reset to the detail text.

The views of this app (added in gates B2 and B3) return
`submissions_exception_handler` from `get_exception_handler()`.
"""

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from rest_framework import exceptions, status

from core.exceptions import custom_exception_handler


class SubmissionsError(exceptions.APIException):
    """Base class: each subclass fixes its HTTP status, code and message."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "invalid"
    default_detail = "The request is invalid."


class NoFileUploaded(SubmissionsError):
    default_detail = "Attach exactly one .csv or .xlsx file in the 'file' field."


class InvalidProcessingState(SubmissionsError):
    default_detail = (
        "processing_state must be one of NOT_REQUESTED, QUEUED, RUNNING, SUCCEEDED, "
        "FAILED or INTERRUPTED."
    )


class UnsupportedFileType(SubmissionsError):
    default_code = "unsupported_file_type"
    default_detail = "Only .csv and .xlsx files are supported."


class EmptyFile(SubmissionsError):
    default_code = "empty_file"
    default_detail = "The file is empty."


class UnsupportedProfile(SubmissionsError):
    default_code = "unsupported_profile"
    default_detail = "The only supported profile is pk-presentation."


class InvalidIdempotencyKey(SubmissionsError):
    default_code = "invalid_idempotency_key"
    default_detail = "The Idempotency-Key header must be a UUID."


class InvalidXlsx(SubmissionsError):
    default_code = "invalid_xlsx"
    default_detail = "The file is not a readable .xlsx workbook."


class XlsxLimitsExceeded(SubmissionsError):
    default_code = "xlsx_limits_exceeded"
    default_detail = "The workbook exceeds the allowed size or compression limits."


class FileTooLarge(SubmissionsError):
    status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    default_code = "file_too_large"
    default_detail = "The file is larger than the allowed upload size."


class IdempotencyKeyReused(SubmissionsError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "idempotency_key_reused"
    default_detail = "This Idempotency-Key was already used for a different file."


class ReceiptNotReady(SubmissionsError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "receipt_not_ready"
    default_detail = "The receipt is not sealed yet."


class UploadLimitReached(SubmissionsError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    default_code = "upload_limit_reached"
    default_detail = "You have reached the upload limit for 24 hours. Try again later."


class StorageFull(SubmissionsError):
    status_code = status.HTTP_507_INSUFFICIENT_STORAGE
    default_code = "storage_full"
    default_detail = "The server is low on storage space. Uploads are paused."


class UploadsNotConfigured(SubmissionsError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_code = "uploads_not_configured"
    default_detail = "File uploads are not configured on this server."


def submissions_exception_handler(exc, context):
    """The project handler, with exact codes and clean messages for this app."""
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()
    response = custom_exception_handler(exc, context)
    if (
        response is not None
        and isinstance(exc, exceptions.APIException)
        and isinstance(exc.detail, str)
    ):
        response.data["error"]["message"] = str(exc.detail)
    return response
