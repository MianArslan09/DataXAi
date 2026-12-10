"""Duplicate-detection prerequisite row-key-v1, acceptance criterion A8.

The full synthetic presentation dataset (the seeded, deterministic Gate 2 generator,
default configuration) is generated into a temporary folder and read through the
real CsvSource and ExcelSource at the default batch size. Every planted
DUPLICATE_ROW copy must be found, linked to the exact row it copies, and confirmed;
no other row may be a candidate; and no reading notice may appear.

Coordinates. The manifest gives a sheet position only for rows with a planted event
or copy, not for the ordinary rows that copies repeat. The XLSX position of every
data row therefore comes from the generator's layout rule (each row goes to the sheet
of its clean sale's year, in file order, below one header row). Before it is used,
that rule is checked against the workbook itself, cell by cell, and against every
sheet position the manifest does give.

No database. Slower than the unit tests (the full files are generated and read), so
it lives in its own module, apart from one small fast test of the coordinate logic.
"""

import csv
from collections import Counter

import openpyxl
import pytest

from etl.row_keys import PrecisionNotice, ReadingTracker, iter_row_keys
from etl.sources.contract import CANONICAL_COLUMNS
from etl.sources.csv_source import CsvSource
from etl.sources.excel_source import ExcelSource
from etl.tests.test_row_keys import line
from scripts import generate_presentation_dataset as gen

AMOUNTS = {"Quantity": "quantity", "Price": "unit_price"}


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    out = tmp_path_factory.mktemp("presentation-full")
    dataset = gen.generate(gen.Config())
    variant = gen.derive_no_type_fault_variant(dataset)
    return {
        "full": (dataset, gen.write_dataset(dataset, out)),
        "no_type": (variant, gen.write_dataset(variant, out)),
    }


def manifest(paths):
    with paths["manifest"].open(encoding="utf-8", newline="") as handle:
        lines = list(csv.DictReader(handle))
    copies = {
        int(line["data_row"]): int(line["reference_row"])
        for line in lines
        if line["code"] == "DUPLICATE_ROW"
    }
    return lines, copies


def candidates(source, kind, place):
    """Every repeat: {place of candidate: place of the first row with that key}.

    Also returns the reading notices, the precision notices, the candidates with a
    mark, and the precision notices the batches' column types call for.
    """
    first, found, marked = {}, {}, []
    tracker = ReadingTracker()
    rows_before = {}  # rows already read from each sheet (CSV: the one file)
    decimal_batches = {}
    with source as opened:
        for batch in opened.extract():
            offset = rows_before.get(batch.source_name, 0)
            rows_before[batch.source_name] = offset + len(batch)
            for column, field in AMOUNTS.items():
                if kind == "CSV" and batch.data[column].dtype.kind == "f":
                    decimal_batches.setdefault(field, []).append(batch.batch_number)
            for chunk in iter_row_keys(batch, source_kind=kind):
                tracker.add(batch.batch_number, chunk)
                for key in chunk.keys:
                    here = place(batch, offset + key.position)
                    if key.digest in first:
                        there, earlier_marks = first[key.digest]
                        found[here] = there
                        if key.unconfirmed or earlier_marks:
                            marked.append(here)
                    else:
                        first[key.digest] = (here, key.unconfirmed)
    expected_precision = tuple(
        PrecisionNotice(field, tuple(decimal_batches[field]))
        for field in AMOUNTS.values()
        if field in decimal_batches
    )
    return found, tracker.notices(), tracker.precision_notices(), marked, expected_precision


def csv_place(batch, row_in_file):
    return row_in_file  # the data row


def xlsx_place(batch, row_in_sheet):
    return batch.source_name.rsplit(":", 1)[1], row_in_sheet + 2  # (sheet, sheet_row)


def sheet_layout(dataset):
    """[(sheet, sheet_row)] for every data row, by the generator's layout rule."""
    duplicates = set(dataset.duplicates)
    origin = []
    for index in range(len(dataset.clean)):
        origin.append(index)
        if index in duplicates:
            origin.append(index)  # the copy follows its original in the file
    assert len(origin) == len(dataset.file_rows)
    counts = Counter()
    layout = []
    for index in origin:
        sheet = f"Year {dataset.clean[index].dt.year}"
        counts[sheet] += 1
        layout.append((sheet, counts[sheet] + 1))  # row 1 is the header
    return layout


def cell(value):
    return None if value in ("", None) else value


def check_layout_against_the_workbook(layout, dataset, xlsx_path, manifest_lines):
    """Every coordinate holds its data row's values; every sheet row is used once."""
    book = openpyxl.load_workbook(xlsx_path, read_only=True)
    try:
        assert book.sheetnames == list(dict.fromkeys(sheet for sheet, _ in layout))
        by_sheet = {}
        for data_row, (sheet, sheet_row) in enumerate(layout):
            by_sheet.setdefault(sheet, {})[sheet_row] = data_row
        for sheet in book.sheetnames:
            rows = list(book[sheet].iter_rows(values_only=True))
            assert [cell(v) for v in rows[0]] == list(CANONICAL_COLUMNS)
            assert sorted(by_sheet[sheet]) == list(range(2, len(rows) + 1))
            for sheet_row, values in enumerate(rows[1:], start=2):
                expected = dataset.file_rows[by_sheet[sheet][sheet_row]]
                assert [cell(v) for v in values] == [cell(v) for v in expected], (sheet, sheet_row)
    finally:
        book.close()
    for entry in manifest_lines:
        assert layout[int(entry["data_row"])] == (entry["sheet"], int(entry["sheet_row"]))


@pytest.mark.parametrize("which", ["full", "no_type"])
def test_every_planted_csv_copy_is_a_confirmed_candidate_and_nothing_else_is(generated, which):
    _, paths = generated[which]
    _, copies = manifest(paths)
    found, notices, precision, marked, expected_precision = candidates(
        CsvSource(paths["csv"], batch_size=50_000), "CSV", csv_place
    )
    if which == "full":
        assert len(copies) == 341
    assert copies
    assert all(original == copy - 1 for copy, original in copies.items())
    assert found == copies
    assert marked == []
    assert notices == ()
    assert precision == expected_precision


def test_every_planted_xlsx_copy_is_a_confirmed_candidate_and_nothing_else_is(generated):
    dataset, paths = generated["full"]
    lines, copies = manifest(paths)
    layout = sheet_layout(dataset)
    check_layout_against_the_workbook(layout, dataset, paths["xlsx"], lines)
    assert len({sheet for sheet, _ in layout}) >= 2  # the file crosses a sheet boundary
    expected = {layout[copy]: layout[original] for copy, original in copies.items()}
    assert len(expected) == 341
    found, notices, precision, marked, _ = candidates(
        ExcelSource(paths["xlsx"], batch_size=50_000), "EXCEL", xlsx_place
    )
    assert found == expected
    assert marked == []
    assert notices == ()
    assert precision == ()


def test_xlsx_coordinates_across_sheet_and_batch_boundaries(tmp_path):
    a, b, c, d = (line(Invoice=f"PK-{n}") for n in range(4))
    header = list(CANONICAL_COLUMNS)
    book = openpyxl.Workbook()
    book.remove(book.active)
    for name, rows in {"S1": [header, a, b, c], "S2": [header, c, d, a, d]}.items():
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append(row)
    path = tmp_path / "two-sheets.xlsx"
    book.save(path)
    book.close()
    # Batches of 2: S1 [a b] [c]; S2 [c d] [a d].
    found, notices, _, marked, _ = candidates(ExcelSource(path, batch_size=2), "EXCEL", xlsx_place)
    assert found == {
        ("S2", 2): ("S1", 4),  # first row of a sheet, original in the previous sheet
        ("S2", 4): ("S1", 2),  # second batch of a sheet
        ("S2", 5): ("S2", 3),  # across a batch boundary within one sheet
    }
    assert marked == [] and notices == ()
