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
    default_detail = "The profile is not supported."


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


# --- Import mapping (S1.2, docs/import-mapping-contract.md §10) ------------------------


class InvalidImportSource(SubmissionsError):
    default_code = "invalid_import_source"
    default_detail = (
        "Give a name of 1 to 100 printable characters, a source_kind of CSV or EXCEL, "
        "a sales_channel of POS, WHATSAPP, INSTAGRAM or OTHER, and a supported profile."
    )


class ImportSourceExists(SubmissionsError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "import_source_exists"
    default_detail = "An import source with this name already exists."


class UnknownImportSource(SubmissionsError):
    default_code = "unknown_import_source"
    default_detail = "import_source must be the ID of an existing import source."


class ImportSourceKindMismatch(SubmissionsError):
    default_code = "import_source_kind_mismatch"
    default_detail = "The file type does not match the import source."


class ProcessingStarted(SubmissionsError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "processing_started"
    default_detail = "Processing has started; the mapping of this submission is fixed."


class InspectionNotReady(SubmissionsError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "inspection_not_ready"
    default_detail = "The file's header has not been read yet."


class InspectionFailed(SubmissionsError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "inspection_failed"
    default_detail = "The file's header could not be read."


class InvalidMappingRequest(SubmissionsError):
    default_code = "invalid_mapping_request"
    default_detail = (
        "Send columns as a list of {column, field} pairs, not_supplied as a list of fields, "
        "product_code_from_name as true or false, and sheet_names as a list or null."
    )


class InvalidSheetSelection(SubmissionsError):
    default_code = "invalid_sheet_selection"
    default_detail = (
        "Choose worksheets that exist and share the same usable header; a CSV file has none."
    )


class MappingRefused(SubmissionsError):
    """A refused column mapping. The code names the reason; the message names only
    Standard Format fields and positions, never a column name or cell value."""

    default_code = "mapping_refused"
    default_detail = "The column mapping is not valid."

    def __init__(self, reason, message):
        super().__init__(message)
        self.default_code = reason if reason.startswith("mapping_") else f"mapping_{reason}"


class PreviewNotReady(SubmissionsError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "preview_not_ready"
    default_detail = "The preview has not finished successfully."


class PreviewOutdated(SubmissionsError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "preview_outdated"
    default_detail = "Confirm the latest preview of this submission."


class MappingDigestMismatch(SubmissionsError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "mapping_digest_mismatch"
    default_detail = "mapping_digest does not match the mapping being confirmed or processed."


class PreviewUnreadable(SubmissionsError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "preview_unreadable"
    default_detail = "The preview rows could not be interpreted; check the mapping and profile."


class CustomerIdLooksLikePhone(SubmissionsError):
    default_code = "customer_id_looks_like_phone"
    default_detail = (
        "The column chosen for customer_id holds phone numbers. A phone number cannot be "
        "a customer ID; declare customer_id not supplied or choose another column."
    )


class InvalidConfirmation(SubmissionsError):
    default_code = "invalid_confirmation"
    default_detail = (
        "Send preview_id, mapping_digest, heading_row, unit_price_is_selling_price, "
        "return_convention, currency, timezone and date_order."
    )


class HeadingRowUnsupported(SubmissionsError):
    default_code = "heading_row_unsupported"
    default_detail = "The column headings must be in row 1."


class UnitPriceNotConfirmed(SubmissionsError):
    default_code = "unit_price_not_confirmed"
    default_detail = "Confirm that the unit_price column is the selling price of one unit."


class InvalidReturnConvention(SubmissionsError):
    default_code = "invalid_return_convention"
    default_detail = (
        "return_convention must be NEGATIVE_QUANTITY, INVOICE_PREFIX_C, NO_RETURNS, or "
        "STATUS_COLUMN with order_status mapped."
    )


class OrderIdPrefixC(SubmissionsError):
    default_code = "order_id_prefix_c"
    default_detail = (
        "Some order numbers start with C, which DataXAi reads as a cancellation. Declare the "
        "INVOICE_PREFIX_C return convention if that is what C means for this shop."
    )


class ProfileFactsMismatch(SubmissionsError):
    default_code = "profile_facts_mismatch"
    default_detail = "The currency, time zone or date order does not match the source's profile."


class MappingNotConfirmed(SubmissionsError):
    status_code = status.HTTP_409_CONFLICT
    default_code = "mapping_not_confirmed"
    default_detail = "The Seller has not confirmed a column mapping for this submission."


class MappingNotExpected(SubmissionsError):
    default_code = "mapping_not_expected"
    default_detail = "This submission has no import source, so it takes no mapping_digest."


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
