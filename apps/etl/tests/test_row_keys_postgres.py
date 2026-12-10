"""Duplicate-detection prerequisite row-key-v1 against disposable PostgreSQL.

Acceptance criterion A7 and the PostgreSQL test of docs/etl-row-key-proposal.md
section 8. A sealed CSV import and a sealed XLSX import each repeat a sale across a
batch boundary where the column is typed differently in the two batches. Read back
through load_source_batch, the repeat gets the same key; the keys equal those of the
batches the readers produced before staging; the CSV notice survives staging; and
reading plus key computation issues no INSERT, UPDATE or DELETE and leaves staged
records, attempts, results and content fingerprints unchanged.
"""

import csv

import pytest
from django.db import connections
from django.test.utils import CaptureQueriesContext

from etl import ingestion_completion as service
from etl.models import StagingRecord
from etl.row_keys import PrecisionNotice, ReadingNotice, ReadingTracker, iter_row_keys
from etl.sources.contract import CANONICAL_COLUMNS
from etl.sources.csv_source import CsvSource
from etl.sources.excel_source import ExcelSource
from etl.staging_reader import load_source_batch
from etl.tests.test_row_conversion_postgres import activated as activated
from etl.tests.test_row_conversion_postgres import version as version
from etl.tests.test_row_keys import (
    collect,
    collect_batches,
    csv_source,
    exact_customer_workbook,
    line,
)
from etl.tests.test_source_snapshots import store as store
from etl.tests.test_source_snapshots import workbook
from etl.tests.test_staging_constraints import staging_postgres as staging_postgres
from etl.tests.test_staging_persistence import application_postgres as application_postgres
from etl.tests.test_validation_handoff_postgres import WRITES, bind_and_complete, stored_state

# Batches of 2. Batch 0 types Customer ID as integers, batch 1 as decimals (a blank);
# batch 2 keeps StockCode as text, batch 3 reads it as integers.
CSV_ROWS = [
    line(Invoice="PK-1", Customer_ID="13085"),
    line(Invoice="PK-2", Customer_ID="13086"),
    line(Invoice="PK-1", Customer_ID="13085"),
    line(Invoice="PK-3", Customer_ID=None),
    line(Invoice="PK-4", StockCode="0017"),
    line(Invoice="PK-5", StockCode="85123A"),
    line(Invoice="PK-4", StockCode="0017"),
    line(Invoice="PK-6", StockCode="18"),
]
CSV_TYPES = [
    ("Customer ID", "int64"),
    ("Customer ID", "float64"),
    ("StockCode", "object"),
    ("StockCode", "int64"),
]
# One sheet, batches of 2: integers in batch 0, decimals (a blank) in batch 1.
XLSX_ROWS = [
    line(Invoice="PK-1", Customer_ID=13085),
    line(Invoice="PK-2", Customer_ID=13086),
    line(Invoice="PK-1", Customer_ID=13085.0),
    line(Invoice="PK-3", Customer_ID=None),
]


def csv_import(tmp_path, version):
    path = tmp_path / "repeats.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(CANONICAL_COLUMNS)
        writer.writerows(CSV_ROWS)
    ingestion_id = bind_and_complete(path, "CSV", service.CsvScope(path.name, 2), version)
    return ingestion_id, CsvSource(path, batch_size=2)


def xlsx_import(tmp_path, version):
    path = workbook(tmp_path, {"Sales": [list(CANONICAL_COLUMNS), *XLSX_ROWS]})
    ingestion_id = bind_and_complete(path, "EXCEL", service.ExcelScope(path.name, 2), version)
    return ingestion_id, ExcelSource(path, batch_size=2)


def keys(batches, kind):
    tracker = ReadingTracker()
    found = []
    for batch in batches:
        for chunk in iter_row_keys(batch, source_kind=kind):
            tracker.add(batch.batch_number, chunk)
            found.extend((batch.batch_number, key) for key in chunk.keys)
    return found, tracker.notices()


def staged(ingestion_id, count):
    return [load_source_batch(ingestion_id=ingestion_id, batch_number=n) for n in range(count)]


def original(source):
    with source as opened:
        return list(opened.extract())


def test_a_csv_repeat_across_differently_typed_batches_keeps_its_key_through_staging(
    store, tmp_path, activated
):
    ingestion_id, source = csv_import(tmp_path, activated)
    batches = staged(ingestion_id, 4)
    for batch, (column, dtype) in zip(batches, CSV_TYPES, strict=True):
        assert str(batch.data[column].dtype) == dtype
    found, notices = keys(batches, "CSV")
    assert found[0][1].digest == found[2][1].digest
    assert sorted({*found[0][1].unconfirmed, *found[2][1].unconfirmed}) == [
        ("external_customer_id", "spelling")
    ]
    # 0017 kept as text against 0017 read as 17: not linked, and the notice says so.
    assert found[4][1].digest != found[6][1].digest
    assert notices == (
        ReadingNotice("stock_code", text_batches=(2,), number_batches=(3,), boolean_batches=()),
    )
    before_staging, before_notices = keys(original(source), "CSV")
    assert [(n, k.position, k.digest, k.unconfirmed) for n, k in found] == [
        (n, k.position, k.digest, k.unconfirmed) for n, k in before_staging
    ]
    assert notices == before_notices


def test_an_xlsx_repeat_across_integer_and_decimal_batches_is_confirmed_through_staging(
    store, tmp_path, activated
):
    ingestion_id, source = xlsx_import(tmp_path, activated)
    batches = staged(ingestion_id, 2)
    assert str(batches[0].data["Customer ID"].dtype) == "int64"
    assert str(batches[1].data["Customer ID"].dtype) == "float64"
    found, notices = keys(batches, "EXCEL")
    assert found[0][1].digest == found[2][1].digest
    assert found[0][1].unconfirmed == found[2][1].unconfirmed == ()
    assert notices == ()
    before_staging, _ = keys(original(source), "EXCEL")
    assert [k.digest for _, k in found] == [k.digest for _, k in before_staging]


def test_csv_missing_values_and_rounded_decimal_notice_survive_staging(store, tmp_path, activated):
    code = "0.00000000000000001"
    rows = [line(Customer_ID=value) for value in (str(2**63), "", "C-1", "")]
    rows.extend(line(StockCode=value) for value in (code, "SKU-X", code, "2"))
    source = csv_source(tmp_path, rows, batch_size=2)
    scope = service.CsvScope(source.path.name, 2)
    ingestion_id = bind_and_complete(source.path, "CSV", scope, activated)

    before = collect(source, "CSV")
    after = collect_batches(staged(ingestion_id, 4), "CSV")
    assert after.keys == before.keys
    assert after.confirmed(1, 3)
    assert not after.linked(4, 6)
    assert after.notices == before.notices == (ReadingNotice("stock_code", (2,), (3,), ()),)
    assert after.precision_notices == before.precision_notices


def test_xlsx_promoted_identifier_notice_survives_staging(store, tmp_path, activated):
    path = exact_customer_workbook(tmp_path)
    ingestion_id = bind_and_complete(path, "EXCEL", service.ExcelScope(path.name, 2), activated)
    before = collect(ExcelSource(path, batch_size=2), "EXCEL")
    after = collect_batches(staged(ingestion_id, 2), "EXCEL")
    assert after.keys == before.keys
    assert not after.linked(0, 2)
    assert after.notices == before.notices == ()
    expected = (PrecisionNotice("external_customer_id", (1,)),)
    assert after.precision_notices == before.precision_notices == expected


@pytest.mark.parametrize("kind", ["CSV", "EXCEL"])
def test_reading_and_keying_writes_nothing_and_keeps_fingerprints(store, tmp_path, activated, kind):
    ingestion_id, _ = (csv_import if kind == "CSV" else xlsx_import)(tmp_path, activated)
    count = 4 if kind == "CSV" else 2
    before = stored_state(ingestion_id)
    records_before = list(
        StagingRecord.objects.filter(batch__ingestion_id=ingestion_id).order_by("pk").values()
    )
    with CaptureQueriesContext(connections["default"]) as activity:
        keys(staged(ingestion_id, count), kind)
    assert activity.captured_queries
    assert not any(q["sql"].lstrip().split()[0].upper() in WRITES for q in activity)
    assert stored_state(ingestion_id) == before
    assert (
        list(StagingRecord.objects.filter(batch__ingestion_id=ingestion_id).order_by("pk").values())
        == records_before
    )
