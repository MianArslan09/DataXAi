"""Read-only inspection and preview of a sales file before its mapping is confirmed.

Import mapping step S1.2 (docs/import-mapping-contract.md §10). Both services read
the file through the same snapshot custody, header screen and readers as a bound
import, and write nothing to the database:

- inspect_file: the header of a CSV file, or of each worksheet of an XLSX file.
- preview_file: the first rows of a file read through a column mapping and
  interpreted with the source profile, as a bound import would stage and
  interpret them.
- count_prefix_c_orders: how many rows of the whole file have an order number
  starting with "C", for a shop that has not declared that return convention.

The results contain the file's own column names and cell values, for the person
who uploaded it. Nothing here logs them, and errors name only DataXAi fields,
counts and positions.
"""

import datetime as dt
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import openpyxl

from etl.column_mapping import MAX_COLUMNS, STANDARD_FIELDS, ColumnMapping
from etl.exceptions import ETLError, MalformedSourceError, TypeConversionError
from etl.source_snapshots import (
    SourceSnapshot,
    _check_identity,
    _open_object,
    _root,
    capture_snapshot,
    open_snapshot_csv,
    open_snapshot_excel,
)
from etl.sources._cleanup import cleanup_on_exit
from etl.sources.excel_source import _PARSER_ERRORS, ExcelSource
from etl.transforms import AliasMapper, DateNormalizer
from etl.transforms.date_contract import SourceDateProfile, uses_row_conversion

PREVIEW_ROWS = 20
MAX_PREVIEW_ROWS = 50
# The most worksheets a bound Excel scope may select (ingestion_completion).
MAX_SHEETS = 128

# Staged column -> Standard Format field. Country is never shown: a mapped file
# always declares it "not supplied".
_FIELD_FOR_COLUMN = {field.column: field.name for field in STANDARD_FIELDS}
# Interpreted (warehouse) column -> Standard Format field, for conversion issues.
_FIELD_FOR_TARGET = {
    "invoice_no": "order_id",
    "stock_code": "product_code",
    "description": "product_name",
    "quantity": "quantity",
    "unit_price": "unit_price",
    "external_customer_id": "customer_id",
}


@dataclass(frozen=True)
class SheetHeader:
    """One header. `sheet` is None for CSV. A column is None when it is blank or not
    text; `columns` is None when the header is wider than a mapping may be."""

    sheet: str | None
    columns: tuple | None
    column_count: int

    @property
    def usable(self) -> bool:
        return bool(self.columns) and all(
            type(name) is str and name.strip() for name in self.columns
        )


@dataclass(frozen=True)
class FileInspection:
    snapshot: SourceSnapshot
    sheets: tuple[SheetHeader, ...]


@dataclass(frozen=True)
class FilePreview:
    """The first rows as staged (text for CSV, cell values for XLSX) and as interpreted.

    `rows` holds one dict per row: position, status (SAFE or UNRESOLVED), values
    (Standard Format field -> staged value as text or None), interpreted values for
    a SAFE row, and issues (field and code, never a value). `interpretation_failed`
    means the profile could not interpret the rows at all.
    """

    snapshot: SourceSnapshot
    rows: tuple[dict, ...]
    safe_rows: int
    unresolved_rows: int
    interpretation_failed: bool
    # Preview rows whose order number starts with "C" (see count_prefix_c_orders).
    prefix_c_rows: int = 0


class _HeaderFound(Exception):
    def __init__(self, columns):
        super().__init__("header")
        self.columns = tuple(columns)


class _HeaderCapture:
    """Takes the place of a mapping in the bound CSV screen and stops at the raw header."""

    def check_header(self, columns):
        raise _HeaderFound(columns)


def _header(sheet, cells) -> SheetHeader:
    count = len(cells)
    if count > MAX_COLUMNS:
        return SheetHeader(sheet, None, count)
    return SheetHeader(sheet, tuple(c if type(c) is str else None for c in cells), count)


def _csv_header(stream, snapshot) -> SheetHeader:
    try:
        _check_identity(stream, snapshot, "utf-8", _HeaderCapture())
    except _HeaderFound as found:
        return _header(None, found.columns)
    raise MalformedSourceError("The CSV file has no header.")


def _xlsx_headers(stream) -> tuple[SheetHeader, ...]:
    try:
        workbook = openpyxl.load_workbook(stream, read_only=True, data_only=True)
    except _PARSER_ERRORS:
        raise MalformedSourceError("Could not parse Excel source.") from None
    with cleanup_on_exit(workbook.close):
        names = workbook.sheetnames
        if not names or len(names) > MAX_SHEETS:
            raise MalformedSourceError("The workbook has no worksheets or too many.")
        headers = []
        for name in names:
            # The bound reader's own row walk, so padding matches a real import. An
            # empty or unreadable worksheet is listed without a usable header, so the
            # other worksheets can still be selected.
            try:
                rows = ExcelSource._bound_rows(workbook[name])
                with cleanup_on_exit(rows.close):
                    first = next(rows, ())
            except (MalformedSourceError, *_PARSER_ERRORS):
                first = ()
            headers.append(_header(name, tuple(first)))
        return tuple(headers)


def inspect_file(path: Path | str, *, source_kind: str) -> FileInspection:
    """Capture the file as a snapshot and read its header or worksheet headers."""
    if source_kind not in ("CSV", "EXCEL"):
        raise ETLError("Unsupported source kind.")
    snapshot = capture_snapshot(path)
    root, publisher = _root()
    stream = _open_object(root, publisher, snapshot)
    with cleanup_on_exit(stream.close):
        if source_kind == "CSV":
            sheets = (_csv_header(stream, snapshot),)
        else:
            sheets = _xlsx_headers(stream)
    return FileInspection(snapshot, sheets)


def _text(value):
    """A staged value as JSON-safe text, or None for an empty cell."""
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if type(value) is str:
        return value
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    return str(value)


def _rows(batch, result):
    data = batch.data
    fields = [(column, _FIELD_FOR_COLUMN.get(column, column)) for column in data.columns]
    fields = [(column, field) for column, field in fields if column != "Country"]
    issues = {}
    safe = set()
    interpreted = {}
    if result is not None:
        safe = set(result.safe_positions)
        for issue in result.issues:
            issues.setdefault(issue.row.position, []).append(
                {"field": "order_datetime", "code": str(issue.code)}
            )
        for issue in result.conversion_issues:
            field = _FIELD_FOR_TARGET.get(issue.column)
            if field is not None:
                issues.setdefault(issue.row.position, []).append(
                    {"field": field, "code": str(issue.code)}
                )
        typed = result.safe_batch.data
        dates = {evidence.row.position: evidence for evidence in result.date_evidence}
        for offset, position in enumerate(result.safe_positions):
            row = typed.iloc[offset]
            evidence = dates.get(position)
            interpreted[position] = {
                "order_datetime": evidence.iso_value() if evidence is not None else None,
                "quantity": _text(row["quantity"]),
                "unit_price": _text(row["unit_price"]),
            }
    rows = []
    for position in range(len(data)):
        record = data.iloc[position]
        rows.append(
            {
                "position": position + 1,
                "status": "SAFE" if position in safe else "UNRESOLVED",
                "values": {field: _text(record[column]) for column, field in fields},
                "interpreted": interpreted.get(position),
                "issues": issues.get(position, []),
            }
        )
    return tuple(rows)


def _starts_with_c(value) -> bool:
    # BusinessRules marks an order number that starts with "C" as a cancellation
    # (the UCI convention). Leading spaces are ignored here, so the check is never
    # less strict than that rule.
    return type(value) is str and value.lstrip().startswith("C")


def count_prefix_c_orders(
    path: Path | str,
    *,
    source_kind: str,
    filename: str,
    mapping: ColumnMapping,
    sheet_names: Sequence[str] | None = None,
) -> int:
    """Rows in the whole file whose order number starts with "C", read through `mapping`.

    A shop that has not declared the "C" return convention must not have such
    order numbers: the interpretation would mark those lines as cancellations.
    Returns a count only, never a value.
    """
    if type(mapping) is not ColumnMapping:
        raise ETLError("Expected a column mapping.")
    snapshot = capture_snapshot(path)
    if source_kind == "CSV":
        opened = open_snapshot_csv(snapshot, filename=filename, batch_size=50_000, mapping=mapping)
    elif source_kind == "EXCEL":
        opened = open_snapshot_excel(
            snapshot, filename=filename, sheet_names=sheet_names, batch_size=50_000, mapping=mapping
        )
    else:
        raise ETLError("Unsupported source kind.")
    count = 0
    with opened as traversal:
        for batch in traversal:
            count += sum(1 for value in batch.data["Invoice"] if _starts_with_c(value))
    return count


def preview_file(
    path: Path | str,
    *,
    source_kind: str,
    filename: str,
    mapping: ColumnMapping,
    profile: SourceDateProfile,
    transformation_version: str,
    sheet_names: Sequence[str] | None = None,
    rows: int = PREVIEW_ROWS,
) -> FilePreview:
    """Read the first `rows` rows through `mapping` and interpret them with `profile`."""
    if type(mapping) is not ColumnMapping:
        raise ETLError("Expected a column mapping.")
    if type(profile) is not SourceDateProfile:
        raise ETLError("Expected a source date profile.")
    if type(transformation_version) is not str or not uses_row_conversion(transformation_version):
        raise ETLError("A preview needs a transformation version with per-row outcomes.")
    if type(rows) is not int or not 1 <= rows <= MAX_PREVIEW_ROWS:
        raise ETLError("Invalid preview size.")
    snapshot = capture_snapshot(path)
    if source_kind == "CSV":
        opened = open_snapshot_csv(snapshot, filename=filename, batch_size=rows, mapping=mapping)
    elif source_kind == "EXCEL":
        opened = open_snapshot_excel(
            snapshot, filename=filename, sheet_names=sheet_names, batch_size=rows, mapping=mapping
        )
    else:
        raise ETLError("Unsupported source kind.")
    with opened as traversal:
        batch = next(iter(traversal), None)
    if batch is None:
        return FilePreview(snapshot, (), 0, 0, False)
    try:
        result = DateNormalizer(profile, row_conversion=True).apply(AliasMapper().transform(batch))
    except TypeConversionError:
        result = None
    preview_rows = _rows(batch, result)
    safe = sum(1 for row in preview_rows if row["status"] == "SAFE")
    prefix_c = sum(1 for value in batch.data["Invoice"] if _starts_with_c(value))
    return FilePreview(
        snapshot, preview_rows, safe, len(preview_rows) - safe, result is None, prefix_c
    )
