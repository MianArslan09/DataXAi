"""Gate 5.5: the UCI check's PostgreSQL observations on small sealed imports (N1, T15a)."""

from types import SimpleNamespace

import pytest
from django.db import connection
from scripts import verify_validation_uci as check

from etl.tests.test_row_conversion_postgres import activated as activated
from etl.tests.test_row_conversion_postgres import version as version
from etl.tests.test_source_snapshots import store as store
from etl.tests.test_staging_constraints import staging_postgres as staging_postgres
from etl.tests.test_staging_persistence import application_postgres as application_postgres
from validation import service
from validation.tests.test_runs_postgres import supported as supported

from .row_cases import sale
from .row_imports import seal


def test_etl_checksums_survive_validation_and_tell_imports_apart(
    store, tmp_path, supported, monkeypatch
):
    rows = [sale(invoice_no=f"INV-{i}", unit_price="-1" if i == 2 else "200") for i in range(7)]
    pk = seal(tmp_path, supported, rows, size=3)
    other = seal(tmp_path, supported, rows[:4], size=3, name="other.csv")
    before = check.etl_state(pk)
    assert before["records"][0] == 7 and before["batches"][0] == 3
    assert before["results"][0] == 7 and before["attempts"][0] >= 3
    assert before != check.etl_state(other)

    # Read the presentation import through the same run and record queries.
    monkeypatch.setattr(check, "PROFILE_NAME", "pk-presentation")
    runs_before, records_before = check.completed(pk), check.v5_records(pk)
    assert runs_before == {} and records_before["runs"] == 0
    first = service.validate_ingestion(pk)
    assert first["status"] == "COMPLETE"
    assert check.etl_state(pk) == before
    runs_after, records_after = check.completed(pk), check.v5_records(pk)
    assert runs_after == {first["run_id"]: (1, first["summary_digest"])}
    assert check.run_outcome(runs_before, runs_after, first["run_id"], 1, "new") == {
        "expectation_met": True,
        "earlier_runs_unchanged": True,
    }
    assert records_after["policy_rows"] == 7 and records_after["runs"] == 1

    again = service.validate_ingestion(pk)
    assert check.v5_records(pk) == records_after
    assert check.run_outcome(runs_after, check.completed(pk), again["run_id"], 1, "reuse") == {
        "expectation_met": True,
        "earlier_runs_unchanged": True,
    }
    assert check.etl_state(pk) == before


def test_r07_replay_reads_the_pinned_complete_run_without_writes(
    store, tmp_path, supported, monkeypatch
):
    rows = [sale(), sale(), sale(unit_price="-1"), sale(), sale()]
    pk = seal(tmp_path, supported, rows, size=3)
    monkeypatch.setattr(check, "PROFILE_NAME", "pk-presentation")
    monkeypatch.setattr(check.writer, "DUPLICATE_KEY_CHUNK", 2)
    with pytest.raises(ValueError, match="^R07_RUN_NOT_FOUND$"):
        check.replay_completed(pk, 1)

    fresh = {}
    with check.profile.observe(fresh, writes=True):
        result = service.validate_ingestion(pk)
    assert result["status"] == "COMPLETE"
    assert check.profile.complete(fresh, 5)
    assert fresh["write_chunk"]["calls"] == 3
    assert fresh["batch_encoding"]["calls"] >= 1
    assert fresh["completion_recount"]["calls"] == 1
    assert fresh["write_chunk"]["peak_bytes"] >= fresh["lookup"]["peak_bytes"]
    before = check.v5_records(pk), check.completed(pk), check.etl_state(pk)

    def sealed(ingestion_id):
        assert ingestion_id == pk
        with connection.cursor() as cursor:
            cursor.execute("SHOW transaction_read_only")
            assert cursor.fetchone() == ("on",)
            cursor.execute("SHOW transaction_isolation")
            assert cursor.fetchone() == ("repeatable read",)

    monkeypatch.setattr(check, "_database_guard", lambda args: None)
    monkeypatch.setattr(check, "require_fresh_uci", sealed)
    monkeypatch.setattr(service, "validate_ingestion", lambda *a: pytest.fail("Unexpected claim"))
    args = SimpleNamespace(
        authorize_writes=False,
        trace=False,
        measure_gx_child=False,
        expected_db="dataxai_completion_sample",
        ingestion_id=pk,
        list_version=1,
    )
    report = {}
    check.replay(args, report)
    assert report["status"] == "VERIFIED" and report["run_id"] == result["run_id"]
    assert report["batches"] == 2
    trace = report["n3"]
    assert check.profile.complete(trace, 5)
    assert trace["lookup"]["calls"] == 3 and trace["largest_key_chunk"] == 2
    assert "write_chunk" not in trace and "validation_seconds" not in report
    assert (check.v5_records(pk), check.completed(pk), check.etl_state(pk)) == before
