"""validation-api-v1 on PostgreSQL: a real sealed import, from the click to the results.

The disposable database is shared by this module, so every count is per import.
"""

import threading
from uuid import uuid4

import pytest
from django.db import IntegrityError, connection, transaction
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import User
from etl.models import StagingIngestion
from etl.tests.test_row_conversion_postgres import activated as activated
from etl.tests.test_row_conversion_postgres import version as version
from etl.tests.test_source_snapshots import store as store
from etl.tests.test_staging_constraints import staging_postgres as staging_postgres
from etl.tests.test_staging_persistence import application_postgres as application_postgres
from submissions.tests.factories import make_execution, make_submission, make_user
from validation import jobs
from validation.models import ValidationRequest
from validation.tests.test_runs_postgres import supported as supported

from .row_cases import sale
from .row_imports import seal

ROWS = [
    sale(invoice_no="INV-1"),
    sale(invoice_no="INV-2", unit_price="Rs. 1,250"),
    sale(invoice_no="INV-3", unit_price="-5"),
    sale(invoice_no="INV-1"),
    sale(invoice_no="INV-4", external_customer_id=None),
]


@pytest.fixture
def ready(store, tmp_path, supported, settings):
    settings.SUBMISSIONS_DISPATCH = "db_poll"
    assert connection.vendor == "postgresql"
    pk = seal(tmp_path, supported, ROWS, size=2)
    manager = make_user(f"manager-{uuid4().hex[:8]}", User.Role.DATA_ENGINEER)
    submission = make_submission(make_user(f"seller-{uuid4().hex[:8]}"))
    make_execution(submission, manager, ingestion=StagingIngestion.objects.get(pk=pk))
    return submission, manager


def requests_of(submission):
    return ValidationRequest.objects.filter(ingestion_id=submission.execution.ingestion_id)


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_a_real_import_is_validated_and_read_back(ready):
    submission, manager = ready
    path = f"/api/submissions/{submission.pk}/validation/"
    client = client_for(manager)
    assert client.post(path).status_code == 202
    assert jobs.run_request(requests_of(submission).get().pk) == "SUCCEEDED"

    summary = client.get(path).json()["report"]["summary"]
    assert summary["rows"] == 5 and summary["held_rows"] == 2
    assert summary["checks"]["VALUE_UNREADABLE"]["flagged"] == 1
    assert summary["checks"]["UNIT_PRICE_NEGATIVE"]["flagged"] == 1
    assert summary["duplicates"]["candidates"] == 1
    assert summary["uses"]["customer_value"]["excluded"] == 1

    found = client.get(path + "findings/").json()["results"]
    # A batch of two rows, so INV-2 is batch 0 row 1 and INV-3 is batch 1 row 0.
    assert [(f["batch_number"], f["position"], f["check"], f["value"]) for f in found][0] == (
        0,
        1,
        "VALUE_UNREADABLE",
        "Rs. 1,250",
    )
    assert (found[1]["batch_number"], found[1]["position"]) == (1, 0)
    assert found[1]["check"] == "UNIT_PRICE_NEGATIVE" and found[1]["value"].startswith("-5")
    listed = {
        i["submission_id"]: i["state"] for i in client.get("/api/validations/").json()["results"]
    }
    assert listed[str(submission.pk)] == "SUCCEEDED"


def test_simultaneous_clicks_create_one_request(ready):
    submission, manager = ready
    barrier = threading.Barrier(4)
    statuses, errors = [], []

    def click():
        try:
            barrier.wait(timeout=10)
            path = f"/api/submissions/{submission.pk}/validation/"
            statuses.append(client_for(manager).post(path).status_code)
        except Exception as exc:
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=click) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not errors
    assert sorted(statuses) == [200, 200, 200, 202]
    assert requests_of(submission).count() == 1


def test_the_database_refuses_impossible_states(ready):
    submission, manager = ready
    base = {
        "ingestion_id": submission.execution.ingestion_id,
        "requested_by": manager,
        "queued_at": timezone.now(),
    }
    bad = [
        {"state": "SUCCEEDED", "finished_at": timezone.now()},  # no run
        {"state": "FAILED", "finished_at": timezone.now()},  # no reason
        {"state": "RUNNING"},  # no worker
        {"state": "QUEUED", "failure_code": "internal_error"},
    ]
    for fields in bad:
        with pytest.raises(IntegrityError), transaction.atomic():
            ValidationRequest.objects.create(**base, **fields)
    assert not requests_of(submission).exists()
