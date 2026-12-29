"""Gate B2: S1 upload, S2 list and S3 detail (api-10a-v1 §2, §5, §6, §7.2, §9)."""

import hashlib
import os
import re
import uuid
from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from submissions import services
from submissions.models import Submission
from submissions.tests.factories import make_execution, make_proof, make_submission, make_user
from submissions.tests.xlsx import xlsx_bytes

pytestmark = pytest.mark.django_db

URL = "/api/submissions/"
CSV = b"InvoiceNo,Quantity\n536365,6\n536366,-1\n"
UTC_Z = re.compile(r"\A\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z\Z")


@pytest.fixture
def root(tmp_path, settings):
    folder = tmp_path / "uploads"
    folder.mkdir()
    settings.SUBMISSIONS_UPLOAD_ROOT = str(folder)
    return folder


@pytest.fixture
def seller():
    return make_user("seller_a")


@pytest.fixture
def other_seller():
    return make_user("seller_b")


@pytest.fixture
def manager():
    return make_user("manager", User.Role.DATA_ENGINEER)


@pytest.fixture
def admin():
    return make_user("admin", User.Role.ADMIN)


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user)
    return client


def upload(client, content=CSV, name="pk_presentation_retail.csv", key=None, **fields):
    data = {"file": SimpleUploadedFile(name, content), **fields}
    headers = {} if key is None else {"HTTP_IDEMPOTENCY_KEY": str(key)}
    return client.post(URL, data, format="multipart", **headers)


def error_code(response):
    return response.json()["error"]["code"]


def leftovers(root):
    """Every file under the upload root (temporary and stored), as relative paths."""
    return sorted(
        os.path.relpath(os.path.join(folder, name), root).replace("\\", "/")
        for folder, _, names in os.walk(root)
        for name in names
    )


# --- S1 upload ---------------------------------------------------------------


def test_a_seller_uploads_a_csv(root, seller):
    response = upload(client_for(seller))

    assert response.status_code == 201
    body = response.json()
    submission = Submission.objects.get()
    assert response["Location"] == f"/api/submissions/{submission.pk}/"
    assert body == {
        "id": str(submission.pk),
        "original_filename": "pk_presentation_retail.csv",
        "source_reference": "pk_presentation_retail.csv",
        "source_kind": "CSV",
        "profile": "pk-presentation",
        "size_bytes": len(CSV),
        "content_sha256": hashlib.sha256(CSV).hexdigest(),
        "submitted_by": {"id": seller.pk, "username": "seller_a", "role": "business_analyst"},
        "created_at": body["created_at"],
        "processing_state": "NOT_REQUESTED",
        "execution": None,
        # Import mapping S1.2 adds these; a canonical upload needs no mapping.
        "import_source": None,
        "mapping_state": "NOT_NEEDED",
        "mapping": None,
        "selected_sheets": None,
    }
    assert UTC_Z.match(body["created_at"])
    assert submission.storage_path == f"{submission.pk}/pk_presentation_retail.csv"
    assert (root / str(submission.pk) / "pk_presentation_retail.csv").read_bytes() == CSV
    assert leftovers(root) == [submission.storage_path]
    assert submission.client_request_id is None


def test_a_seller_uploads_an_xlsx_with_the_explicit_profile(root, seller):
    response = upload(client_for(seller), xlsx_bytes(), "Book1.XLSX", profile="pk-presentation")

    assert response.status_code == 201
    assert response.json()["source_kind"] == "EXCEL"
    assert response.json()["source_reference"] == "Book1.xlsx"
    assert response.json()["original_filename"] == "Book1.XLSX"


def test_an_unsafe_file_name_is_stored_under_a_safe_name(root, seller):
    response = upload(client_for(seller), name="sales report (May)!.CSV")

    assert response.status_code == 201
    assert response.json()["original_filename"] == "sales report (May)!.CSV"
    assert response.json()["source_reference"] == "sales report _May__.csv"


@pytest.mark.parametrize("role", [User.Role.DATA_ENGINEER, User.Role.ADMIN])
def test_only_the_seller_may_upload(root, role):
    response = upload(client_for(make_user("someone", role)))

    assert response.status_code == 403
    assert error_code(response) == "permission_denied"
    assert Submission.objects.count() == 0
    assert leftovers(root) == []


def test_an_anonymous_upload_is_refused(root):
    response = upload(client_for())

    assert response.status_code == 401
    assert error_code(response) == "not_authenticated"


def test_an_inactive_seller_is_refused(root):
    response = upload(client_for(make_user("gone", active=False)))

    assert response.status_code in (401, 403)
    assert Submission.objects.count() == 0


@pytest.mark.parametrize(
    ("content", "name", "fields", "status", "code"),
    [
        (CSV, "sales.txt", {}, 400, "unsupported_file_type"),
        (CSV, "sales.xls", {}, 400, "unsupported_file_type"),
        (b"", "sales.csv", {}, 400, "empty_file"),
        (CSV, "sales.csv", {"profile": "uci-retail"}, 400, "unsupported_profile"),
        (b"not a zip", "sales.xlsx", {}, 400, "invalid_xlsx"),
        (xlsx_bytes(extra={"xl/vbaProject.bin": b"m"}), "m.xlsx", {}, 400, "invalid_xlsx"),
        (
            xlsx_bytes(extra={"xl/sharedStrings.xml": b" " * 2_000_000}),
            "bomb.xlsx",
            {},
            400,
            "xlsx_limits_exceeded",
        ),
    ],
)
def test_refused_files_leave_nothing_behind(root, seller, content, name, fields, status, code):
    response = upload(client_for(seller), content, name, **fields)

    assert response.status_code == status
    assert error_code(response) == code
    assert Submission.objects.count() == 0
    assert leftovers(root) == []


def test_a_file_in_another_field_is_refused(root, seller):
    data = {"document": SimpleUploadedFile("sales.csv", CSV)}
    response = client_for(seller).post(URL, data, format="multipart")

    assert response.status_code == 400
    assert error_code(response) == "invalid"
    assert leftovers(root) == []


def test_two_files_are_refused(root, seller):
    files = [SimpleUploadedFile("a.csv", CSV), SimpleUploadedFile("b.csv", CSV)]
    response = client_for(seller).post(URL, {"file": files}, format="multipart")

    assert response.status_code == 400
    assert error_code(response) == "invalid"
    assert leftovers(root) == []


def test_a_request_without_a_file_is_refused(root, seller):
    response = client_for(seller).post(URL, {"profile": "pk-presentation"}, format="multipart")

    assert response.status_code == 400
    assert error_code(response) == "invalid"


def test_a_json_body_is_refused(root, seller):
    response = client_for(seller).post(URL, {"file": "x"}, format="json")

    assert response.status_code == 415
    assert error_code(response) == "unsupported_media_type"


def test_a_too_large_request_is_refused_from_its_content_length(root, seller, settings):
    settings.SUBMISSIONS_MAX_UPLOAD_BYTES = 1
    response = upload(client_for(seller), b"x" * 70_000)

    assert response.status_code == 413
    assert error_code(response) == "file_too_large"
    assert leftovers(root) == []


def test_a_too_large_file_is_refused_while_streaming(root, seller, settings):
    settings.SUBMISSIONS_MAX_UPLOAD_BYTES = len(CSV) - 1
    response = upload(client_for(seller))

    assert response.status_code == 413
    assert error_code(response) == "file_too_large"
    assert leftovers(root) == []


def test_a_file_of_exactly_the_limit_is_accepted(root, seller, settings):
    settings.SUBMISSIONS_MAX_UPLOAD_BYTES = len(CSV)

    assert upload(client_for(seller)).status_code == 201


@pytest.mark.parametrize(
    "value", ["", "upload-1", "1234", "{3f9c2b1e-5a7d-4c8e-9a51-1d2f0e6b7a90}"]
)
def test_an_invalid_idempotency_key_is_refused(root, seller, value):
    response = upload(client_for(seller), key=value)

    assert response.status_code == 400
    assert error_code(response) == "invalid_idempotency_key"
    assert leftovers(root) == []


def test_uploads_are_refused_when_no_upload_folder_is_set(seller, settings):
    settings.SUBMISSIONS_UPLOAD_ROOT = ""
    response = upload(client_for(seller))

    assert response.status_code == 503
    assert error_code(response) == "uploads_not_configured"


def test_uploads_are_refused_when_the_upload_folder_is_missing(seller, settings, tmp_path):
    settings.SUBMISSIONS_UPLOAD_ROOT = str(tmp_path / "missing")
    response = upload(client_for(seller))

    assert response.status_code == 503
    assert error_code(response) == "uploads_not_configured"


# --- Idempotency -------------------------------------------------------------


def test_a_repeated_key_with_the_same_file_returns_the_original(root, seller):
    key = uuid.uuid4()
    client = client_for(seller)
    first = upload(client, key=key)
    again = upload(client, key=str(key).upper())

    assert first.status_code == 201
    assert again.status_code == 200
    assert again.json() == first.json()
    assert Submission.objects.count() == 1
    assert Submission.objects.get().client_request_id == key
    assert leftovers(root) == [Submission.objects.get().storage_path]


def test_a_repeated_key_with_a_different_file_is_a_conflict(root, seller):
    key = uuid.uuid4()
    client = client_for(seller)
    upload(client, key=key)
    response = upload(client, CSV + b"536367,1\n", key=key)

    assert response.status_code == 409
    assert error_code(response) == "idempotency_key_reused"
    assert Submission.objects.count() == 1
    assert len(leftovers(root)) == 1


def test_the_same_key_from_two_sellers_makes_two_submissions(root, seller, other_seller):
    key = uuid.uuid4()

    assert upload(client_for(seller), key=key).status_code == 201
    assert upload(client_for(other_seller), key=key).status_code == 201
    assert Submission.objects.count() == 2


@pytest.mark.parametrize(("extra", "status"), [(b"", 200), (b"536367,1\n", 409)])
def test_a_request_that_loses_the_key_race_cleans_up(root, seller, monkeypatch, extra, status):
    key = uuid.uuid4()
    client = client_for(seller)
    original = upload(client, key=key).json()
    real_repeat = services._repeat
    calls = []

    def first_lookup_misses(*args):
        # Simulates the other request committing between this request's lookup and insert.
        calls.append(args)
        return None if len(calls) == 1 else real_repeat(*args)

    monkeypatch.setattr(services, "_repeat", first_lookup_misses)
    response = upload(client, CSV + extra, key=key)

    assert len(calls) == 2
    assert response.status_code == status
    if status == 200:
        assert response.json()["id"] == original["id"]
    else:
        assert error_code(response) == "idempotency_key_reused"
    assert Submission.objects.count() == 1
    assert leftovers(root) == [Submission.objects.get().storage_path]
    assert sorted(p.name for p in root.iterdir() if p.name != ".incoming") == [original["id"]]


def test_a_failed_move_leaves_no_row_and_no_file(root, seller, monkeypatch):
    def broken_replace(source, target):
        raise OSError("disk failure")

    monkeypatch.setattr(services, "_move_into_place", broken_replace)
    with pytest.raises(OSError):
        upload(client_for(seller))

    assert Submission.objects.count() == 0
    assert leftovers(root) == []
    assert [p.name for p in root.iterdir()] == [".incoming"]


def test_a_failure_after_the_move_removes_the_stored_file(root, seller, monkeypatch):
    real_replace = os.replace

    def replace_then_fail(source, target):
        real_replace(source, target)
        raise OSError("failure after the move")

    monkeypatch.setattr(services, "_move_into_place", replace_then_fail)
    with pytest.raises(OSError):
        upload(client_for(seller))

    assert Submission.objects.count() == 0
    assert leftovers(root) == []
    assert [p.name for p in root.iterdir()] == [".incoming"]


# --- S2 list -----------------------------------------------------------------


def _aged(submission, minutes_ago):
    Submission.objects.filter(pk=submission.pk).update(
        created_at=timezone.now() - timedelta(minutes=minutes_ago)
    )
    return submission


def test_a_seller_lists_only_their_own_submissions_newest_first(seller, other_seller):
    old = _aged(make_submission(seller), 10)
    new = _aged(make_submission(seller), 1)
    _aged(make_submission(other_seller), 5)

    body = client_for(seller).get(URL).json()

    assert set(body) == {"count", "next", "previous", "results"}
    assert body["count"] == 2
    assert [item["id"] for item in body["results"]] == [str(new.pk), str(old.pk)]
    assert all("storage_path" not in item for item in body["results"])


@pytest.mark.parametrize("role", [User.Role.DATA_ENGINEER, User.Role.ADMIN])
def test_the_manager_and_admin_list_every_submission(seller, other_seller, role):
    make_submission(seller)
    make_submission(other_seller)

    body = client_for(make_user("reader", role)).get(URL).json()

    assert body["count"] == 2


def test_the_list_is_paginated(seller):
    for minutes in range(3):
        _aged(make_submission(seller), minutes)

    body = client_for(seller).get(URL, {"page_size": 2}).json()

    assert body["count"] == 3
    assert len(body["results"]) == 2
    assert body["next"] is not None


def test_an_anonymous_list_is_refused():
    response = client_for().get(URL)

    assert response.status_code == 401
    assert error_code(response) == "not_authenticated"


@pytest.fixture
def one_of_each_state(seller, manager):
    def submission_with(state=None, sealed=False, **execution_fields):
        submission = make_submission(seller)
        if state is not None:
            execution = make_execution(submission, manager, state=state, **execution_fields)
            if sealed:
                make_proof(execution.ingestion)
        return submission

    now = timezone.now()
    finished = {"finished_at": now}
    failure = {
        "finished_at": now,
        "failure_code": "worker_lost",
        "failure_category": "TRANSIENT",
        "failure_retryable": True,
    }
    running = {"worker_token": uuid.uuid4(), "started_at": now, "heartbeat_at": now}
    return {
        "not_requested": submission_with(),
        "queued": submission_with("QUEUED"),
        "running": submission_with("RUNNING", **running),
        "succeeded": submission_with("SUCCEEDED", sealed=True, **finished),
        "succeeded_without_proof": submission_with("SUCCEEDED", **finished),
        "interrupted_but_sealed": submission_with("INTERRUPTED", sealed=True, **failure),
        "failed": submission_with("FAILED", **failure),
        "interrupted": submission_with("INTERRUPTED", **failure),
    }


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("NOT_REQUESTED", {"not_requested"}),
        ("QUEUED", {"queued"}),
        ("RUNNING", {"running"}),
        ("SUCCEEDED", {"succeeded", "interrupted_but_sealed"}),
        ("FAILED", {"failed", "succeeded_without_proof"}),
        ("INTERRUPTED", {"interrupted"}),
    ],
)
def test_the_list_filters_by_effective_state(seller, one_of_each_state, value, expected):
    body = client_for(seller).get(URL, {"processing_state": value}).json()

    ids = {item["id"] for item in body["results"]}
    assert ids == {str(one_of_each_state[name].pk) for name in expected}
    assert {item["processing_state"] for item in body["results"]} == {value}


def test_an_unknown_state_filter_is_refused(seller):
    response = client_for(seller).get(URL, {"processing_state": "DONE"})

    assert response.status_code == 400
    assert error_code(response) == "invalid"


def test_the_list_uses_a_fixed_number_of_queries(seller, one_of_each_state):
    client = client_for(seller)

    with CaptureQueriesContext(connection) as queries:
        body = client.get(URL).json()

    assert body["count"] == len(one_of_each_state)
    assert len(queries) == 2  # one count, one page


# --- S3 detail ---------------------------------------------------------------


def test_a_seller_reads_their_own_submission(seller):
    submission = make_submission(seller)

    response = client_for(seller).get(f"{URL}{submission.pk}/")

    assert response.status_code == 200
    assert response.json()["id"] == str(submission.pk)


def test_another_sellers_submission_is_not_found(seller, other_seller):
    submission = make_submission(other_seller)

    response = client_for(seller).get(f"{URL}{submission.pk}/")

    assert response.status_code == 404
    assert error_code(response) == "not_found"


@pytest.mark.parametrize("role", [User.Role.DATA_ENGINEER, User.Role.ADMIN])
def test_the_manager_and_admin_read_any_submission(seller, role):
    submission = make_submission(seller)

    response = client_for(make_user("reader", role)).get(f"{URL}{submission.pk}/")

    assert response.status_code == 200


@pytest.mark.parametrize(
    "value", ["not-a-uuid", str(uuid.uuid4()), "3F9C2B1E5A7D4C8E9A511D2F0E6B7A90"]
)
def test_unknown_or_malformed_ids_are_not_found(seller, value):
    response = client_for(seller).get(f"{URL}{value}/")

    assert response.status_code == 404
    assert error_code(response) == "not_found"


def test_a_sealed_execution_shows_as_succeeded_with_a_receipt(seller, one_of_each_state):
    submission = one_of_each_state["interrupted_but_sealed"]

    body = client_for(seller).get(f"{URL}{submission.pk}/").json()

    assert body["processing_state"] == "SUCCEEDED"
    assert body["execution"]["id"] == str(submission.execution.pk)
    assert body["execution"]["state"] == "SUCCEEDED"
    assert body["execution"]["receipt_available"] is True
    assert UTC_Z.match(body["execution"]["requested_at"])


def test_succeeded_without_a_sealed_proof_shows_as_failed(seller, one_of_each_state):
    submission = one_of_each_state["succeeded_without_proof"]

    body = client_for(seller).get(f"{URL}{submission.pk}/").json()

    assert body["processing_state"] == "FAILED"
    assert body["execution"]["state"] == "FAILED"
    assert body["execution"]["receipt_available"] is False


def test_reading_never_changes_the_stored_state(seller, one_of_each_state):
    submission = one_of_each_state["succeeded_without_proof"]

    client_for(seller).get(f"{URL}{submission.pk}/")
    client_for(seller).get(URL)

    submission.execution.refresh_from_db()
    assert submission.execution.state == "SUCCEEDED"


def test_a_queued_execution_is_shown_without_a_receipt(seller, one_of_each_state):
    submission = one_of_each_state["queued"]

    body = client_for(seller).get(f"{URL}{submission.pk}/").json()

    assert body["processing_state"] == "QUEUED"
    assert body["execution"]["receipt_available"] is False


# --- Upload limits (Security Gate 2) -------------------------------------------


def test_the_daily_upload_count_is_limited_per_user(root, seller, other_seller, settings):
    settings.SUBMISSIONS_DAILY_MAX_UPLOADS = 2
    key = uuid.uuid4()
    assert upload(client_for(seller), key=key).status_code == 201
    assert upload(client_for(seller)).status_code == 201
    stored = leftovers(root)

    refused = upload(client_for(seller))

    assert refused.status_code == 429
    assert error_code(refused) == "upload_limit_reached"
    assert leftovers(root) == stored
    # A network retry of an accepted upload still gets its original answer.
    assert upload(client_for(seller), key=key).status_code == 200
    assert upload(client_for(other_seller)).status_code == 201


def test_the_daily_upload_size_is_limited(root, seller, settings):
    settings.SUBMISSIONS_DAILY_MAX_BYTES = 2 * len(CSV)
    assert upload(client_for(seller)).status_code == 201
    assert upload(client_for(seller)).status_code == 201
    assert error_code(upload(client_for(seller))) == "upload_limit_reached"


def test_uploads_older_than_a_day_are_not_counted(root, seller, settings):
    settings.SUBMISSIONS_DAILY_MAX_UPLOADS = 1
    assert upload(client_for(seller)).status_code == 201
    Submission.objects.update(created_at=timezone.now() - timedelta(hours=25))
    assert upload(client_for(seller)).status_code == 201


def test_uploads_stop_before_the_disk_is_full(root, seller, settings):
    settings.SUBMISSIONS_MIN_FREE_BYTES = 2**62
    response = upload(client_for(seller))
    assert response.status_code == 507
    assert error_code(response) == "storage_full"
    assert leftovers(root) == []
