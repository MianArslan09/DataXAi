"""Import mapping S1.2: read-only inspection and preview of a shop's sales file.

No database. All shop layouts, names, codes and phone numbers here are invented.
"""

import logging

import pytest

from etl.column_mapping import MAX_COLUMNS, ColumnMapping, ColumnMappingError
from etl.exceptions import ETLError, MalformedSourceError
from etl.import_preview import MAX_PREVIEW_ROWS, inspect_file, preview_file
from etl.tests.test_source_snapshots import store as store
from etl.tests.test_source_snapshots import workbook
from etl.transforms.date_contract import SourceDateProfile

PHONE = "0300-0000017"  # invented; must never appear in a log or error
PROFILE = SourceDateProfile(
    name="pk-retail", date_order="DMY", timezone="Asia/Karachi", provenance="Invented test shop."
)
VERSION = "interpretation-v2"
HEADER = ["Bill No", "Date", "Item Code", "Item", "Qty", "Rate", "Phone"]
PAIRS = [
    ("Bill No", "order_id"),
    ("Date", "order_datetime"),
    ("Item Code", "product_code"),
    ("Item", "product_name"),
    ("Qty", "quantity"),
    ("Rate", "unit_price"),
]
ROWS = [
    ["B-1001", "04/03/2025 14:05", "00123", "Lawn 3-Piece", "2", "1250", PHONE],
    ["B-1002", "05/03/2025 10:30", "00456", "Khaddar Shawl", "-1", "2400.50", PHONE],
    ["B-1003", "not a date", "00789", "Cotton Kurta", "3", "990", PHONE],
    ["B-1004", "06/03/2025 18:45", "00999", "Silk Dupatta", "two", "1500", PHONE],
]


def mapping(header=HEADER, pairs=PAIRS):
    return ColumnMapping.create(header=header, pairs=pairs, not_supplied=["customer_id"])


def write_csv(tmp_path, header=HEADER, rows=ROWS, name="shop.csv"):
    lines = [",".join(header)] + [",".join(row) for row in rows]
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def preview(path, kind="CSV", **kwargs):
    values = dict(
        source_kind=kind,
        filename=path.name,
        mapping=mapping(),
        profile=PROFILE,
        transformation_version=VERSION,
    )
    values.update(kwargs)
    return preview_file(path, **values)


def test_inspect_csv_reads_the_raw_header(store, tmp_path):
    path = write_csv(tmp_path)
    inspection = inspect_file(path, source_kind="CSV")
    (sheet,) = inspection.sheets
    assert sheet.sheet is None
    assert sheet.columns == tuple(HEADER)
    assert sheet.column_count == len(HEADER)
    assert sheet.usable
    assert inspection.snapshot.size_bytes == path.stat().st_size


def test_inspect_csv_marks_a_blank_heading_unusable(store, tmp_path):
    path = write_csv(tmp_path, header=["Bill No", "", "Qty"], rows=[["B-1", "x", "1"]])
    (sheet,) = inspect_file(path, source_kind="CSV").sheets
    assert sheet.columns == ("Bill No", "", "Qty")
    assert not sheet.usable


def test_inspect_csv_without_a_header_is_malformed(store, tmp_path):
    path = tmp_path / "empty.csv"
    path.write_bytes(b"")
    with pytest.raises(MalformedSourceError):
        inspect_file(path, source_kind="CSV")


def test_inspect_csv_wider_than_a_mapping_has_no_columns(store, tmp_path):
    header = [f"C{i}" for i in range(MAX_COLUMNS + 1)]
    path = write_csv(tmp_path, header=header, rows=[["1"] * len(header)])
    (sheet,) = inspect_file(path, source_kind="CSV").sheets
    assert sheet.columns is None and sheet.column_count == MAX_COLUMNS + 1
    assert not sheet.usable


def test_inspect_xlsx_lists_every_sheet_and_keeps_an_empty_one(store, tmp_path):
    path = workbook(
        tmp_path,
        {
            "March": [HEADER, ROWS[0]],
            "Empty": [],
            "Notes": [["Total", None, 5]],
        },
    )
    sheets = inspect_file(path, source_kind="EXCEL").sheets
    assert [s.sheet for s in sheets] == ["March", "Empty", "Notes"]
    assert sheets[0].columns == tuple(HEADER) and sheets[0].usable
    assert sheets[1].columns == () and not sheets[1].usable
    # A blank and a number heading are not usable column names.
    assert sheets[2].columns == ("Total", None, None) and not sheets[2].usable


def test_inspect_refuses_an_unknown_kind_and_a_broken_workbook(store, tmp_path):
    path = write_csv(tmp_path)
    with pytest.raises(ETLError):
        inspect_file(path, source_kind="JSON")
    broken = tmp_path / "broken.xlsx"
    broken.write_bytes(b"not a workbook")
    with pytest.raises(MalformedSourceError):
        inspect_file(broken, source_kind="EXCEL")


def test_csv_preview_shows_mapped_values_interpretation_and_issues(store, tmp_path, caplog):
    path = write_csv(tmp_path)
    with caplog.at_level(logging.DEBUG):
        result = preview(path)
    assert (result.safe_rows, result.unresolved_rows) == (2, 2)
    assert not result.interpretation_failed
    first, second, third, fourth = result.rows
    assert first["position"] == 1 and first["status"] == "SAFE"
    assert first["values"] == {
        "order_id": "B-1001",
        "product_code": "00123",
        "product_name": "Lawn 3-Piece",
        "quantity": "2",
        "order_datetime": "04/03/2025 14:05",
        "unit_price": "1250",
        "customer_id": None,
    }
    # 14:05 Pakistan time, reported in UTC.
    assert first["interpreted"]["order_datetime"] == "2025-03-04T09:05:00Z"
    assert first["interpreted"]["quantity"] == "2"
    assert first["issues"] == []
    # A negative quantity is a legitimate return.
    assert second["status"] == "SAFE" and second["interpreted"]["quantity"] == "-1"
    assert third["status"] == "UNRESOLVED" and third["interpreted"] is None
    assert [issue["field"] for issue in third["issues"]] == ["order_datetime"]
    assert fourth["status"] == "UNRESOLVED"
    assert {"field": "quantity"} == {"field": fourth["issues"][0]["field"]}
    # The unmapped phone column is never read into the preview or logged.
    text = repr(result.rows) + caplog.text
    assert PHONE not in text
    assert all("country" not in row["values"] for row in result.rows)


def test_preview_keeps_only_the_first_rows(store, tmp_path):
    rows = [["B-%d" % i, "04/03/2025 09:00", "00123", "Lawn", "1", "100", PHONE] for i in range(30)]
    path = write_csv(tmp_path, rows=rows)
    result = preview(path, rows=5)
    assert len(result.rows) == 5 and result.safe_rows == 5
    assert [row["position"] for row in result.rows] == [1, 2, 3, 4, 5]


def test_a_date_without_a_time_is_unresolved_in_the_preview(store, tmp_path):
    path = write_csv(tmp_path, rows=[["B-1", "04/03/2025", "00123", "Lawn", "1", "100", PHONE]])
    (row,) = preview(path).rows
    assert row["status"] == "UNRESOLVED"
    assert row["issues"] == [{"field": "order_datetime", "code": "DATE_ONLY"}]


def test_preview_of_a_header_only_file_has_no_rows(store, tmp_path):
    path = write_csv(tmp_path, rows=[])
    result = preview(path)
    assert result.rows == () and (result.safe_rows, result.unresolved_rows) == (0, 0)


def test_preview_refuses_a_header_that_differs_from_the_mapping(store, tmp_path, caplog):
    path = write_csv(tmp_path, header=["Bill No", "Date", "Item Code", "Item", "Rate", "Qty"])
    with caplog.at_level(logging.DEBUG), pytest.raises(ColumnMappingError) as error:
        preview(path)
    assert "Rate" not in str(error.value) and "Qty" not in str(error.value)


def test_xlsx_preview_reads_the_selected_sheet(store, tmp_path):
    path = workbook(tmp_path, {"Notes": [["x"]], "March": [HEADER, *ROWS[:2]]})
    result = preview(path, kind="EXCEL", sheet_names=["March"])
    assert result.safe_rows == 2
    assert result.rows[0]["values"]["order_id"] == "B-1001"


@pytest.mark.parametrize(
    "change",
    [
        {"mapping": None},
        {"profile": None},
        {"transformation_version": "interpretation-v1"},
        {"rows": 0},
        {"rows": MAX_PREVIEW_ROWS + 1},
        {"rows": True},
        {"source_kind": "JSON"},
    ],
)
def test_preview_refuses_bad_arguments(store, tmp_path, change):
    path = write_csv(tmp_path)
    with pytest.raises(ETLError):
        preview(path, **change)


def test_order_numbers_starting_with_c_are_counted_in_the_whole_file(store, tmp_path, caplog):
    from etl.import_preview import count_prefix_c_orders

    rows = [["B-%d" % i, "04/03/2025 09:00", "00123", "Lawn", "1", "100", PHONE] for i in range(30)]
    rows[25][0] = "C-1025"
    rows[26][0] = " C-1026"
    rows[27][0] = "c-1027"  # lower case is not the cancellation mark
    path = write_csv(tmp_path, rows=rows)
    with caplog.at_level(logging.DEBUG):
        count = count_prefix_c_orders(
            path, source_kind="CSV", filename=path.name, mapping=mapping()
        )
    assert count == 2
    assert "C-1025" not in caplog.text and PHONE not in caplog.text
    assert preview(path, rows=20).prefix_c_rows == 0
    assert preview(path, rows=30).prefix_c_rows == 2
    with pytest.raises(ETLError):
        count_prefix_c_orders(path, source_kind="CSV", filename=path.name, mapping=None)
