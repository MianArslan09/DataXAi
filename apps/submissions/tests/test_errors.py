"""Gate B1: exact error codes and messages for the new endpoints (api-10a-v1 §10)."""

import pytest
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from rest_framework import exceptions
from rest_framework.views import APIView

from submissions import exceptions as errors
from submissions.exceptions import submissions_exception_handler

CASES = [
    (errors.UnsupportedFileType, 400, "unsupported_file_type"),
    (errors.EmptyFile, 400, "empty_file"),
    (errors.UnsupportedProfile, 400, "unsupported_profile"),
    (errors.InvalidIdempotencyKey, 400, "invalid_idempotency_key"),
    (errors.InvalidXlsx, 400, "invalid_xlsx"),
    (errors.XlsxLimitsExceeded, 400, "xlsx_limits_exceeded"),
    (errors.FileTooLarge, 413, "file_too_large"),
    (errors.IdempotencyKeyReused, 409, "idempotency_key_reused"),
    (errors.ReceiptNotReady, 409, "receipt_not_ready"),
    (errors.UploadsNotConfigured, 503, "uploads_not_configured"),
]


def _handle(exc):
    return submissions_exception_handler(exc, {"view": APIView()})


@pytest.mark.parametrize("error_class, status, code", CASES, ids=[c[2] for c in CASES])
def test_each_error_has_its_exact_status_code_and_plain_message(error_class, status, code):
    response = _handle(error_class())
    assert response.status_code == status
    assert response.data == {"error": {"code": code, "message": str(error_class.default_detail)}}


@pytest.mark.parametrize(
    "exc, status, code",
    [
        (Http404("No Submission matches the given query."), 404, "not_found"),
        (exceptions.NotFound(), 404, "not_found"),
        (DjangoPermissionDenied(), 403, "permission_denied"),
        (exceptions.PermissionDenied("Your role does not have access."), 403, "permission_denied"),
        (exceptions.NotAuthenticated(), 401, "not_authenticated"),
        (exceptions.MethodNotAllowed("PUT"), 405, "method_not_allowed"),
        (exceptions.UnsupportedMediaType("text/plain"), 415, "unsupported_media_type"),
        (exceptions.ParseError(), 400, "parse_error"),
    ],
)
def test_framework_errors_get_exact_codes(exc, status, code):
    response = _handle(exc)
    assert response.status_code == status
    assert response.data["error"]["code"] == code
    assert not response.data["error"]["message"].startswith("detail:")


def test_not_found_does_not_echo_the_query():
    response = _handle(Http404("No Submission matches the given query."))
    assert "Submission" not in response.data["error"]["message"]


def test_field_validation_errors_keep_the_field_name():
    response = _handle(exceptions.ValidationError({"file": ["No file was submitted."]}))
    assert response.status_code == 400
    assert response.data["error"] == {"code": "invalid", "message": "file: No file was submitted."}


def test_unexpected_exceptions_still_fall_through_to_django():
    assert _handle(KeyError("boom")) is None
