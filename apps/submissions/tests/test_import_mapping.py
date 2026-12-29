"""Import mapping S1.2: import sources, header inspection, preview, confirmation,
the Manager's approval and the worker scope (docs/import-mapping-contract.md Â§10).

SQLite. The inspection and preview jobs run the real read-only ETL services on
real files. All shop layouts, names, codes and phone numbers here are invented.
"""

import logging
import uuid
from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from etl.column_mapping import ColumnMapping, ColumnMappingError
from etl.ingestion_completion import CsvScope, ExcelScope
from etl.tests.test_source_snapshots import store as store
from submissions import jobs, mapping, sweep, tasks, worker
from submissions.models import Execution, ImportSource, MappingVersion, Submission, SubmissionJob
from submissions.processing import MAPPED_PROFILES, PROFILES
from submissions.tests.factories import make_user
from validation import registries

pytestmark = pytest.mark.django_db

PHONE = "0300-0000017"  # invented; must never appear in a log, error or preview
HEADER = ["Bill No", "Date", "Item Code", "Item", "Qty", "Rate", "Amount", "Phone"]
LINES = [
    ["B-1001", "04/03/2025 14:05", "00123", "Lawn 3-Piece", "2", "1250", "2500", PHONE],
    ["B-1002", "05/03/2025 10:30", "00456", "Khaddar Shawl", "-1", "2400.50", "-2400.50", PHONE],
    ["B-1003", "06/03/2025 18:45", "00789", "Cotton Kurta", "3", "990", "2970", PHONE],
]
COLUMNS = [
    {"column": "Bill No", "field": "order_id"},
    {"column": "Date", "field": "order_datetime"},
    {"column": "Item Code", "field": "product_code"},
    {"column": "Item", "field": "product_name"},
    {"column": "Qty", "field": "quantity"},
    {"column": "Rate", "field": "unit_price"},
]
DRAFT = {"columns": COLUMNS, "not_supplied": ["customer_id"]}


def csv_bytes(header=HEADER, lines=LINES):
    return ("\n".join(",".join(row) for row in [header, *lines]) + "\n").encode()


@pytest.fixture
def root(tmp_path, settings, store):
    folder = tmp_path / "uploads"
    folder.mkdir()
    settings.SUBMISSIONS_UPLOAD_ROOT = str(folder)
    return folder


@pytest.fixture
def seller():
    return make_user("seller_a")


@pytest.fixture
def manager():
    return make_user("manager", User.Role.DATA_ENGINEER)


@pytest.fixture
def admin():
    return make_user("admin", User.Role.ADMIN)


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def code(response):
    return response.json()["error"]["code"]


def make_source(user, name="Invented Shop", kind="CSV", channel="POS"):
    body = {"name": name, "source_kind": kind, "sales_channel": channel}
    response = client_for(user).post("/api/import-sources/", body, format="json")
    assert response.status_code == 201, response.content
    return response.json()


def upload(user, source_id, content=None, name="march.csv", **fields):
    data = {"file": SimpleUploadedFile(name, content or csv_bytes()), **fields}
    if source_id is not None:
        data["import_source"] = source_id
    return client_for(user).post("/api/submissions/", data, format="multipart")


def inspected(user, source_id, **kwargs):
    response = upload(user, source_id, **kwargs)
    assert response.status_code == 201, response.content
    submission = Submission.objects.get(pk=response.json()["id"])
    assert jobs.run_job(mapping.inspection_of(submission).pk) == "SUCCEEDED"
    return submission


def previewed(user, submission, draft=DRAFT):
    response = client_for(user).post(
        f"/api/submissions/{submission.pk}/preview/", draft, format="json"
    )
    assert response.status_code == 202, response.content
    assert jobs.run_job(uuid.UUID(response.json()["id"])) == "SUCCEEDED"
    return client_for(user).get(f"/api/submissions/{submission.pk}/preview/").json()


def confirmation(preview, **changes):
    body = {
        "preview_id": preview["id"],
        "mapping_digest": preview["mapping_digest"],
        "heading_row": 1,
        "unit_price_is_selling_price": True,
        "return_convention": "NEGATIVE_QUANTITY",
        "currency": "PKR",
        "timezone": "Asia/Karachi",
        "date_order": "DMY",
    }
    body.update(changes)
    return body


def confirm(user, submission, preview, **changes):
    return client_for(user).post(
        f"/api/submissions/{submission.pk}/mapping/",
        confirmation(preview, **changes),
        format="json",
    )


def confirmed(seller, source=None):
    source = source or make_source(seller)
    submission = inspected(seller, source["id"])
    preview = previewed(seller, submission)
    response = confirm(seller, submission, preview)
    assert response.status_code == 200, response.content
    submission.refresh_from_db()
    return submission, response.json()


def start(user, submission, **body):
    return client_for(user).post(
        f"/api/submissions/{submission.pk}/execution/", body, format="json"
    )


# --- Profile and registries -----------------------------------------------------------


def test_pk_retail_is_registered_with_the_same_date_profile_everywhere():
    profile = PROFILES["pk-retail"]
    entry = registries.SOURCE_PROFILES[("pk-retail", 1)]
    assert entry.date_profile == {
        "name": profile.name,
        "date_order": profile.date_order,
        "timezone": profile.timezone,
        "provenance": profile.provenance,
    }
    assert (profile.date_order, profile.timezone) == ("DMY", "Asia/Karachi")
    assert MAPPED_PROFILES["pk-retail"].currency == "PKR"
    assert "pk-presentation" not in MAPPED_PROFILES


# --- Suggestions and phone checks -------------------------------------------------------


def test_suggestions_use_known_labels_and_never_guess_a_price_from_amount():
    assert mapping.suggest(HEADER) == {
        "order_id": 1,
        "order_datetime": 2,
        "product_code": 3,
        "product_name": 4,
        "quantity": 5,
        "unit_price": 6,
    }
    for label in ("Amount", "Total", "Value", "Cost", "Line Total", "Total Amount"):
        assert "unit_price" not in mapping.suggest([label])
    # Two candidates for one field: no suggestion.
    assert "unit_price" not in mapping.suggest(["Price", "Rate"])
    assert mapping.suggest(["Customer ID"]) == {"customer_id": 1}
    assert mapping.suggest(["Customer Phone", "Mobile No"]) == {}
    assert mapping.suggest([None, 5, "  QTY. "]) == {"quantity": 3}


@pytest.mark.parametrize(
    ("value", "phone"),
    [
        ("0300-0000017", True),
        ("+92 300 0000017", True),
        ("923000000017", True),
        ("0092-300-0000017", True),
        ("CUST-001", False),
        ("1001", False),
        (None, False),
    ],
)
def test_phone_numbers_are_recognised(value, phone):
    assert mapping.looks_like_phone_value(value) is phone


# --- Import sources ---------------------------------------------------------------------


def test_a_seller_creates_an_import_source_and_everyone_reads_it(seller, manager, admin):
    body = make_source(seller, "  Invented   Shop ")
    assert body["name"] == "Invented Shop"
    assert body["profile"] == "pk-retail" and body["source_kind"] == "CSV"
    assert body["latest_version"] is None
    for user in (seller, manager, admin):
        listed = client_for(user).get("/api/import-sources/").json()["results"]
        assert [item["id"] for item in listed] == [body["id"]]
        detail = client_for(user).get(f"/api/import-sources/{body['id']}/")
        assert detail.status_code == 200
    assert client_for(seller).get(f"/api/import-sources/{uuid.uuid4()}/").status_code == 404
    assert client_for(seller).get("/api/import-sources/nope/").status_code == 404


def test_only_the_seller_creates_import_sources(manager, admin):
    for user in (manager, admin):
        response = client_for(user).post(
            "/api/import-sources/",
            {"name": "X", "source_kind": "CSV", "sales_channel": "POS"},
            format="json",
        )
        assert response.status_code == 403


def test_import_source_names_are_unique_ignoring_case(seller):
    make_source(seller, "Invented Shop")
    response = client_for(seller).post(
        "/api/import-sources/",
        {"name": "invented shop", "source_kind": "CSV", "sales_channel": "POS"},
        format="json",
    )
    assert response.status_code == 409 and code(response) == "import_source_exists"


@pytest.mark.parametrize(
    "body",
    [
        {"name": None},
        {"name": ""},
        {"name": "x" * 101},
        {"name": "A\x00B"},
        {"name": 5},
        {"source_kind": "JSON"},
        {"profile": "pk-presentation"},
        {"extra": 1},
        # The channel is required and is never guessed.
        {"sales_channel": None},
        {"sales_channel": ""},
        {"sales_channel": "pos"},
        {"sales_channel": ["POS"]},
    ],
)
def test_an_invalid_import_source_is_refused(seller, body):
    valid = {"name": "Shop", "source_kind": "CSV", "sales_channel": "POS"}
    # None removes the key, so a missing key is covered too.
    body = {key: value for key, value in {**valid, **body}.items() if value is not None}
    response = client_for(seller).post("/api/import-sources/", body, format="json")
    assert response.status_code == 400 and code(response) == "invalid_import_source"


@pytest.mark.parametrize("channel", ["POS", "WHATSAPP", "INSTAGRAM", "OTHER"])
def test_the_sales_channel_follows_the_import(root, seller, manager, channel):
    source = make_source(seller, channel=channel)
    assert source["sales_channel"] == channel
    submission, body = confirmed(seller, source)
    assert body["source"]["sales_channel"] == channel
    detail = client_for(manager).get(f"/api/submissions/{submission.pk}/").json()
    assert detail["import_source"] == {
        "id": source["id"],
        "name": "Invented Shop",
        "sales_channel": channel,
    }


def test_a_source_saved_before_the_channel_reads_as_not_stated(seller):
    ImportSource.objects.create(
        name="Older layout", source_kind="CSV", profile="pk-retail", created_by=seller
    )
    listed = client_for(seller).get("/api/import-sources/").json()["results"]
    assert [item["sales_channel"] for item in listed] == [None]
    with pytest.raises(IntegrityError), transaction.atomic():
        ImportSource.objects.update(sales_channel="FAX")


# --- Upload and inspection --------------------------------------------------------------


def test_an_upload_for_a_source_queues_one_inspection(root, seller, settings):
    settings.SUBMISSIONS_DISPATCH = "db_poll"
    source = make_source(seller)
    response = upload(seller, source["id"])
    assert response.status_code == 201
    body = response.json()
    assert body["import_source"]["id"] == source["id"]
    assert body["profile"] == "pk-retail"
    assert body["mapping_state"] == "NEEDS_MAPPING" and body["mapping"] is None
    job = SubmissionJob.objects.get(submission_id=body["id"])
    assert (job.kind, job.state, job.dispatch_mode) == ("INSPECTION", "QUEUED", "db_poll")


def test_an_upload_without_a_source_is_unchanged(root, seller):
    response = upload(seller, None)
    body = response.json()
    assert response.status_code == 201
    assert body["profile"] == "pk-presentation" and body["mapping_state"] == "NOT_NEEDED"
    assert not SubmissionJob.objects.exists()
    assert client_for(seller).get(f"/api/submissions/{body['id']}/inspection/").status_code == 404


@pytest.mark.parametrize(
    ("source_value", "fields", "expected"),
    [
        ("missing", {}, "unknown_import_source"),
        ("not-a-uuid", {}, "unknown_import_source"),
        ("excel", {}, "import_source_kind_mismatch"),
        ("csv", {"profile": "pk-presentation"}, "unsupported_profile"),
    ],
)
def test_an_upload_with_a_bad_source_is_refused(root, seller, source_value, fields, expected):
    sources = {
        "csv": make_source(seller)["id"],
        "excel": make_source(seller, "Book Shop", "EXCEL")["id"],
        "missing": str(uuid.uuid4()),
        "not-a-uuid": "not-a-uuid",
    }
    response = upload(seller, sources[source_value], **fields)
    assert response.status_code == 400 and code(response) == expected
    assert not Submission.objects.exists() and not SubmissionJob.objects.exists()


def test_the_inspection_shows_the_header_and_suggestions(root, seller, manager):
    submission = inspected(seller, make_source(seller)["id"])
    for user in (seller, manager):
        body = client_for(user).get(f"/api/submissions/{submission.pk}/inspection/").json()
        assert body["state"] == "SUCCEEDED" and body["failure"] is None
        (sheet,) = body["result"]["sheets"]
        assert sheet["name"] is None and sheet["columns"] == HEADER and sheet["usable"]
        assert sheet["suggestions"]["unit_price"] == 6
        assert "customer_id" not in sheet["suggestions"]
        assert sheet["matches_latest_version"] is False
    other = make_user("seller_b")
    assert client_for(other).get(f"/api/submissions/{submission.pk}/inspection/").status_code == 404


def test_an_inspection_of_a_changed_file_fails_without_the_cell_values(root, seller, caplog):
    response = upload(seller, make_source(seller)["id"])
    submission = Submission.objects.get(pk=response.json()["id"])
    (root / submission.storage_path).write_bytes(csv_bytes(lines=LINES[:1]))
    with caplog.at_level(logging.DEBUG):
        assert jobs.run_job(mapping.inspection_of(submission).pk) == "FAILED"
    body = client_for(seller).get(f"/api/submissions/{submission.pk}/inspection/").json()
    assert body["failure"]["code"] == "upload_changed" and body["result"] is None
    assert PHONE not in caplog.text


def test_a_job_runs_only_once(root, seller):
    response = upload(seller, make_source(seller)["id"])
    job = SubmissionJob.objects.get(submission_id=response.json()["id"])
    assert jobs.run_job(job.pk) == "SUCCEEDED"
    assert jobs.run_job(job.pk) is None
    job.refresh_from_db()
    assert job.attempt_count == 1


# --- Preview ------------------------------------------------------------------------------


def test_a_preview_reads_the_first_rows_through_the_draft(root, seller, manager, caplog):
    submission = inspected(seller, make_source(seller)["id"])
    with caplog.at_level(logging.DEBUG):
        body = previewed(seller, submission)
    assert body["kind"] == "PREVIEW" and body["state"] == "SUCCEEDED"
    assert len(body["mapping_digest"]) == 64
    result = body["result"]
    assert (result["safe_rows"], result["unresolved_rows"], result["row_count"]) == (3, 0, 3)
    assert result["customer_id_phone_like"] is False and result["rows_removed"] is False
    first = result["rows"][0]
    assert first["values"]["unit_price"] == "1250" and "customer_id" not in first["values"]
    assert first["interpreted"]["order_datetime"] == "2025-03-04T09:05:00Z"
    # The unmapped Amount and Phone columns are never read into the preview.
    assert PHONE not in str(body) and "2500" not in str(result["rows"])
    assert PHONE not in caplog.text
    assert client_for(manager).get(f"/api/submissions/{submission.pk}/preview/").status_code == 200


def test_only_the_submitting_seller_requests_a_preview(root, seller, manager, admin):
    submission = inspected(seller, make_source(seller)["id"])
    url = f"/api/submissions/{submission.pk}/preview/"
    for user in (manager, admin):
        assert client_for(user).post(url, DRAFT, format="json").status_code == 403
    other = make_user("seller_b")
    assert client_for(other).post(url, DRAFT, format="json").status_code == 404


def test_a_preview_waits_for_the_inspection(root, seller):
    response = upload(seller, make_source(seller)["id"])
    url = f"/api/submissions/{response.json()['id']}/preview/"
    response = client_for(seller).post(url, DRAFT, format="json")
    assert response.status_code == 409 and code(response) == "inspection_not_ready"


@pytest.mark.parametrize(
    ("draft", "expected"),
    [
        ({"not_supplied": []}, "invalid_mapping_request"),
        ({"columns": "Bill No"}, "invalid_mapping_request"),
        ({"columns": [{"column": "Bill No"}]}, "invalid_mapping_request"),
        ({**DRAFT, "extra": True}, "invalid_mapping_request"),
        ({**DRAFT, "sheet_names": ["Sheet1"]}, "invalid_sheet_selection"),
        ({**DRAFT, "columns": COLUMNS[:-1]}, "mapping_field_required"),
        ({**DRAFT, "not_supplied": []}, "mapping_declaration_missing"),
        (
            {**DRAFT, "columns": [*COLUMNS, {"column": "Total", "field": "discount"}]},
            "mapping_column_not_in_header",
        ),
        (
            {**DRAFT, "columns": [*COLUMNS, {"column": "Qty", "field": "discount"}]},
            "mapping_column_reused",
        ),
        (
            {"columns": [*COLUMNS, {"column": "Phone", "field": "customer_id"}]},
            "customer_id_looks_like_phone",
        ),
    ],
)
def test_a_bad_draft_is_refused_without_shop_column_names(root, seller, draft, expected):
    submission = inspected(seller, make_source(seller)["id"])
    response = client_for(seller).post(
        f"/api/submissions/{submission.pk}/preview/", draft, format="json"
    )
    assert response.status_code == 400 and code(response) == expected
    message = response.json()["error"]["message"]
    assert not any(name in message for name in ("Bill No", "Item Code", "Total", "Phone"))
    assert not SubmissionJob.objects.filter(kind="PREVIEW").exists()


def test_phone_numbers_in_the_customer_column_block_confirmation(root, seller):
    header = [*HEADER[:-1], "Customer"]
    submission = inspected(seller, make_source(seller)["id"], content=csv_bytes(header=header))
    draft = {"columns": [*COLUMNS, {"column": "Customer", "field": "customer_id"}]}
    preview = previewed(seller, submission, draft)
    assert preview["result"]["customer_id_phone_like"] is True
    response = confirm(seller, submission, preview)
    assert response.status_code == 400 and code(response) == "customer_id_looks_like_phone"


def test_customer_ids_are_never_stored_in_a_preview_or_sent(root, seller, manager):
    header = [*HEADER[:-1], "Customer"]
    lines = [[*line[:-1], f"CUST-77{n}"] for n, line in enumerate(LINES)]
    content = csv_bytes(header, lines)
    submission = inspected(seller, make_source(seller)["id"], content=content)
    draft = {"columns": [*COLUMNS, {"column": "Customer", "field": "customer_id"}]}
    preview = previewed(seller, submission, draft)
    assert preview["result"]["safe_rows"] == 3 and "CUST-77" not in str(preview)
    # The Seller still sees which column holds the customer.
    assert preview["mapping"]["fields"]["customer_id"] == "Customer"
    job = SubmissionJob.objects.get(pk=preview["id"])
    assert "CUST-77" not in str(job.result)
    # A preview saved before this rule still holds the IDs; they are not sent.
    job.result["rows"][0]["values"]["customer_id"] = "CUST-770"
    SubmissionJob.objects.filter(pk=job.pk).update(result=job.result)
    for user in (seller, manager):
        body = client_for(user).get(f"/api/submissions/{submission.pk}/preview/").json()
        assert body["result"]["rows"][0]["values"]["order_id"] == "B-1001"
        assert "CUST-77" not in str(body)
    assert confirm(seller, submission, preview).status_code == 200


def test_an_excel_preview_uses_the_selected_sheet(root, seller):
    import io

    import openpyxl

    book = openpyxl.Workbook()
    book.active.title = "Notes"
    book.active.append(["Invented notes"])
    sheet = book.create_sheet("March")
    for row in [HEADER, *LINES]:
        sheet.append(row)
    data = io.BytesIO()
    book.save(data)
    source = make_source(seller, "Book Shop", "EXCEL")
    submission = inspected(seller, source["id"], content=data.getvalue(), name="march.xlsx")
    url = f"/api/submissions/{submission.pk}/preview/"
    # The two sheets have different headers, so both cannot be selected.
    response = client_for(seller).post(url, DRAFT, format="json")
    assert response.status_code == 400 and code(response) == "invalid_sheet_selection"
    preview = previewed(seller, submission, {**DRAFT, "sheet_names": ["March"]})
    assert preview["sheet_names"] == ["March"] and preview["result"]["safe_rows"] == 3
    assert confirm(seller, submission, preview).status_code == 200
    submission.refresh_from_db()
    assert submission.selected_sheets == ["March"]


# --- Confirmation -------------------------------------------------------------------------


def test_the_seller_confirms_the_previewed_mapping(root, seller, manager):
    submission, body = confirmed(seller)
    assert body["version"] == 1 and body["header"] == HEADER
    assert body["fields"]["unit_price"] == "Rate"
    assert body["not_supplied"] == ["customer_id"]
    assert (body["currency"], body["timezone"], body["date_order"]) == (
        "PKR",
        "Asia/Karachi",
        "DMY",
    )
    version = MappingVersion.objects.get()
    assert submission.mapping_version == version
    assert ColumnMapping.from_content(version.content, version=1).digest == version.digest
    detail = client_for(manager).get(f"/api/submissions/{submission.pk}/").json()
    assert detail["mapping_state"] == "CONFIRMED"
    assert detail["mapping"]["digest"] == version.digest
    assert client_for(manager).get(f"/api/submissions/{submission.pk}/mapping/").status_code == 200


def test_only_the_submitting_seller_confirms(root, seller, manager, admin):
    source = make_source(seller)
    submission = inspected(seller, source["id"])
    preview = previewed(seller, submission)
    for user in (manager, admin):
        assert confirm(user, submission, preview).status_code == 403
    assert confirm(make_user("seller_b"), submission, preview).status_code == 404
    assert not MappingVersion.objects.exists()


@pytest.mark.parametrize(
    ("changes", "status", "expected"),
    [
        ({"heading_row": 2}, 400, "heading_row_unsupported"),
        ({"unit_price_is_selling_price": False}, 400, "unit_price_not_confirmed"),
        ({"return_convention": "SOMETIMES"}, 400, "invalid_return_convention"),
        ({"return_convention": "STATUS_COLUMN"}, 400, "invalid_return_convention"),
        ({"currency": "USD"}, 400, "profile_facts_mismatch"),
        ({"timezone": "UTC"}, 400, "profile_facts_mismatch"),
        ({"date_order": "MDY"}, 400, "profile_facts_mismatch"),
        ({"mapping_digest": "0" * 64}, 409, "mapping_digest_mismatch"),
        ({"preview_id": str(uuid.uuid4())}, 409, "preview_outdated"),
        ({"heading_row": "1"}, 400, "invalid_confirmation"),
        ({"unit_price_is_selling_price": "yes"}, 400, "invalid_confirmation"),
    ],
)
def test_a_confirmation_needs_every_fact(root, seller, changes, status, expected):
    submission = inspected(seller, make_source(seller)["id"])
    preview = previewed(seller, submission)
    response = confirm(seller, submission, preview, **changes)
    assert response.status_code == status and code(response) == expected
    assert not MappingVersion.objects.exists()


def test_only_the_latest_preview_can_be_confirmed(root, seller):
    submission = inspected(seller, make_source(seller)["id"])
    old = previewed(seller, submission)
    previewed(seller, submission, {**DRAFT, "product_code_from_name": False})
    response = confirm(seller, submission, old)
    assert response.status_code == 409 and code(response) == "preview_outdated"


def test_a_preview_that_has_not_finished_cannot_be_confirmed(root, seller):
    submission = inspected(seller, make_source(seller)["id"])
    response = client_for(seller).post(
        f"/api/submissions/{submission.pk}/preview/", DRAFT, format="json"
    )
    preview = response.json()
    response = confirm(seller, submission, preview)
    assert response.status_code == 409 and code(response) == "preview_not_ready"


def test_versions_are_reused_for_the_same_mapping_and_added_for_a_change(root, seller):
    source = make_source(seller)
    first, body = confirmed(seller, source)
    second, again = confirmed(seller, source)
    assert again["id"] == body["id"] and again["version"] == 1
    third = inspected(seller, source["id"])
    preview = previewed(seller, third)
    changed = confirm(seller, third, preview, return_convention="NO_RETURNS")
    assert changed.status_code == 200 and changed.json()["version"] == 2
    assert MappingVersion.objects.count() == 2
    # The source reports its latest version, and the next upload's header matches it.
    listed = client_for(seller).get(f"/api/import-sources/{source['id']}/").json()
    assert listed["latest_version"]["version"] == 2
    fourth = inspected(seller, source["id"])
    body = client_for(seller).get(f"/api/submissions/{fourth.pk}/inspection/").json()
    assert body["result"]["sheets"][0]["matches_latest_version"] is True


def test_a_confirmed_version_is_never_changed(root, seller):
    confirmed(seller)
    version = MappingVersion.objects.get()
    version.currency = "USD"
    with pytest.raises(ValueError):
        version.save()


def test_a_submission_without_a_source_takes_no_mapping(root, seller):
    response = upload(seller, None)
    url = f"/api/submissions/{response.json()['id']}/"
    response = client_for(seller).post(url + "preview/", DRAFT, format="json")
    assert response.status_code == 400 and code(response) == "mapping_not_expected"
    assert client_for(seller).get(url + "mapping/").status_code == 404


# --- The Manager's approval -----------------------------------------------------------------


def test_the_manager_starts_processing_with_the_confirmed_digest(root, seller, manager):
    submission, body = confirmed(seller)
    # Starting without the digest, or with another one, is refused.
    response = start(manager, submission)
    assert response.status_code == 409 and code(response) == "mapping_digest_mismatch"
    response = start(manager, submission, mapping_digest="0" * 64)
    assert response.status_code == 409 and code(response) == "mapping_digest_mismatch"
    response = start(manager, submission, mapping_digest=body["digest"])
    assert response.status_code == 202, response.content
    execution = Execution.objects.get()
    assert execution.mapping_version_id == uuid.UUID(body["id"])
    assert execution.profile == "pk-retail"
    # Sample rows are kept only until processing starts; counts and the digest stay.
    preview = SubmissionJob.objects.get(kind="PREVIEW")
    assert preview.result["rows"] == [] and preview.result["rows_removed"] is True
    assert preview.result["safe_rows"] == 3 and len(preview.mapping_digest) == 64
    # A repeated start returns the existing execution.
    assert start(manager, submission).status_code == 200
    # The mapping is now fixed.
    assert (
        code(
            client_for(seller).post(
                f"/api/submissions/{submission.pk}/preview/", DRAFT, format="json"
            )
        )
        == "processing_started"
    )


def test_an_unconfirmed_sourced_submission_cannot_start(root, seller, manager):
    submission = inspected(seller, make_source(seller)["id"])
    response = start(manager, submission)
    assert response.status_code == 409 and code(response) == "mapping_not_confirmed"
    assert not Execution.objects.exists()


def test_a_canonical_submission_starts_as_before_and_refuses_a_digest(root, seller, manager):
    submission = Submission.objects.get(pk=upload(seller, None).json()["id"])
    response = start(manager, submission, mapping_digest="0" * 64)
    assert response.status_code == 400 and code(response) == "mapping_not_expected"
    assert start(manager, submission).status_code == 202
    assert Execution.objects.get().mapping_version is None


def test_a_preview_finishing_after_the_start_loses_its_rows(root, seller, manager):
    submission, body = confirmed(seller)
    response = client_for(seller).post(
        f"/api/submissions/{submission.pk}/preview/", DRAFT, format="json"
    )
    late = uuid.UUID(response.json()["id"])
    assert start(manager, submission, mapping_digest=body["digest"]).status_code == 202
    assert jobs.run_job(late) == "SUCCEEDED"
    assert SubmissionJob.objects.get(pk=late).result["rows"] == []


# --- Worker scope and failure codes ------------------------------------------------------------


def test_the_worker_reads_a_mapped_file_through_its_version(root, seller, manager):
    submission, body = confirmed(seller)
    start(manager, submission, mapping_digest=body["digest"])
    execution = Execution.objects.select_related("mapping_version").get()
    scope = worker._scope(execution, submission)
    assert type(scope) is CsvScope
    assert scope.mapping.digest == body["digest"] and scope.mapping.version == 1


def test_the_worker_keeps_the_canonical_scope_for_unmapped_files(root, seller, manager):
    submission = Submission.objects.get(pk=upload(seller, None).json()["id"])
    start(manager, submission)
    scope = worker._scope(Execution.objects.get(), submission)
    assert scope == CsvScope(filename=submission.source_reference, batch_size=50_000)
    assert scope.mapping is None


def test_a_mapped_excel_scope_carries_the_selected_sheets(root, seller, manager):
    submission, body = confirmed(seller)
    Submission.objects.filter(pk=submission.pk).update(source_kind="EXCEL", selected_sheets=["M"])
    submission.refresh_from_db()
    start(manager, submission, mapping_digest=body["digest"])
    scope = worker._scope(Execution.objects.select_related("mapping_version").get(), submission)
    assert type(scope) is ExcelScope and scope.sheet_names == ("M",)
    assert scope.mapping.digest == body["digest"]


def test_a_mapping_refusal_has_its_own_failure_code(root, seller, manager):
    submission, body = confirmed(seller)
    start(manager, submission, mapping_digest=body["digest"])
    execution = Execution.objects.get()
    error = ColumnMappingError("header_changed", "The file's header does not match.")
    assert worker.classify(error, execution) == "mapping_mismatch"
    assert jobs.classify_job(error) == "mapping_mismatch"


# --- Sweep and dispatch --------------------------------------------------------------------------


def _job(submission, user, **values):
    return SubmissionJob.objects.create(
        submission=submission,
        kind="INSPECTION",
        requested_by=user,
        dispatch_mode="db_poll",
        **values,
    )


def test_the_sweep_fails_a_stuck_job_and_returns_old_queued_jobs(root, seller, settings):
    settings.SUBMISSIONS_JOB_TIMEOUT_SECONDS = 600
    response = upload(seller, make_source(seller)["id"])
    stuck = SubmissionJob.objects.get(submission_id=response.json()["id"])
    long_ago = timezone.now() - timedelta(hours=1)
    SubmissionJob.objects.filter(pk=stuck.pk).update(
        state="RUNNING", worker_token=uuid.uuid4(), started_at=long_ago
    )
    second = Submission.objects.get(pk=upload(seller, None, name="b.csv").json()["id"])
    queued = _job(second, seller)
    SubmissionJob.objects.filter(pk=queued.pk).update(requested_at=long_ago)

    result = sweep.sweep()

    stuck.refresh_from_db()
    assert stuck.state == "FAILED" and stuck.failure_code == "worker_lost"
    assert result.failed_jobs == [stuck.pk] and result.queued_jobs == [queued.pk]


def test_a_recent_running_job_is_left_alone(root, seller):
    response = upload(seller, make_source(seller)["id"])
    job = SubmissionJob.objects.get(submission_id=response.json()["id"])
    jobs.claim_job(job.pk)
    assert sweep.sweep().failed_jobs == []


def test_celery_dispatches_the_inspection_after_commit(
    root, seller, settings, monkeypatch, django_capture_on_commit_callbacks
):
    settings.SUBMISSIONS_DISPATCH = "celery"
    sent = []
    monkeypatch.setattr(tasks.process_job, "apply_async", lambda args, retry: sent.append(args[0]))
    source = make_source(seller)
    with django_capture_on_commit_callbacks(execute=True):
        response = upload(seller, source["id"])
    job = SubmissionJob.objects.get(submission_id=response.json()["id"])
    assert sent == [str(job.pk)] and job.dispatch_mode == "celery"


def test_a_broker_failure_is_left_to_the_sweep(settings, monkeypatch):
    settings.SUBMISSIONS_DISPATCH = "celery"

    def refuse(**kwargs):
        raise ConnectionError("broker down")

    monkeypatch.setattr(tasks.process_job, "apply_async", refuse)
    assert tasks.dispatch_job(uuid.uuid4()) is False


def test_the_poller_runs_a_queued_job_before_an_execution(root, seller, manager, settings):
    settings.SUBMISSIONS_DISPATCH = "db_poll"
    submission, body = confirmed(seller)
    start(manager, submission, mapping_digest=body["digest"])
    pending = Submission.objects.get(
        pk=upload(seller, make_source(seller, "Second")["id"]).json()["id"]
    )
    call_command("run_submission_worker", "--once")
    assert mapping.inspection_of(pending).state == "SUCCEEDED"
    assert Execution.objects.get().state == "QUEUED"


# --- Order numbers starting with C ---------------------------------------------------------------


def _orders(count, c_at=()):
    lines = []
    for i in range(count):
        order = ("C-%d" if i in c_at else "B-%d") % (1000 + i)
        lines.append([order, "04/03/2025 14:05", "00123", "Lawn", "1", "100", "100", PHONE])
    return csv_bytes(lines=lines)


def test_a_c_order_in_the_preview_needs_the_c_convention(root, seller):
    submission = inspected(seller, make_source(seller)["id"], content=_orders(3, c_at={1}))
    preview = previewed(seller, submission)
    assert preview["result"]["order_id_prefix_c_rows"] == 1
    for convention in ("NEGATIVE_QUANTITY", "NO_RETURNS"):
        response = confirm(seller, submission, preview, return_convention=convention)
        assert response.status_code == 400 and code(response) == "order_id_prefix_c"
    assert (
        confirm(seller, submission, preview, return_convention="INVOICE_PREFIX_C").status_code
        == 200
    )


def test_the_worker_finds_a_c_order_beyond_the_preview(root, seller, manager):
    source = make_source(seller)
    submission = inspected(seller, source["id"], content=_orders(30, c_at={27}))
    preview = previewed(seller, submission)
    assert preview["result"]["order_id_prefix_c_rows"] == 0
    assert confirm(seller, submission, preview).status_code == 200
    submission.refresh_from_db()
    start(manager, submission, mapping_digest=submission.mapping_version.digest)
    execution = Execution.objects.select_related("mapping_version", "submission").get()
    path = root / submission.storage_path
    with pytest.raises(worker.ExecutionFailure) as failure:
        worker._check_order_numbers(execution, submission, path)
    assert failure.value.code == "order_id_prefix_c"


def test_the_c_convention_and_canonical_files_skip_the_order_check(root, seller, manager):
    submission = inspected(seller, make_source(seller)["id"], content=_orders(3, c_at={2}))
    preview = previewed(seller, submission)
    assert (
        confirm(seller, submission, preview, return_convention="INVOICE_PREFIX_C").status_code
        == 200
    )
    submission.refresh_from_db()
    start(manager, submission, mapping_digest=submission.mapping_version.digest)
    execution = Execution.objects.select_related("mapping_version").get()
    worker._check_order_numbers(execution, submission, root / submission.storage_path)
    canonical = Submission.objects.get(pk=upload(seller, None, name="c.csv").json()["id"])
    start(manager, canonical)
    other = Execution.objects.select_related("mapping_version").get(submission=canonical)
    worker._check_order_numbers(other, canonical, root / canonical.storage_path)
