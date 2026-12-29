"""Import mapping S1.2 end to end on PostgreSQL: a Seller's confirmed mapping is
approved by the Manager and processed by the real worker and ETL services.

Runs against the project's UUID-named disposable PostgreSQL database, where the
submissions migrations, including 0002_import_mapping, are applied. All shop
layouts, names, codes and phone numbers here are invented.
"""

import json
import logging
import uuid

import pytest
from django.db import IntegrityError, transaction

from accounts.models import User
from etl.models import IngestionCompletionProof, StagingBatch, StagingRecord
from etl.tests.test_row_conversion_postgres import activated as activated
from etl.tests.test_row_conversion_postgres import version as version
from etl.tests.test_source_snapshots import store as store
from etl.tests.test_staging_constraints import staging_postgres as staging_postgres
from etl.tests.test_staging_persistence import application_postgres as application_postgres
from submissions import worker
from submissions.models import Execution, ImportSource, MappingVersion, Submission, SubmissionJob
from submissions.tests import test_import_mapping as api
from validation import jobs, runs
from validation.codes import RefusalCode
from validation.exceptions import ValidationRefused
from validation.tests.test_runs_postgres import supported as supported


@pytest.fixture
def root(tmp_path, settings, store):
    folder = tmp_path / "uploads"
    folder.mkdir()
    settings.SUBMISSIONS_UPLOAD_ROOT = str(folder)
    settings.SUBMISSIONS_DISPATCH = "db_poll"
    return folder


def user(role=User.Role.BUSINESS_ANALYST):
    name = f"u_{uuid.uuid4().hex[:12]}"
    return User.objects.create_user(username=name, password="x", role=role)


def test_a_confirmed_mapping_is_processed_with_file_parser_v2(root, supported, caplog):
    caplog.set_level(logging.DEBUG)
    seller, manager = user(), user(User.Role.DATA_ENGINEER)
    source = api.make_source(seller, f"Invented Shop {uuid.uuid4().hex[:8]}")
    submission, body = api.confirmed(seller, source)
    response = api.start(manager, submission, mapping_digest=body["digest"])
    assert response.status_code == 202, response.content
    execution = Execution.objects.get(submission=submission)
    # The test activates its own row-conversion version, which validation also reads.
    Execution.objects.filter(pk=execution.pk).update(transformation_version=supported)

    assert worker.run_execution(execution.pk) == "SUCCEEDED"

    execution.refresh_from_db()
    proof = IngestionCompletionProof.objects.get(pk=execution.ingestion_id)
    assert proof.sealed_at is not None
    recipe = proof.parser_recipe
    assert recipe["contract"] == "file-parser-v2"
    assert (recipe["mapping_digest"], recipe["mapping_version"]) == (body["digest"], 1)
    # S1.5: validation pins the convention declared with the mapping it read.
    declared = MappingVersion.objects.get(pk=execution.mapping_version_id).return_convention
    assert jobs.return_convention(execution.ingestion_id) == declared
    pinned = runs.resolve_inputs(execution.ingestion_id, return_convention=declared).as_dict()
    assert pinned["return_convention"] == declared
    with pytest.raises(ValidationRefused) as refusal:
        runs.resolve_inputs(execution.ingestion_id)
    assert refusal.value.code == RefusalCode.UNKNOWN_VERSION
    assert (proof.source_rows, proof.staged_rows) == (3, 3)
    assert proof.safe_rows == 3
    header = StagingBatch.objects.filter(ingestion_id=execution.ingestion_id).get().header
    text = json.dumps(
        [list(StagingRecord.objects.filter(batch__ingestion_id=execution.ingestion_id).values())],
        default=str,
    )
    # Unmapped Amount and Phone columns are not staged; the receipt reads as usual.
    assert api.PHONE not in text and "2970" not in text
    assert "Amount" not in json.dumps(header)
    assert api.PHONE not in caplog.text
    receipt = api.client_for(manager).get(f"/api/executions/{execution.pk}/receipt/")
    assert receipt.status_code == 200
    # The preview's sample rows were removed when processing started.
    preview = SubmissionJob.objects.get(submission=submission, kind="PREVIEW")
    assert preview.result["rows"] == [] and preview.result["safe_rows"] == 3


def test_a_canonical_file_is_still_processed_with_file_parser_v1(root, supported):
    seller, manager = user(), user(User.Role.DATA_ENGINEER)
    header = ["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price"]
    header += ["Customer ID", "Country"]
    line = ["000451", "00123", "Lawn", "2", "04/03/2025 14:05", "1250", "C-1", "Pakistan"]
    response = api.upload(seller, None, content=api.csv_bytes(header, [line]))
    submission = Submission.objects.get(pk=response.json()["id"])
    assert api.start(manager, submission).status_code == 202
    execution = Execution.objects.get(submission=submission)
    Execution.objects.filter(pk=execution.pk).update(transformation_version=supported)

    assert worker.run_execution(execution.pk) == "SUCCEEDED"

    proof = IngestionCompletionProof.objects.get(pk=execution.ingestion_id)
    assert proof.parser_recipe["contract"] == "file-parser-v1"
    assert "mapping_digest" not in proof.parser_recipe
    # A template file keeps the UCI convention.
    assert jobs.return_convention(execution.ingestion_id) is None
    pinned = runs.resolve_inputs(execution.ingestion_id).as_dict()
    assert pinned["return_convention"] == "INVOICE_PREFIX_C"


def test_postgres_enforces_the_mapping_rules(root):
    seller = user()
    name = f"Invented Shop {uuid.uuid4().hex[:8]}"
    ImportSource.objects.create(
        name=name, source_kind="CSV", profile="pk-retail", created_by=seller
    )
    with pytest.raises(IntegrityError), transaction.atomic():
        ImportSource.objects.create(
            name=name.upper(), source_kind="CSV", profile="pk-retail", created_by=seller
        )
    source = api.make_source(seller, f"Second {uuid.uuid4().hex[:8]}")
    submission, body = api.confirmed(seller, source)
    version = MappingVersion.objects.get(pk=body["id"])
    with pytest.raises(IntegrityError), transaction.atomic():
        MappingVersion.objects.filter(pk=version.pk).update(unit_price_confirmed=False)
    with pytest.raises(IntegrityError), transaction.atomic():
        MappingVersion.objects.filter(pk=version.pk).update(heading_row=2)
    with pytest.raises(IntegrityError), transaction.atomic():
        Submission.objects.filter(pk=submission.pk).update(import_source=None)
