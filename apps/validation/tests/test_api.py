"""validation-api-v1 on SQLite: roles, states, start rules, results and privacy."""

import json
import uuid
from dataclasses import replace
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from etl.tests.test_validation_handoff import CLEAN
from submissions.tests.factories import make_execution, make_submission, make_user
from validation import jobs, registries, tasks, views
from validation.models import ValidationRequest, ValidationRun
from validation.tests import factories

from .row_cases import aligned, sale
from .test_row_stage import synthetic

pytestmark = pytest.mark.django_db(transaction=True)

SECRET_CUSTOMER = "private-customer-77"


@pytest.fixture(autouse=True)
def poll_mode(settings, monkeypatch):
    settings.SUBMISSIONS_DISPATCH = "db_poll"
    monkeypatch.setattr(jobs.dataset, "gx_unavailable", lambda: None)


@pytest.fixture
def manager():
    return make_user("manager", User.Role.DATA_ENGINEER)


@pytest.fixture
def admin():
    return make_user("admin", User.Role.ADMIN)


@pytest.fixture
def seller():
    return make_user("seller")


def imported(seller, manager, ingestion, **overrides):
    submission = make_submission(seller, **overrides)
    make_execution(submission, manager, ingestion=ingestion)
    return submission


@pytest.fixture
def sealed(seller, manager):
    return imported(seller, manager, factories.sealed_import())


def call(user, method, submission_id, suffix="", **params):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user)
    path = f"/api/submissions/{submission_id}/validation/{suffix}"
    return getattr(client, method)(path, params, format="json")


def code_of(response):
    return response.json()["error"]["code"]


# --- Roles ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "role, start, read, rows",
    [
        (User.Role.BUSINESS_ANALYST, 403, 403, 403),
        (User.Role.ADMIN, 403, 200, 403),
        (User.Role.DATA_ENGINEER, 202, 200, 409),
        (None, 401, 401, 401),
    ],
)
def test_each_role_gets_exactly_its_access(sealed, role, start, read, rows):
    user = None if role is None else make_user("someone", role)
    client = APIClient()
    if user is not None:
        client.force_authenticate(user)
    assert client.get("/api/validations/").status_code == read
    assert call(user, "get", sealed.pk).status_code == read
    assert call(user, "get", sealed.pk, "findings/").status_code == rows
    assert call(user, "post", sealed.pk).status_code == start
    assert ValidationRequest.objects.count() == (1 if start == 202 else 0)


def test_an_inactive_manager_is_refused(sealed):
    user = make_user("former", User.Role.DATA_ENGINEER, active=False)
    assert call(user, "post", sealed.pk).status_code == 403


@pytest.mark.parametrize("value", ["not-a-uuid", str(uuid.uuid4())])
def test_an_unknown_submission_is_not_found(manager, value):
    for method, suffix in (("get", ""), ("post", ""), ("get", "findings/")):
        response = call(manager, method, value, suffix)
        assert response.status_code == 404 and code_of(response) == "not_found"


# --- Starting ---------------------------------------------------------------------------


def test_an_import_without_a_sealed_receipt_cannot_be_validated(seller, manager):
    unprocessed = make_submission(seller)
    opened = imported(seller, manager, factories.ingestion())
    for submission in (unprocessed, opened):
        assert call(manager, "get", submission.pk).json()["state"] == "NOT_REQUESTED"
        response = call(manager, "post", submission.pk)
        assert response.status_code == 409 and code_of(response) == "receipt_not_ready"
    assert not ValidationRequest.objects.exists()


def test_starting_twice_keeps_one_request(manager, sealed):
    first = call(manager, "post", sealed.pk)
    assert first["Location"] == f"/api/submissions/{sealed.pk}/validation/"
    body = first.json()
    assert (body["state"], body["requested_by"], body["report"]) == ("QUEUED", "manager", None)
    again = call(manager, "post", sealed.pk)
    assert again.status_code == 200 and again.json()["state"] == "QUEUED"
    assert ValidationRequest.objects.count() == 1


def test_a_failed_validation_can_be_started_again(manager, sealed, monkeypatch):
    call(manager, "post", sealed.pk)
    monkeypatch.setattr(jobs.dataset, "gx_unavailable", lambda: "GX_UNAVAILABLE")
    assert jobs.run_request(jobs.next_queued()) == "FAILED"
    failed = call(manager, "get", sealed.pk).json()
    assert failed["failure"] == {
        "code": "validation_unavailable",
        "message": jobs.FAILURES["validation_unavailable"],
    }
    assert not ValidationRun.objects.exists()
    again = call(manager, "post", sealed.pk)
    assert again.status_code == 202 and again.json()["failure"] is None
    assert ValidationRequest.objects.count() == 2


@pytest.mark.parametrize("broken", [False, True])
def test_celery_mode_sends_the_job_after_commit(manager, sealed, settings, monkeypatch, broken):
    settings.SUBMISSIONS_DISPATCH = "celery"
    sent = []

    def send(**kwargs):
        if broken:
            raise ConnectionError("redis unavailable")
        sent.append(kwargs)

    monkeypatch.setattr(tasks.process_request, "apply_async", send)
    assert call(manager, "post", sealed.pk).status_code == 202
    request = ValidationRequest.objects.get()
    assert request.state == "QUEUED"
    assert sent == ([] if broken else [{"args": [str(request.pk)], "retry": False}])


# --- Results ----------------------------------------------------------------------------


@pytest.fixture
def validated(seller, manager, monkeypatch):
    """A real engine run over two rows: one clean sale, one unreadable price."""
    pk = synthetic(monkeypatch)
    records = factories.StagingRecord.objects.filter(batch__ingestion_id=pk).order_by("pk")
    batch = aligned([CLEAN, sale(unit_price="Rs. 1,250", external_customer_id=SECRET_CUSTOMER)])
    batch.source = replace(batch.source, source_name="synthetic.csv")
    batch.ids = [record.pk for record in records]
    monkeypatch.setattr("validation.row_stage.read_batch", lambda proof, number: batch)
    # The synthetic receipt must agree with the rows: one SAFE, one UNRESOLVED.
    factories.IngestionCompletionProof.objects.filter(pk=pk).update(
        safe_rows=batch.safe_count, unresolved_rows=2 - batch.safe_count
    )
    submission = imported(seller, manager, factories.StagingIngestion.objects.get(pk=pk))
    assert call(manager, "post", submission.pk).status_code == 202
    assert jobs.run_request(jobs.next_queued()) == "SUCCEEDED"
    return submission


def test_the_manager_reads_the_counts_and_the_flagged_row(manager, validated):
    body = call(manager, "get", validated.pk).json()
    run = ValidationRun.objects.get()
    assert body["state"] == "SUCCEEDED" and body["failure"] is None
    report = body["report"]
    assert report["run_id"] == str(run.pk)
    assert report["rules_version"] == registries.DEFAULT_RULES_VERSION
    assert report["summary"] == run.summary
    assert report["summary"]["checks"]["VALUE_UNREADABLE"]["flagged"] == 1
    assert len(report["summary"]["dataset_checks"]) == 8
    assert "pinned_inputs" not in report

    page = call(manager, "get", validated.pk, "findings/").json()
    assert page["count"] == 1
    row = page["results"][0]
    assert (row["batch_number"], row["position"], row["check"], row["field"]) == (
        0,
        1,
        "VALUE_UNREADABLE",
        "unit_price",
    )
    assert row["value"] == "Rs. 1,250" and row["value_hidden"] is False and row["reason"]


def test_findings_can_be_filtered_by_check(manager, validated):
    for check, count in (("VALUE_UNREADABLE", 1), ("DATE_UNRESOLVED", 0)):
        page = call(manager, "get", validated.pk, "findings/", check=check).json()
        assert page["count"] == count
    for bad in ("nope", "POSSIBLE_DUPLICATE"):
        assert call(manager, "get", validated.pk, "findings/", check=bad).status_code == 400


def test_the_admin_sees_counts_but_no_value(admin, validated):
    text = json.dumps(call(admin, "get", validated.pk).json())
    assert '"flagged": 1' in text
    assert "1,250" not in text and SECRET_CUSTOMER not in text


def test_the_list_shows_sealed_imports_with_their_state(admin, seller, manager, validated):
    make_submission(seller, original_filename="unprocessed.csv")
    waiting = imported(seller, manager, factories.sealed_import(), original_filename="other.csv")
    client = APIClient()
    client.force_authenticate(admin)
    page = client.get("/api/validations/").json()
    assert {item["submission_id"]: item["state"] for item in page["results"]} == {
        str(validated.pk): "SUCCEEDED",
        str(waiting.pk): "NOT_REQUESTED",
    }
    assert all(item["rows"] == 2 for item in page["results"])


def test_a_completed_result_is_reused_and_a_retired_one_is_not(manager, validated, monkeypatch):
    assert call(manager, "post", validated.pk).status_code == 200
    monkeypatch.setattr(registries, "ACTIVE_RULES", frozenset())
    shown = call(manager, "get", validated.pk)
    assert shown.status_code == 409 and code_of(shown) == "validation_report_outdated"
    assert call(manager, "post", validated.pk).status_code == 202


def test_a_damaged_result_is_never_shown(manager, validated):
    ValidationRun.objects.update(row_count=99)
    response = call(manager, "get", validated.pk)
    assert response.status_code == 409 and code_of(response) == "validation_report_unavailable"


@pytest.mark.parametrize(
    "field, cell, expected",
    [
        ("external_customer_id", {"type": "str", "value": SECRET_CUSTOMER}, (None, True)),
        ("quantity", {"type": "int", "value": "-3"}, ("-3", False)),
        ("quantity", {"type": "float", "bits": "4004000000000000"}, ("2.5", False)),
        ("invoice_no", {"type": "none"}, (None, False)),
        ("invoice_no", {"type": "na"}, (None, False)),
        ("description", {"type": "str", "value": "x" * 300}, ("x" * 200 + "\u2026", False)),
        (
            "description",
            {"ser_v1_json": '{"type":"str","value":"a\\u0000b"}'},
            ("a\u2400b", False),
        ),
        ("unit_price", None, (None, False)),
    ],
)
def test_values_are_shown_as_text_and_customers_are_hidden(field, cell, expected):
    shown = views.display_value(field, cell)
    assert (shown["value"], shown["value_hidden"]) == expected


def test_a_silent_worker_is_reported_as_stale(manager, sealed, settings):
    call(manager, "post", sealed.pk)
    jobs.claim(jobs.next_queued())
    assert call(manager, "get", sealed.pk).json()["stale"] is False
    old = timezone.now() - timedelta(seconds=settings.SUBMISSIONS_STALE_AFTER_SECONDS + 5)
    ValidationRequest.objects.update(heartbeat_at=old)
    assert call(manager, "get", sealed.pk).json()["stale"] is True
