"""Stored hand-off v1 on real sealed imports and JSONB scalar preservation."""

import json
from decimal import Decimal
from uuid import uuid4

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from etl.models import StagingRecord
from etl.pipeline_runs import run_staged_batch
from etl.serialization import encode_source_batch
from etl.tests.test_row_conversion_postgres import activated as activated
from etl.tests.test_row_conversion_postgres import source
from etl.tests.test_row_conversion_postgres import version as version
from etl.tests.test_source_snapshots import store as store
from etl.tests.test_staging_constraints import staging_postgres as staging_postgres
from etl.tests.test_staging_persistence import application_postgres as application_postgres
from etl.tests.test_validation_handoff import CLEAN, E6
from etl.tests.test_validation_handoff_postgres import stored_state
from etl.transforms import TARGET_COLUMNS
from validation import runs
from validation.codes import CheckCode, CheckStatus
from validation.handoff import Batch, read_batch, sealed_proof
from validation.models import FieldFinding, RowCheckResult
from validation.tests.test_runs_postgres import REGISTERED_PK, etl_writes
from validation.tests.test_runs_postgres import supported as supported

from .row_imports import seal


@pytest.mark.parametrize("kind", ["CSV", "EXCEL"])
def test_t5_t17_bound_attempt_by_position_without_writes(store, tmp_path, supported, kind):
    pk = seal(tmp_path, supported, [CLEAN, E6, CLEAN], kind=kind)
    run_staged_batch(
        ingestion_id=pk,
        batch_number=0,
        attempt_key=uuid4(),
        profile=REGISTERED_PK,
        transformation_version=supported,
        claim_ttl_seconds=60,
    )
    claim = runs.start_run(pk)
    before = stored_state(pk)
    with CaptureQueriesContext(connection) as queries:
        proof = sealed_proof(claim.run)
        batch = read_batch(proof, 0)
        assert read_batch(proof, 1).safe_count == 1
    assert etl_writes(queries) == []
    assert stored_state(pk) == before
    assert batch.evidence[1].date_issue == "INVALID_CALENDAR_DATE"
    assert batch.typed["unit_price"][1] == Decimal("-1250")
    assert batch.ids == list(
        StagingRecord.objects.filter(batch__ingestion_id=pk, batch__batch_number=0)
        .order_by("row_position")
        .values_list("pk", flat=True)
    )


def test_tagged_cells_round_trip_through_postgres_jsonb(store, tmp_path, supported):
    pk = seal(tmp_path, supported, [CLEAN])
    claim = runs.start_run(pk)
    batch = read_batch(sealed_proof(claim.run), 0)
    raw = source([[None, 17, "اردو\x00", Decimal("2.00"), r"\u0000", 1.5, "17", "  "]])
    cells = Batch(raw, {}, {}, batch.ids, [], 0)
    expected = encode_source_batch(raw)["records"][0]["values"]
    with runs.run_write(claim.run.pk, claim.claim_token):
        parent = RowCheckResult.objects.create(
            run=claim.run,
            staged_record_id=batch.ids[0],
            batch_number=0,
            position=0,
            source_name=batch.source.source_name,
            check_code=CheckCode.VALUE_UNREADABLE,
            status=CheckStatus.FLAGGED,
        )
        for name in TARGET_COLUMNS:
            FieldFinding.objects.create(
                result=parent,
                run=claim.run,
                staged_record_id=batch.ids[0],
                check_code=parent.check_code,
                field=name,
                fault_type="type_error",
                input_value=cells.input_value(0, name),
            )
    saved = list(parent.field_findings.order_by("pk").values_list("input_value", flat=True))
    saved[2] = json.loads(saved[2]["ser_v1_json"])
    assert saved == expected
    assert saved[1] != saved[6] and saved[2] != saved[4]
