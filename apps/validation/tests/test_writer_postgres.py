"""Actual PostgreSQL first occurrences, rollback, notice persistence and T19."""

from weakref import WeakValueDictionary

import pytest
from django.db import connection

from etl import row_keys
from etl.tests.test_row_conversion_postgres import activated as activated
from etl.tests.test_row_conversion_postgres import version as version
from etl.tests.test_source_snapshots import store as store
from etl.tests.test_staging_constraints import staging_postgres as staging_postgres
from etl.tests.test_staging_persistence import application_postgres as application_postgres
from etl.tests.test_validation_handoff import CLEAN, E6
from validation import runs, service, writer
from validation.codes import CheckCode, DuplicateBasis, FailureCode
from validation.exceptions import RunFailed
from validation.models import FieldFinding, RowCheckResult, RowPolicyStatus, ValidationRun
from validation.row_stage import duplicate_samples, stage_rows
from validation.tests.test_runs_postgres import supported as supported

from .row_cases import sale
from .row_imports import finish, seal


def test_t16_both_purchases_pass_and_a_held_repeat_keeps_its_findings(
    store, tmp_path, supported, monkeypatch
):
    monkeypatch.setattr(writer, "DUPLICATE_KEY_CHUNK", 1)
    pk = seal(tmp_path, supported, [CLEAN, CLEAN, E6, E6])
    done = finish(stage_rows(pk))
    policies = list(runs.completed_policy_rows(done.pk).order_by("batch_number", "position"))
    assert len(policies) == 4
    assert all(p.passes_v5_product_demand_checks for p in policies[:2])
    assert all(not p.passes_v5_publication_checks for p in policies[2:])
    assert policies[1].duplicate_of_id == policies[0].staged_record_id
    assert policies[3].duplicate_of_id == policies[2].staged_record_id
    assert done.summary["duplicates"]["confirmed"] == 2
    samples = duplicate_samples(done.pk)
    assert samples["NOT_CONFIRMED"] == []
    assert samples["CONFIRMED"] == [
        {
            "candidate": {"batch": number, "position": 1},
            "first": {"batch": number, "position": 0},
            "unconfirmed_fields": [],
        }
        for number in (0, 1)
    ]
    assert done.summary["field_findings"] == 4
    assert done.summary["uses"]["product_demand"]["passes"] == 2


def test_t19_union_of_first_and_candidate_marks_across_batches(store, tmp_path, supported):
    long_id = "9007199254741000"
    ids = [long_id, "17", "18", long_id, "PK-A", "19", "19", "23", "24"]
    rows = [sale(invoice_no=value, unit_price="1.5") for value in ids]
    pk = seal(tmp_path, supported, rows, size=3)
    done = finish(stage_rows(pk))
    pairs = list(
        runs.completed_row_results(done.pk)
        .filter(check_code=CheckCode.POSSIBLE_DUPLICATE)
        .order_by("batch_number", "position")
    )
    both = [["invoice_no", "precision"], ["invoice_no", "spelling"]]
    assert [(p.batch_number, p.position) for p in pairs] == [(1, 0), (2, 0)]
    assert pairs[0].unconfirmed_fields == both
    assert pairs[1].unconfirmed_fields == [["invoice_no", "spelling"]]
    assert all(p.duplicate_basis == DuplicateBasis.NOT_CONFIRMED for p in pairs)
    policies = list(runs.completed_policy_rows(done.pk).order_by("batch_number", "position"))
    assert sorted(policies[0].key_marks) == both and policies[3].key_marks == []
    assert policies[5].key_marks == [] and policies[6].key_marks == [both[1]]
    duplicates = done.summary["duplicates"]
    assert duplicates["not_confirmed"] == duplicates["candidates"] == 2
    assert duplicate_samples(done.pk)["NOT_CONFIRMED"][0]["unconfirmed_fields"] == both
    assert duplicates["reading_notices"] and duplicates["precision_notices"]
    report = service.completed_report(done.pk)
    assert report["duplicate_samples"]["NOT_CONFIRMED"][0]["unconfirmed_fields"] == both
    assert report["summary"]["duplicates"] == duplicates and long_id not in str(report)
    reused = stage_rows(pk)
    assert reused.outcome == runs.REUSED
    assert reused.run.summary["duplicates"] == duplicates


def test_t19_unequal_readings_and_no_links_preserve_notices(store, tmp_path, supported):
    codes = ("0017", "APP", "0017", "18")
    rows = [sale(stock_code=code, unit_price="1.5") for code in codes]
    pk = seal(tmp_path, supported, rows)
    done = finish(stage_rows(pk))
    duplicates = done.summary["duplicates"]
    assert duplicates["candidates"] == duplicates["first_rows"] == 0
    assert duplicates["reading_notices"] == [
        {"field": "stock_code", "text_batches": [0], "number_batches": [1], "boolean_batches": []}
    ]
    assert duplicates["precision_notices"] == [{"field": "unit_price", "batches": [0, 1]}]
    assert stage_rows(pk).run.summary_digest == done.summary_digest
    report = service.completed_report(done.pk)
    assert report["summary"]["duplicates"] == duplicates
    assert report["duplicate_samples"] == {"CONFIRMED": [], "NOT_CONFIRMED": []}


def test_mid_chunk_error_rolls_back_the_entire_chunk_and_releases_keys(
    store, tmp_path, supported, monkeypatch
):
    pk = seal(tmp_path, supported, [E6, E6])
    original = writer.write_chunk
    chunks = []

    def remember(run_id, token, batch, chunk, rules):
        chunks.append(chunk)
        return original(run_id, token, batch, chunk, rules)

    def fail(*args, **kwargs):
        raise RuntimeError("private-synthetic-probe")

    monkeypatch.setattr(writer, "write_chunk", remember)
    monkeypatch.setattr(FieldFinding.objects, "bulk_create", fail)
    with pytest.raises(RunFailed) as caught:
        stage_rows(pk)
    assert caught.value.code == FailureCode.INTERNAL_ERROR
    assert "private-synthetic-probe" not in str(caught.value)
    failed = ValidationRun.objects.get(pk=caught.value.run_id)
    assert failed.failure_error_class == "RuntimeError"
    assert failed.failure_batch_number == 0
    for model in (RowPolicyStatus, RowCheckResult, FieldFinding):
        assert not model.objects.filter(run=failed).exists()
    with pytest.raises(row_keys.RowKeyError):
        _ = chunks[0].keys


def test_t19_real_130000_rows_never_retain_more_than_50000_keys(
    store, tmp_path, supported, monkeypatch, request
):
    copies = {1: 0, 50_000: 49_999, 100_010: 10, 100_011: 10, 120_003: 5}
    rows = (sale(invoice_no=f"P-{copies.get(i, i)}") for i in range(130_000))
    pk = seal(tmp_path, supported, rows, size=120_000)
    live = WeakValueDictionary()
    sizes = []
    peak = 0
    lookups = 0
    original = writer.write_chunk

    class Observed(row_keys.RowKey):
        __slots__ = ("__weakref__",)

    def measured(*args, **kwargs):
        nonlocal peak
        key = Observed(*args, **kwargs)
        live[id(key)] = key
        peak = max(peak, len(live))
        return key

    def observe(run_id, token, batch, chunk, rules):
        sizes.append(len(chunk.keys))
        assert len(live) == len(chunk.keys)
        return original(run_id, token, batch, chunk, rules)

    def count_queries(execute, sql, params, many, context):
        nonlocal lookups
        if "WITH ORDINALITY" in sql and "validation_rowpolicystatus" in sql:
            lookups += 1
        return execute(sql, params, many, context)

    monkeypatch.setattr(row_keys, "RowKey", measured)
    monkeypatch.setattr(writer, "write_chunk", observe)
    with connection.execute_wrapper(count_queries):
        pending = stage_rows(pk)
    request.node.user_properties.extend(
        [("t19_peak_keys", peak), ("t19_chunk_sizes", str(sizes)), ("t19_lookups", lookups)]
    )
    assert sizes == [50_000, 50_000, 20_000, 10_000]
    assert not live and peak == 50_000
    assert lookups == 4
    done = finish(pending)
    assert done.row_count == 130_000
    policies = runs.completed_policy_rows(done.pk)
    assert policies.filter(duplicate_of_id__isnull=True).count() == 129_995
    links = policies.filter(duplicate_of_id__isnull=False).values_list(
        "batch_number",
        "position",
        "duplicate_of__batch__batch_number",
        "duplicate_of__row_position",
    )
    assert set(links) == {
        (*divmod(i, 120_000), *divmod(first, 120_000)) for i, first in copies.items()
    }
    counts = done.summary["duplicates"]
    assert counts["confirmed"] == counts["candidates"] == 5
    assert counts["first_rows"] == 4 and counts["not_confirmed"] == 0
