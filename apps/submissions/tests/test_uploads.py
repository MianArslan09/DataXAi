"""Gate B2: file names and XLSX directory checks (api-10a-v1 §5 items 3 and 6)."""

import re
import uuid
from pathlib import PureWindowsPath

import pytest

from etl.source_snapshots import _validate_options
from submissions.exceptions import InvalidXlsx, UnsupportedFileType, XlsxLimitsExceeded
from submissions.models import SOURCE_REFERENCE_PATTERN
from submissions.tests.xlsx import xlsx_bytes
from submissions.uploads import (
    MAX_SOURCE_REFERENCE_LENGTH,
    inspect_xlsx,
    original_filename_for,
    safe_source_reference,
    source_kind_for,
)

ID = uuid.UUID("3f9c2b1e-5a7d-4c8e-9a51-1d2f0e6b7a90")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("pk_presentation_retail.csv", "pk_presentation_retail.csv"),
        ("Sales Report.CSV", "Sales Report.csv"),
        ("Book1.XLSX", "Book1.xlsx"),
        ("../../evil name!.csv", "evil name_.csv"),
        ("C:\\Users\\seller\\report (final).xlsx", "report _final_.xlsx"),
        ("  ..hidden.csv", "hidden.csv"),
        ("data.csv. ", "data.csv"),
        ("con.csv", "file_con.csv"),
        ("LPT1.backup.csv", "file_LPT1.backup.csv"),
        ("nul .csv", "file_nul.csv"),
        ("مبيعات.csv", "upload_3f9c2b1e.csv"),
        ("___.xlsx", "upload_3f9c2b1e.xlsx"),
    ],
)
def test_names_are_made_safe(raw, expected):
    assert safe_source_reference(raw, ID) == expected


def test_long_names_are_cut_to_the_limit_keeping_the_extension():
    name = safe_source_reference("a" * 300 + ".xlsx", ID)
    assert len(name) == MAX_SOURCE_REFERENCE_LENGTH
    assert name.endswith("a.xlsx")


@pytest.mark.parametrize(
    "raw",
    ["sales.txt", "sales", ".csv", "sales.csv.exe", "sales.xls", "sales.xlsm", ""],
)
def test_other_file_types_are_refused(raw):
    with pytest.raises(UnsupportedFileType):
        safe_source_reference(raw, ID)
    with pytest.raises(UnsupportedFileType):
        source_kind_for(raw)


@pytest.mark.parametrize(
    "raw",
    [
        "pk_presentation_retail.csv",
        "../../evil name!.csv",
        "con.csv",
        "AUX.xlsx",
        "COM1.a.b.csv",
        "مبيعات.csv",
        "x" * 400 + ".csv",
        "a.......csv",
        "-_- .xlsx",
    ],
)
def test_every_safe_name_is_accepted_by_the_etl(raw):
    name = safe_source_reference(raw, ID)
    assert re.match(SOURCE_REFERENCE_PATTERN, name)
    assert not PureWindowsPath(name).is_reserved()
    suffix = ".csv" if name.endswith(".csv") else ".xlsx"
    _validate_options(name, suffix, 1)


def test_source_kinds():
    assert source_kind_for("a.csv") == "CSV"
    assert source_kind_for("a.XLSX") == "EXCEL"


def test_the_original_name_is_kept_for_display():
    assert original_filename_for("C:\\fake\\Sales Report (May).csv") == "Sales Report (May).csv"
    assert len(original_filename_for("b" * 400 + ".csv")) == 255


def _write(tmp_path, data):
    path = tmp_path / "upload.part"
    path.write_bytes(data)
    return path


def test_a_plain_workbook_passes(tmp_path):
    inspect_xlsx(_write(tmp_path, xlsx_bytes()))


@pytest.mark.parametrize(
    "data",
    [
        b"a,b\n1,2\n",
        b"",
        b"junk" + xlsx_bytes(),
        xlsx_bytes(omit=["xl/workbook.xml"]),
        xlsx_bytes(omit=["[Content_Types].xml"]),
        xlsx_bytes(extra={"xl/vbaProject.bin": b"macro"}),
        xlsx_bytes(extra={"XL/VBAPROJECT.BIN": b"macro"}),
        xlsx_bytes(encrypted=True),
        xlsx_bytes(duplicate="xl/workbook.xml"),
        xlsx_bytes()[:-30],
    ],
    ids=[
        "csv-text",
        "empty",
        "data-before-zip",
        "no-workbook",
        "no-content-types",
        "macro",
        "macro-upper-case",
        "encrypted-entry",
        "duplicate-entry",
        "truncated",
    ],
)
def test_unreadable_or_unsafe_workbooks_are_refused(tmp_path, data):
    with pytest.raises(InvalidXlsx):
        inspect_xlsx(_write(tmp_path, data))


def test_too_many_entries_are_refused(tmp_path, settings):
    settings.SUBMISSIONS_XLSX_MAX_ENTRIES = 3
    with pytest.raises(XlsxLimitsExceeded):
        inspect_xlsx(_write(tmp_path, xlsx_bytes()))


def test_too_many_uncompressed_bytes_are_refused(tmp_path, settings):
    settings.SUBMISSIONS_XLSX_MAX_UNCOMPRESSED_BYTES = 20
    with pytest.raises(XlsxLimitsExceeded):
        inspect_xlsx(_write(tmp_path, xlsx_bytes()))


def test_a_highly_compressed_entry_is_refused(tmp_path):
    bomb = xlsx_bytes(extra={"xl/sharedStrings.xml": b" " * 2_000_000})
    with pytest.raises(XlsxLimitsExceeded):
        inspect_xlsx(_write(tmp_path, bomb))
