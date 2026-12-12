"""Volume 4.9 Gate 3: hand-off conformance tests that need no database.

Evidence for docs/etl-validation-handoff.md (contract etl-validation-handoff-v1).
Test-only: nothing here changes production code, and every ETL name used is public
(exported by etl.transforms, etl.serialization or etl.sources).

- G3-1, option (a) of decision D15: the public TypeConverter.convert_rows, called on
  the alias-mapped batch with every date replaced by a null, keeps the readable
  non-date values of a row whose date is impossible. Its conversion issues equal the
  date step's own. The equality check has two separate parts: the seven non-date
  fields first, then the date outcomes.
- G3-3: the public BusinessRules gives the cancellation marker for those values.
- G3-4: encode_source_batch gives a per-row, type-preserving encoding, but not a
  stable one across batches: CSV and XLSX column types are inferred per batch, so the
  same source line can encode differently in two batches (the gap recorded in the
  contract, section 6.1).

The PostgreSQL half, against stored evidence, is test_validation_handoff_postgres.py.
"""

from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal

import openpyxl
import pandas as pd
import pytest

from etl.exceptions import TypeConversionError
from etl.serialization import encode_source_batch
from etl.sources.contract import CANONICAL_COLUMNS, SourceBatch
from etl.sources.csv_source import CsvSource
from etl.sources.excel_source import ExcelSource
from etl.transforms import (
    TARGET_COLUMNS,
    AliasMapper,
    BusinessRules,
    ConversionIssueCode,
    DateIssueCode,
    DateNormalizer,
    SourceDateProfile,
    TimezoneStatus,
    TypeConverter,
)

NON_DATE = tuple(column for column in TARGET_COLUMNS if column != "invoice_date")

PK = SourceDateProfile(
    name="pk-test",
    date_order="DMY",
    timezone="Asia/Karachi",
    provenance="Synthetic test specification",
)
UCI = SourceDateProfile(
    name="uci-test",
    date_order=None,
    timezone="Europe/London",
    provenance="Synthetic test specification",
)
UNCONFIGURED = SourceDateProfile()

# Columns: Invoice, StockCode, Description, Quantity, InvoiceDate, Price, Customer ID, Country
CLEAN = ["PK-1", "APP-1", "Kurta", "2", "2025-03-04 21:30:00", "2500", "PKC-1", "Pakistan"]
# The SRS E6 row: an impossible date and a readable negative price.
E6 = ["PK-2", "APP-1", "Kurta", "2", "2025-02-30 10:00:00", "-1250", "PKC-1", "Pakistan"]
# An impossible date, an unreadable quantity and an unreadable price on one row.
TRIPLE = ["PK-3", "APP-1", "Kurta", "two", "2025-02-30 10:00:00", "Rs. 1,250", "PKC-1", "Pakistan"]
# A readable date and an unreadable price.
PRICE_ONLY = [
    "PK-4",
    "APP-2",
    "Shawl",
    "1",
    "2025-03-05 11:00:00",
    "Rs. 1,250",
    "PKC-2",
    "Pakistan",
]
# A date without a time, and a readable negative quantity on a cancellation invoice.
DATE_ONLY = ["C9", "APP-2", "Shawl", "-1", "2025-03-05", "990", "PKC-2", "Pakistan"]
# A blank invoice and a blank (walk-in) customer.
BLANKS = ["   ", "APP-3", "Dupatta", "-1", "2025-03-06 09:15:00", "450", None, "Pakistan"]
# Excel-style cells: a non-integral invoice number and customer ID (SRS E3, E4a).
EXCEL_FLOATS = [123.5, "APP-1", "Kurta", -1, "2025-03-06 10:00:00", -1250, 12346.5, "Pakistan"]

ROWS = [CLEAN, E6, TRIPLE, PRICE_ONLY, DATE_ONLY, BLANKS, EXCEL_FLOATS]


def mapped_batch(rows, index=None):
    frame = pd.DataFrame(rows, columns=list(CANONICAL_COLUMNS), dtype=object)
    if index is not None:
        frame.index = index
    source = SourceBatch(frame, "csv:handoff.csv", 0, datetime(2026, 12, 3, tzinfo=timezone.utc))
    return AliasMapper().transform(source)


def typed_without_dates(mapped):
    """D15 option (a), the documented call under review.

    Build the frame the date step builds internally (the eight target columns), but
    with every date replaced by a null, then call the public converter once.
    """
    frame = mapped.data.loc[:, list(TARGET_COLUMNS)].copy(deep=True)
    frame["invoice_date"] = pd.array([pd.NaT] * len(frame), dtype="datetime64[ns]")
    return TypeConverter().convert_rows(replace(mapped, data=frame))


def positions_fields_codes(issues):
    return [(issue.row.position, issue.column, issue.code) for issue in issues]


def same(left, right):
    """Equal values of the same type; Decimals must also keep the same scale."""
    if left is pd.NA or right is pd.NA:
        return left is right
    if type(left) is not type(right) or left != right:
        return False
    return not isinstance(left, Decimal) or left.as_tuple() == right.as_tuple()


def equality_check(mapped, profile):
    """Both parts of the D15 equality check, against the date step's own result."""
    result = DateNormalizer(profile, row_conversion=True).apply(mapped)
    typed, issues = typed_without_dates(mapped)

    # Part 1: the seven non-date fields.
    assert positions_fields_codes(issues) == positions_fields_codes(result.conversion_issues)
    assert all(issue.column in NON_DATE for issue in issues)
    for row, position in enumerate(result.safe_positions):
        for field in NON_DATE:
            assert same(
                typed.data[field].iloc[position], result.safe_batch.data[field].iloc[row]
            ), (position, field)

    # Part 2: date outcomes, verified separately. The call nulls every date, so it
    # says nothing about them; the outcome must still follow from both kinds of issue.
    dated = {issue.row.position for issue in result.issues}
    assert set(result.unresolved_positions) == dated | {i.row.position for i in issues}
    for evidence in result.date_evidence:
        unresolved_date = evidence.timezone_status is TimezoneStatus.UNRESOLVED
        assert unresolved_date == (evidence.row.position in dated)
    return result, typed, issues


# --- G3-1: the E6 row ------------------------------------------------------------------


def test_option_a_keeps_the_negative_price_on_an_impossible_date_row():
    mapped = mapped_batch([CLEAN, E6])
    result, typed, issues = equality_check(mapped, PK)

    # The date step marks E6 unresolved for its date only, with no price issue ...
    assert result.unresolved_positions == (1,)
    assert [(i.row.position, i.code) for i in result.issues] == [
        (1, DateIssueCode.INVALID_CALENDAR_DATE)
    ]
    assert result.conversion_issues == ()
    # ... but keeps only the raw text of the price for that row.
    assert result.unresolved_batch.data["unit_price"].tolist() == ["-1250"]

    # Option (a) gives the typed value of every readable non-date field on that row.
    assert issues == ()
    assert same(typed.data["unit_price"].iloc[1], Decimal("-1250"))
    assert typed.data["quantity"].iloc[1] == 2
    assert typed.data["invoice_no"].iloc[1] == "PK-2"
    assert typed.data["external_customer_id"].iloc[1] == "PKC-1"


def test_the_raw_batch_alone_cannot_be_converted():
    # Why the dates must be nulled first: an impossible date has no issue code, so a
    # direct call on the alias-mapped batch fails as a whole (Gate 4, by design).
    with pytest.raises(TypeConversionError) as caught:
        TypeConverter().convert_rows(mapped_batch([CLEAN, E6]))
    assert caught.value.issue_code is None


# --- G3-1: mixed batches, every profile, positional lineage ---------------------------


@pytest.mark.parametrize("profile", [PK, UCI, UNCONFIGURED], ids=["pk", "uci", "unconfigured"])
@pytest.mark.parametrize("labels", ["ordinal", "repeated"])
def test_option_a_passes_the_two_part_equality_check(profile, labels):
    index = None if labels == "ordinal" else pd.Index([7] * len(ROWS))
    result, typed, issues = equality_check(mapped_batch(ROWS, index), profile)

    assert positions_fields_codes(issues) == [
        (2, "quantity", ConversionIssueCode.QUANTITY_UNPARSEABLE),
        (2, "unit_price", ConversionIssueCode.PRICE_UNPARSEABLE),
        (3, "unit_price", ConversionIssueCode.PRICE_UNPARSEABLE),
        (6, "invoice_no", ConversionIssueCode.IDENTIFIER_NON_INTEGRAL),
        (6, "external_customer_id", ConversionIssueCode.IDENTIFIER_NON_INTEGRAL),
    ]
    # Readable values survive on unresolved rows, whatever made them unresolved.
    assert same(typed.data["unit_price"].iloc[1], Decimal("-1250"))  # impossible date
    assert typed.data["description"].iloc[2] == "Kurta"  # three faults on the row
    assert typed.data["quantity"].iloc[3] == 1  # unreadable price only
    assert same(typed.data["unit_price"].iloc[6], Decimal("-1250"))  # unreadable IDs
    assert typed.data["quantity"].iloc[6] == -1
    # A value that could not be converted is null, never a guess.
    assert typed.data["invoice_no"].iloc[6] is pd.NA
    assert typed.data["external_customer_id"].iloc[6] is pd.NA
    # A genuinely blank customer is a null without an issue; a blank invoice is kept.
    assert typed.data["external_customer_id"].iloc[5] is pd.NA
    assert typed.data["invoice_no"].iloc[5] == "   "


def test_option_a_on_an_empty_batch():
    mapped = mapped_batch([])
    result, typed, issues = equality_check(mapped, PK)
    assert (len(typed.data), issues, result.input_rows) == (0, (), 0)


# --- G3-3: the cancellation rule comes from the public BusinessRules --------------------


def test_cancellation_marker_from_business_rules_on_option_a_values():
    mapped = mapped_batch(ROWS)
    result, typed, _ = equality_check(mapped, PK)
    markers = BusinessRules().apply(typed).data["is_cancellation"]

    # "C9" is a cancellation invoice. The blank invoice (row 5) and the unreadable one
    # (row 6) are both unknown: Volume 5 tells them apart by R03 and R01.
    assert markers.tolist() == [False, False, False, False, True, pd.NA, pd.NA]
    # The same rule the date step applies to SAFE rows, so there is one rule, not a copy.
    for row, position in enumerate(result.safe_positions):
        expected = result.safe_batch.data["is_cancellation"].iloc[row]
        assert same(markers.iloc[position], expected), position


# --- G3-4: a per-row, type-preserving encoding, and the per-batch type gap -------------


def _row_values(payload, position):
    columns = payload["columns"]
    values = payload["records"][position]["values"]
    return [values[columns.index(name)] for name in CANONICAL_COLUMNS]


def test_encode_source_batch_gives_a_per_row_type_preserving_encoding():
    rows = [list(CLEAN), list(CLEAN), list(CLEAN)]
    for row in rows:
        row[6] = "17"
    rows[2][6] = 17  # the number 17, not the text "17"
    frame = pd.DataFrame(rows, columns=list(CANONICAL_COLUMNS), dtype=object)
    source = SourceBatch(frame, "csv:handoff.csv", 0, datetime(2026, 12, 3, tzinfo=timezone.utc))
    payload = encode_source_batch(source)
    assert _row_values(payload, 0) == _row_values(payload, 1)  # an exact repeat
    assert _row_values(payload, 0) != _row_values(payload, 2)  # text "17" is not number 17


def test_csv_column_types_are_inferred_per_batch(tmp_path):
    # The caveat for R07: pandas infers each CSV chunk's column types separately. The
    # same source line can therefore be encoded differently in two batches.
    line = "PK-1,APP-1,Kurta,2,2025-03-04 21:30:00,2500,17,Pakistan"
    blank = "PK-9,APP-1,Kurta,2,2025-03-04 21:30:00,2500,,Pakistan"
    path = tmp_path / "chunks.csv"
    path.write_text("\n".join([",".join(CANONICAL_COLUMNS), line, line, line, blank]) + "\n")
    with CsvSource(path, batch_size=2) as source:
        first, second = list(source.extract())
    one, two = encode_source_batch(first), encode_source_batch(second)
    assert _row_values(one, 0) == _row_values(one, 1)  # a repeat inside one batch matches
    assert _row_values(one, 0) != _row_values(two, 0)  # the same line, another batch
    assert first.data["Customer ID"].dtype != second.data["Customer ID"].dtype


def test_xlsx_column_types_are_inferred_per_batch(tmp_path):
    # The same gap for XLSX: each batch is built as its own DataFrame. A UCI-style line
    # encodes differently in a batch that also has a cancellation and a blank customer.
    line = [489434, "85048", "Light", 12, "2009-12-01 07:45:00", 6.95, 13085, "United Kingdom"]
    cancel = ["C489449", "22087", "Paper", -12, "2009-12-01 10:33:00", 2.95, None, "Australia"]
    book = openpyxl.Workbook()
    book.remove(book.active)
    sheet = book.create_sheet("Year 2009-2010")
    for row in [list(CANONICAL_COLUMNS), line, line, line, cancel]:
        sheet.append(row)
    path = tmp_path / "chunks.xlsx"
    book.save(path)
    book.close()
    with ExcelSource(path, batch_size=2) as source:
        first, second = list(source.extract())
    one, two = encode_source_batch(first), encode_source_batch(second)
    assert _row_values(one, 0) == _row_values(one, 1)  # a repeat inside one batch matches
    assert _row_values(one, 0) != _row_values(two, 0)  # the same line, another batch
    differing = [
        column
        for column in CANONICAL_COLUMNS
        if first.data[column].dtype != second.data[column].dtype
    ]
    assert differing == ["Invoice", "Customer ID"]
