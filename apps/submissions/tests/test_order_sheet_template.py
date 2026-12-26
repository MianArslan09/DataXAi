"""The downloadable order sheet (S1.3) matches every Standard Format field by suggestion."""

import csv
from pathlib import Path

from openpyxl import load_workbook

from etl.column_mapping import STANDARD_FIELDS
from submissions.mapping import suggest

TEMPLATES = Path(__file__).resolve().parents[3] / "frontend" / "public" / "templates"


def csv_header():
    with (TEMPLATES / "dataxai-order-sheet.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert len(rows) == 1, "The template must hold only the heading row."
    return rows[0]


def test_every_standard_field_is_suggested_from_the_template():
    header = csv_header()
    suggestions = suggest(header)
    assert set(suggestions) == {field.name for field in STANDARD_FIELDS}
    assert sorted(suggestions.values()) == list(range(1, len(header) + 1))


def test_the_workbook_has_the_same_heading_row_and_nothing_else():
    book = load_workbook(TEMPLATES / "dataxai-order-sheet.xlsx", read_only=True)
    try:
        assert book.sheetnames == ["Orders"]
        # Every row the reader would see, empty or not: formatted empty rows count.
        rows = list(book["Orders"].iter_rows(values_only=True))
    finally:
        book.close()
    assert [list(row) for row in rows] == [csv_header()]
