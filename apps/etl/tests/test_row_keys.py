"""Duplicate-detection prerequisite row-key-v1: tests that need no database.

Evidence for docs/etl-row-key-proposal.md, acceptance criteria A1-A7. Every case
that depends on how a reader types a batch goes through the real CsvSource or
ExcelSource, and asserts that the batches really were typed as the case needs.

A8 (the full presentation files) is test_row_keys_presentation.py; the
PostgreSQL half (A7, read back through load_source_batch) is
test_row_keys_postgres.py.
"""

import copy
import csv
import decimal
import gc
import random
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal

import numpy as np
import openpyxl
import pandas as pd
import pytest

from etl import row_keys
from etl.row_keys import (
    MAX_KEYS_PER_CHUNK,
    ROW_KEY_VERSION,
    PrecisionNotice,
    ReadingNotice,
    ReadingTracker,
    RowKeyError,
    iter_row_keys,
)
from etl.serialization import encode_source_batch, fingerprint_source_batch
from etl.sources.contract import CANONICAL_COLUMNS, SourceBatch
from etl.sources.csv_source import CsvSource
from etl.sources.excel_source import ExcelSource

WHEN = datetime(2026, 12, 4, tzinfo=timezone.utc)
BASE = {
    "Invoice": "PK-1",
    "StockCode": "A",
    "Description": "Kurta",
    "Quantity": 2,
    "InvoiceDate": "2025-03-04 21:30:00",
    "Price": 1,
    "Customer ID": "C-1",
    "Country": "Pakistan",
}


def line(**changes):
    """One source row, in CANONICAL_COLUMNS order. Use Customer_ID for 'Customer ID'."""
    values = dict(BASE)
    for name, value in changes.items():
        values[name.replace("_", " ") if name == "Customer_ID" else name] = value
    return [values[column] for column in CANONICAL_COLUMNS]


@dataclass
class Result:
    keys: list  # (batch_number, RowKey), in file order
    dtypes: list  # per batch: {column: dtype name}
    notices: tuple
    precision_notices: tuple = ()

    def linked(self, a, b):
        return self.keys[a][1].digest == self.keys[b][1].digest

    def marks(self, *rows):
        return sorted({mark for row in rows for mark in self.keys[row][1].unconfirmed})

    def confirmed(self, a, b):
        return self.linked(a, b) and not self.marks(a, b)

    def dtype(self, batch, column):
        return self.dtypes[batch][column]


def collect_batches(batches, kind):
    tracker = ReadingTracker()
    keys, dtypes = [], []
    for batch in batches:
        dtypes.append({column: str(batch.data[column].dtype) for column in CANONICAL_COLUMNS})
        for chunk in iter_row_keys(batch, source_kind=kind):
            tracker.add(batch.batch_number, chunk)
            keys.extend((batch.batch_number, key) for key in chunk.keys)
    return Result(keys, dtypes, tracker.notices(), tracker.precision_notices())


def collect(source, kind):
    with source as opened:
        return collect_batches(opened.extract(), kind)


def csv_source(tmp_path, rows, batch_size):
    path = tmp_path / "sales.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(CANONICAL_COLUMNS)
        writer.writerows(rows)
    return CsvSource(path, batch_size=batch_size)


def csv_result(tmp_path, rows, batch_size):
    return collect(csv_source(tmp_path, rows, batch_size), "CSV")


def xlsx_result(tmp_path, rows, batch_size, formats=()):
    book = openpyxl.Workbook()
    book.remove(book.active)
    sheet = book.create_sheet("Sales")
    sheet.append(list(CANONICAL_COLUMNS))
    for row in rows:
        sheet.append(row)
    for row_number, column, number_format in formats:
        sheet.cell(row=row_number + 2, column=column + 1).number_format = number_format
    path = tmp_path / "sales.xlsx"
    book.save(path)
    book.close()
    return collect(ExcelSource(path, batch_size=batch_size), "EXCEL")


def frame_batch(rows, columns=CANONICAL_COLUMNS, dtypes=None, batch_number=0):
    frame = pd.DataFrame(rows, columns=list(columns))
    for column, dtype in (dtypes or {}).items():
        frame[column] = frame[column].astype(dtype)
    return SourceBatch(frame, "row-key-test", batch_number, WHEN)


def keys_of(batch, kind="EXCEL", **options):
    return [
        key for chunk in iter_row_keys(batch, source_kind=kind, **options) for key in chunk.keys
    ]


CUSTOMER = ("external_customer_id", "spelling")
STOCK = ("stock_code", "spelling")
DESCRIPTION = ("description", "spelling")
QUANTITY_PRECISION = ("quantity", "precision")


# --- A1, section 4.1: customer 13085 versus 13085.0 ---------------------------------------


def test_xlsx_13085_and_13085_point_0_are_confirmed_across_integer_and_decimal_batches(tmp_path):
    result = xlsx_result(
        tmp_path,
        [
            line(Customer_ID=13085),
            line(Customer_ID=13086),
            line(Customer_ID=13085.0),
            line(Customer_ID=None),
        ],
        batch_size=2,
    )
    assert result.dtype(0, "Customer ID") == "int64"
    assert result.dtype(1, "Customer ID") == "float64"
    assert result.confirmed(0, 2)
    assert result.notices == ()


def test_csv_13085_in_an_integer_and_a_decimal_batch_is_linked_not_confirmed(tmp_path):
    result = csv_result(
        tmp_path,
        [
            line(Customer_ID="13085"),
            line(Customer_ID="13086"),
            line(Customer_ID="13085"),
            line(Customer_ID=""),
        ],
        batch_size=2,
    )
    assert result.dtype(0, "Customer ID") == "int64"
    assert result.dtype(1, "Customer ID") == "float64"
    assert result.linked(0, 2)
    assert result.marks(0, 2) == [CUSTOMER]


def test_csv_13085_and_13085_point_0_in_one_numeric_batch_are_linked_not_confirmed(tmp_path):
    result = csv_result(tmp_path, [line(Customer_ID="13085"), line(Customer_ID="13085.0")], 2)
    assert result.dtype(0, "Customer ID") == "float64"
    assert result.linked(0, 1)
    assert result.marks(0, 1) == [CUSTOMER]


def test_csv_13085_in_text_batches_links_only_the_same_spelling(tmp_path):
    result = csv_result(
        tmp_path,
        [
            line(Customer_ID="13085"),
            line(Customer_ID="C-9"),
            line(Customer_ID="13085"),
            line(Customer_ID="13085.0"),
            line(Customer_ID="C-9"),
        ],
        batch_size=3,
    )
    assert {result.dtype(0, "Customer ID"), result.dtype(1, "Customer ID")} == {"object"}
    assert result.confirmed(0, 2)
    assert not result.linked(0, 3)


def test_csv_13085_as_text_in_one_batch_and_numeric_in_another_is_linked_not_confirmed(tmp_path):
    result = csv_result(
        tmp_path,
        [
            line(Customer_ID="13085"),
            line(Customer_ID="C-9"),
            line(Customer_ID="13085"),
            line(Customer_ID="13086"),
        ],
        batch_size=2,
    )
    assert result.dtype(0, "Customer ID") == "object"
    assert result.dtype(1, "Customer ID") == "int64"
    assert result.linked(0, 2)
    assert result.marks(0, 2) == [CUSTOMER]
    assert result.notices == ()  # text "13085" rebuilds to the same spelling


# --- A1, section 4.2: stock code 0017 versus 17 ---------------------------------------------


def test_csv_0017_and_17_in_one_numeric_batch_are_linked_not_confirmed(tmp_path):
    result = csv_result(tmp_path, [line(StockCode="0017"), line(StockCode="17")], 2)
    assert result.dtype(0, "StockCode") == "int64"
    assert result.linked(0, 1)
    assert result.marks(0, 1) == [STOCK]


def test_csv_0017_and_17_in_text_batches(tmp_path):
    result = csv_result(
        tmp_path,
        [
            line(StockCode="0017"),
            line(StockCode="17"),
            line(StockCode="0017"),
            line(StockCode="85123A"),
        ],
        batch_size=4,
    )
    assert result.dtype(0, "StockCode") == "object"
    assert not result.linked(0, 1)
    assert result.confirmed(0, 2)


def test_csv_0017_text_against_0017_read_as_a_number_is_not_linked_and_gets_a_notice(tmp_path):
    result = csv_result(
        tmp_path,
        [
            line(StockCode="0017"),
            line(StockCode="85123A"),
            line(StockCode="0017"),
            line(StockCode="18"),
        ],
        batch_size=2,
    )
    assert result.dtype(0, "StockCode") == "object"
    assert result.dtype(1, "StockCode") == "int64"
    assert not result.linked(0, 2)
    assert result.notices == (
        ReadingNotice("stock_code", text_batches=(0,), number_batches=(1,), boolean_batches=()),
    )


def test_csv_17_as_text_and_17_as_a_number_is_linked_not_confirmed(tmp_path):
    result = csv_result(
        tmp_path,
        [
            line(StockCode="17"),
            line(StockCode="85123A"),
            line(StockCode="17"),
            line(StockCode="18"),
        ],
        batch_size=2,
    )
    assert result.dtype(1, "StockCode") == "int64"
    assert result.linked(0, 2)
    assert result.marks(0, 2) == [STOCK]
    assert result.notices == ()


def test_xlsx_text_0017_and_number_17_formatted_0000_are_not_linked(tmp_path):
    result = xlsx_result(
        tmp_path, [line(StockCode="0017"), line(StockCode=17)], 2, formats=[(1, 1, "0000")]
    )
    assert not result.linked(0, 1)
    assert result.marks(0, 1) == []


# --- A2, section 4.3: TRUE versus true --------------------------------------------------------


def test_csv_true_and_TRUE_in_one_boolean_batch_are_linked_not_confirmed(tmp_path):
    result = csv_result(tmp_path, [line(Description="TRUE"), line(Description="true")], 2)
    assert result.dtype(0, "Description") == "bool"
    assert result.linked(0, 1)
    assert result.marks(0, 1) == [DESCRIPTION]


def test_csv_true_and_TRUE_in_text_batches_are_not_linked(tmp_path):
    result = csv_result(
        tmp_path, [line(Description="TRUE"), line(Description="true"), line(Description="Kurta")], 3
    )
    assert result.dtype(0, "Description") == "object"
    assert not result.linked(0, 1)


def test_csv_boolean_batch_against_text_batch(tmp_path):
    result = csv_result(
        tmp_path,
        [
            line(Description="TRUE"),
            line(Description="true"),
            line(Description="TRUE"),
            line(Description="Kurta"),
            line(Description="true"),
            line(Description="TRUE"),
        ],
        batch_size=3,
    )
    assert result.dtype(0, "Description") == "bool"
    assert result.dtype(1, "Description") == "object"
    # TRUE read as a boolean, against TRUE kept as text: linked, not confirmed.
    assert result.linked(0, 5)
    assert result.marks(0, 5) == [DESCRIPTION]
    # true read as a boolean, against true kept as text: not linked, and the notice says so.
    assert not result.linked(1, 4)
    assert result.notices == (
        ReadingNotice("description", text_batches=(1,), number_batches=(), boolean_batches=(0,)),
    )


def test_xlsx_boolean_against_text_true_and_boolean_in_two_batches(tmp_path):
    result = xlsx_result(
        tmp_path, [line(Description=True), line(Description="TRUE"), line(Description=True)], 2
    )
    assert not result.linked(0, 1)
    assert result.confirmed(0, 2)
    assert result.notices == ()


# --- A3, section 4.4: quantity 9007199254740993 ---------------------------------------------

BIG = "9007199254740993"


def test_csv_big_quantity_across_integer_decimal_and_text_batches(tmp_path):
    result = csv_result(
        tmp_path,
        [
            line(Quantity=BIG),
            line(Quantity="3"),
            line(Quantity=BIG),
            line(Quantity="1.5"),
            line(Quantity=BIG),
            line(Quantity="two"),
        ],
        batch_size=2,
    )
    assert result.dtype(0, "Quantity") == "int64"
    assert result.dtype(1, "Quantity") == "float64"
    assert result.dtype(2, "Quantity") == "object"
    for a, b in [(0, 2), (2, 4), (0, 4)]:
        assert result.linked(a, b)
        assert result.marks(a, b) == [QUANTITY_PRECISION]


def test_csv_big_quantity_and_its_neighbour_in_one_decimal_batch_are_not_confirmed(tmp_path):
    result = csv_result(
        tmp_path, [line(Quantity=BIG), line(Quantity="9007199254740992"), line(Quantity="1.5")], 3
    )
    assert result.dtype(0, "Quantity") == "float64"
    assert result.linked(0, 1)
    assert result.marks(0, 1) == [QUANTITY_PRECISION]


def test_csv_big_quantity_and_its_neighbour_exact_in_an_integer_batch_are_not_confirmed(tmp_path):
    result = csv_result(tmp_path, [line(Quantity=BIG), line(Quantity="9007199254740992")], 2)
    assert result.dtype(0, "Quantity") == "int64"
    # Both exact, and still compared at 15 significant digits: linked, never confirmed.
    assert result.linked(0, 1)
    assert result.marks(0, 1) == [QUANTITY_PRECISION]


def test_xlsx_numbers_above_15_significant_digits_are_never_confirmed(tmp_path):
    result = xlsx_result(
        tmp_path,
        [line(Quantity=int(BIG)), line(Quantity=int(BIG)), line(Customer_ID=1234567890123456)],
        batch_size=3,
    )
    assert result.linked(0, 1)
    assert result.marks(0, 1) == [QUANTITY_PRECISION]
    assert ("external_customer_id", "precision") in result.marks(2)


def test_csv_16_digit_customer_id_across_integer_and_decimal_batches(tmp_path):
    long_id = "1234567890123456"
    result = csv_result(
        tmp_path,
        [
            line(Customer_ID=long_id),
            line(Customer_ID="13085"),
            line(Customer_ID=long_id),
            line(Customer_ID=""),
        ],
        batch_size=2,
    )
    assert result.dtype(0, "Customer ID") == "int64"
    assert result.dtype(1, "Customer ID") == "float64"
    assert result.linked(0, 2)
    assert result.marks(0, 2) == [("external_customer_id", "precision"), CUSTOMER]


def test_csv_16_digit_customer_id_as_text_against_a_number_gets_a_notice(tmp_path):
    long_id = "1234567890123456"
    result = csv_result(
        tmp_path,
        [
            line(Customer_ID=long_id),
            line(Customer_ID="C-9"),
            line(Customer_ID=long_id),
            line(Customer_ID="13085"),
        ],
        batch_size=2,
    )
    # A customer ID is a label: kept as text it keeps all 16 digits, read as a number
    # it is compared at 15. The keys differ, and the notice names the field.
    assert not result.linked(0, 2)
    assert result.notices == (
        ReadingNotice(
            "external_customer_id", text_batches=(0,), number_batches=(1,), boolean_batches=()
        ),
    )


def test_csv_digits_lost_in_a_decimal_batch_beyond_2_to_the_53_are_marked(tmp_path):
    # 10000000000000001 reads as the decimal 1e16, which has one significant digit.
    result = csv_result(
        tmp_path,
        [
            line(Quantity="10000000000000001"),
            line(Quantity="10000000000000000"),
            line(Quantity="1.5"),
        ],
        batch_size=3,
    )
    assert result.dtype(0, "Quantity") == "float64"
    assert result.linked(0, 1)
    assert result.marks(0, 1) == [QUANTITY_PRECISION]


# --- A4: the 50,000-key cap and the 120,000-row batch --------------------------------------


def big_csv(tmp_path, rows=120_000):
    path = tmp_path / "big.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(CANONICAL_COLUMNS)
        for position in range(rows):
            invoice = "PK-REPEAT" if position in (49_999, 50_000) else f"PK-{position}"
            writer.writerow(line(Invoice=invoice))
    return path


def test_a_120000_row_batch_gives_three_chunks_and_links_across_the_chunk_boundary(tmp_path):
    with CsvSource(big_csv(tmp_path), batch_size=120_000) as source:
        (batch,) = list(source.extract())
    assert len(batch) == 120_000
    shapes, positions, digests = [], [], {}
    for chunk in iter_row_keys(batch, source_kind="CSV"):
        shapes.append((chunk.start, chunk.stop, len(chunk.keys)))
        positions.extend(key.position for key in chunk.keys)
        digests.update({key.position: key.digest for key in chunk.keys if key.position in WATCH})
    assert shapes == [(0, 50_000, 50_000), (50_000, 100_000, 50_000), (100_000, 120_000, 20_000)]
    assert positions == list(range(120_000))
    assert digests[49_999] == digests[50_000]  # the repeat across the chunk boundary
    assert digests[49_998] != digests[49_999]
    assert digests[99_999] != digests[100_000]


WATCH = {49_998, 49_999, 50_000, 99_999, 100_000}


def live_row_keys():
    return sum(isinstance(item, row_keys.RowKey) for item in gc.get_objects())


def test_no_more_than_one_chunk_of_keys_is_alive_while_the_next_is_built(monkeypatch):
    batch = frame_batch([line(Invoice=f"PK-{n}") for n in range(10)])
    original = row_keys._chunk
    alive_at_build = []

    def counted(*args):
        alive_at_build.append(live_row_keys())
        return original(*args)

    monkeypatch.setattr(row_keys, "_chunk", counted)
    gc.collect()
    baseline = live_row_keys()
    largest = 0
    for chunk in iter_row_keys(batch, source_kind="EXCEL", chunk_size=4):
        # The usual loop keeps `chunk` bound while the next chunk is built.
        largest = max(largest, live_row_keys() - baseline)
        assert [key.position for key in chunk.keys] == list(range(chunk.start, chunk.stop))
    assert [alive - baseline for alive in alive_at_build] == [0, 0, 0]
    assert largest == 4


def test_a_chunk_is_released_when_the_next_is_requested_or_the_batch_ends():
    batch = frame_batch([line(Invoice=f"PK-{n}") for n in range(5)])
    chunks = iter_row_keys(batch, source_kind="CSV", chunk_size=2)
    first = next(chunks)
    assert not first.released and len(first.keys) == 2
    second = next(chunks)
    assert first.released and not second.released
    with pytest.raises(RowKeyError):
        first.keys  # noqa: B018 - reading a released chunk must fail
    assert (first.start, first.stop) == (0, 2)
    assert first.readings == second.readings  # readings stay after release
    last = next(chunks)
    with pytest.raises(StopIteration):
        next(chunks)
    assert last.released and second.released
    collected = list(iter_row_keys(batch, source_kind="CSV", chunk_size=2))
    assert len(collected) == 3 and all(chunk.released for chunk in collected)


def test_closing_the_iterator_releases_the_current_chunk():
    chunks = iter_row_keys(frame_batch([line()] * 3), source_kind="EXCEL", chunk_size=2)
    current = next(chunks)
    chunks.close()
    assert current.released


def test_chunks_are_computed_only_when_requested(monkeypatch):
    batch = frame_batch([line(Invoice=f"PK-{n}") for n in range(7)])
    built = []
    original = row_keys._chunk

    def counted(batch, csv, columns, start, stop):
        built.append((start, stop))
        return original(batch, csv, columns, start, stop)

    monkeypatch.setattr(row_keys, "_chunk", counted)
    chunks = iter_row_keys(batch, source_kind="EXCEL", chunk_size=3)
    assert built == []
    assert next(chunks).stop == 3
    assert built == [(0, 3)]
    assert next(chunks).stop == 6
    assert built == [(0, 3), (3, 6)]
    assert [chunk.stop for chunk in chunks] == [7]
    assert built == [(0, 3), (3, 6), (6, 7)]


@pytest.mark.parametrize(
    ("chunk_size", "error"),
    [
        (50_001, ValueError),
        (0, ValueError),
        (-1, ValueError),
        (True, TypeError),
        (1.0, TypeError),
        ("10", TypeError),
        (None, TypeError),
    ],
)
def test_bad_chunk_sizes_are_refused_before_any_key_is_computed(monkeypatch, chunk_size, error):
    def never(*args, **kwargs):
        raise AssertionError("a key was computed")

    monkeypatch.setattr(row_keys, "_chunk", never)
    monkeypatch.setattr(row_keys, "_cell", never)
    with pytest.raises(error):
        iter_row_keys(frame_batch([line()]), source_kind="CSV", chunk_size=chunk_size)


@pytest.mark.parametrize("kind", ["csv", "XLSX", "POSTGRESQL", "", None, b"CSV"])
def test_other_source_kinds_are_refused(kind):
    with pytest.raises(ValueError):
        iter_row_keys(frame_batch([line()]), source_kind=kind)


def test_the_batch_must_be_a_source_batch():
    with pytest.raises(TypeError):
        iter_row_keys(pd.DataFrame([line()], columns=list(CANONICAL_COLUMNS)), source_kind="CSV")


def test_the_largest_allowed_chunk_and_an_empty_batch():
    assert MAX_KEYS_PER_CHUNK == 50_000
    assert ROW_KEY_VERSION == "row-key-v1"
    assert len(keys_of(frame_batch([line()] * 3), chunk_size=50_000)) == 3
    empty = frame_batch([])
    assert list(iter_row_keys(empty, source_kind="CSV")) == []


# --- A5: XLSX keys do not depend on storage --------------------------------------------------


def test_xlsx_keys_are_identical_across_storage():
    stamp = datetime(2025, 3, 4, 21, 30)
    variants = [
        (13085, 2, 6.95, stamp),
        (13085.0, 2.0, 6.95, pd.Timestamp(stamp)),
        (np.int64(13085), np.int64(2), np.float64(6.95), np.datetime64(stamp, "ns")),
        (np.float64(13085.0), np.float64(2.0), Decimal("6.95"), pd.Timestamp(stamp)),
        (Decimal("13085"), Decimal("2.00"), Decimal("6.9500"), stamp),
    ]
    digests = set()
    for customer, quantity, price, when in variants:
        rows = [line(Customer_ID=customer, Quantity=quantity, Price=price, InvoiceDate=when)]
        (key,) = keys_of(frame_batch(rows, dtypes={"Invoice": object}))
        assert key.unconfirmed == ()
        digests.add(key.digest)
    for dtype in ("int64", "float64", "Int64", "Float64", object):
        frame_rows = [line(Customer_ID=13085, Quantity=2, Price=6.95, InvoiceDate=stamp)]
        (key,) = keys_of(frame_batch(frame_rows, dtypes={"Customer ID": dtype}))
        digests.add(key.digest)
    assert len(digests) == 1


def test_xlsx_datetime_storage_and_dates_are_kept_apart():
    stamp = datetime(2025, 3, 4)
    by_storage = [
        keys_of(frame_batch([line(InvoiceDate=stamp)], dtypes={"InvoiceDate": object}))[0],
        keys_of(frame_batch([line(InvoiceDate=stamp)], dtypes={"InvoiceDate": "datetime64[ns]"}))[
            0
        ],
        keys_of(frame_batch([line(InvoiceDate=stamp)], dtypes={"InvoiceDate": "datetime64[s]"}))[0],
    ]
    assert len({key.digest for key in by_storage}) == 1
    (as_date,) = keys_of(frame_batch([line(InvoiceDate=date(2025, 3, 4))]))
    assert as_date.digest != by_storage[0].digest
    aware = pd.Timestamp(stamp, tz="Asia/Karachi")
    (zoned,) = keys_of(frame_batch([line(InvoiceDate=aware)]))
    assert zoned.digest != by_storage[0].digest


def test_xlsx_text_and_number_and_boolean_stay_apart():
    digests = {
        keys_of(frame_batch([line(StockCode=value)], dtypes={"StockCode": object}))[0].digest
        for value in ("17", 17, "TRUE", True, "1", 1)
    }
    assert len(digests) == 6


def test_a_narrow_float_is_marked_beyond_its_own_precision():
    def key(value, column="Customer ID"):
        batch = frame_batch([line()], dtypes={column: object})
        batch.data.at[0, column] = value  # an object cell keeps the NumPy scalar as it is
        assert type(batch.data[column].to_numpy()[0]) is type(value)
        return keys_of(batch)[0]

    # float32 keeps about 7 digits: 123456789 is stored as 123456792.
    assert key(np.float32(123456789)).unconfirmed == (("external_customer_id", "precision"),)
    assert key(np.float32(6.95)).unconfirmed == ()
    assert key(np.float32(6.95)).digest == key(6.95).digest
    assert key(np.float32(123456789), "Quantity").unconfirmed == (("quantity", "precision"),)
    assert key(np.float32(16777217), "Quantity").unconfirmed == (("quantity", "precision"),)


# --- Python's decimal settings never change a key ----------------------------------------

DECIMAL_CASES = [
    line(Quantity=9007199254740993, Customer_ID=1234567890123456, Price=Decimal("6.9500")),
    line(Quantity="02", Customer_ID=13085.0, Price="1350.00"),
    line(Quantity=2.5, Customer_ID=Decimal("12345678901234567890.5"), Price=0.1),
    line(Quantity=np.float64(1e16), Customer_ID=-0.0, Price=np.float32(6.95)),
    line(Quantity="10000000000000001", Customer_ID=float("inf"), Price="1e400"),
]
CONTEXTS = [
    dict(prec=3),
    dict(prec=10, rounding=decimal.ROUND_DOWN),
    dict(prec=28, rounding=decimal.ROUND_UP),
    dict(prec=50, rounding=decimal.ROUND_FLOOR),
    dict(prec=28, traps=[decimal.Inexact, decimal.Rounded, decimal.InvalidOperation]),
    dict(prec=28, Emax=10, Emin=-10),
]


def all_keys(kind):
    batch = frame_batch(DECIMAL_CASES, dtypes={c: object for c in CANONICAL_COLUMNS})
    return [(key.digest, key.unconfirmed) for key in keys_of(batch, kind)]


@pytest.mark.parametrize("kind", ["CSV", "EXCEL"])
@pytest.mark.parametrize("settings", CONTEXTS, ids=lambda settings: str(sorted(settings)))
def test_decimal_settings_change_no_key_and_no_mark(kind, settings):
    expected = all_keys(kind)
    with decimal.localcontext(**settings):
        assert all_keys(kind) == expected


def test_a_changed_decimal_default_context_changes_no_key(monkeypatch):
    expected = all_keys("CSV")
    monkeypatch.setattr(decimal.DefaultContext, "prec", 4)
    monkeypatch.setattr(decimal.DefaultContext, "rounding", decimal.ROUND_DOWN)
    with decimal.localcontext(decimal.Context(prec=4, rounding=decimal.ROUND_DOWN)):
        assert all_keys("CSV") == expected


def test_the_key_settings_do_not_leak_to_the_caller():
    with decimal.localcontext(prec=7, rounding=decimal.ROUND_DOWN) as mine:
        all_keys("CSV")
        assert decimal.getcontext() is mine
        assert (mine.prec, mine.rounding) == (7, decimal.ROUND_DOWN)


def oracle_15(number):
    """Decimal's own half-even rounding to 15 digits, under an explicit context."""
    if not number:
        return "0"
    rounded = decimal.Context(prec=15, rounding=decimal.ROUND_HALF_EVEN).plus(number)
    text = format(rounded, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def test_15_digit_rounding_matches_decimal_half_even_on_exact_integers():
    special = [
        "1234567890123455",
        "1234567890123465",
        "-1234567890123465",
        "999999999999999.5",
        "0.1000000000000000055511151231257827",
        "9007199254740993",
        "1E+20",
        "1.5E-20",
        "123456789012345",
        "-0.00000000001234567890123456",
        "0",
        "-0",
        "0E+5",
        "100",
    ]
    generator = random.Random(20261204)
    randoms = []
    for _ in range(2000):
        sign = generator.choice("-+")
        coefficient = generator.randrange(1, 10**25)
        randoms.append(Decimal(f"{sign}{coefficient}E{generator.randrange(-30, 30)}"))
    for number in [Decimal(text) for text in special] + randoms:
        text, lost = row_keys._at_15_digits(number)
        assert text == oracle_15(number), number
        _, coefficient, exponent = row_keys._stripped(number)
        digits = len(str(coefficient)) if coefficient else 0
        assert lost == (digits > 15 or abs(number) >= 2**53), number


# --- The precision notice: CSV amounts read as binary floats -------------------------------


def test_a_csv_amount_read_as_a_float_gets_a_precision_notice(tmp_path):
    # 6.9500000000000001 has 17 significant digits; pandas reads it as the float 6.95.
    result = csv_result(
        tmp_path,
        [line(Price="6.9500000000000001"), line(Price="6.95"), line(Price="7"), line(Price="8")],
        batch_size=2,
    )
    assert result.dtype(0, "Price") == "float64"
    assert result.dtype(1, "Price") == "int64"
    # Equal to 15 significant digits, so the keys agree; the notice keeps it from being silent.
    assert result.confirmed(0, 1)
    assert result.precision_notices == (PrecisionNotice("unit_price", batches=(0,)),)
    assert result.notices == ()


def test_no_precision_notice_for_exact_readings(tmp_path):
    csv_text = csv_result(
        tmp_path, [line(Price="6.95", Quantity="2"), line(Price="free", Quantity="two")], 2
    )
    assert csv_text.dtype(0, "Price") == "object"
    assert csv_text.precision_notices == ()
    xlsx = xlsx_result(tmp_path, [line(Price=6.95, Quantity=2.0), line(Price=6.95)], 2)
    assert xlsx.precision_notices == ()


@pytest.mark.parametrize(
    ("column", "field"), [("Customer_ID", "external_customer_id"), ("Invoice", "invoice_no")]
)
def test_a_long_identifier_read_as_a_float_in_one_batch_gets_a_precision_notice(
    tmp_path, column, field
):
    long_id = "72057594037927945"  # 17 digits; the float reading is 72057594037927952
    result = csv_result(
        tmp_path,
        [
            line(**{column: long_id}),
            line(**{column: "1"}),
            line(**{column: long_id}),
            line(**{column: ""}),
        ],
        batch_size=2,
    )
    source_column = column.replace("_", " ")
    assert result.dtype(0, source_column) == "int64"
    assert result.dtype(1, source_column) == "float64"
    # The silent miss: two otherwise identical sales get different keys...
    assert not result.linked(0, 2)
    # ...both sales are kept with their existing keys and marks...
    assert len(result.keys) == 4
    assert result.marks(0) == result.marks(2) == [(field, "precision"), (field, "spelling")]
    # ...and the notice now names the field and the float batch.
    assert result.precision_notices == (PrecisionNotice(field, batches=(1,)),)
    assert result.notices == ()


def exact_customer_workbook(tmp_path):
    digits = "72057594037927945"
    exact_id = int(digits)
    column = CANONICAL_COLUMNS.index("Customer ID") + 1
    path = tmp_path / "exact-customer-id.xlsx"
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(list(CANONICAL_COLUMNS))
    for value in (digits, 1, digits, None):
        sheet.append(line(Customer_ID=value))
        if value == digits:
            # Write the exact integer token to a numeric cell. Passing a Python
            # integer to the writer would round it before ExcelSource reads it.
            sheet.cell(sheet.max_row, column).data_type = "n"
    book.save(path)
    book.close()

    # Verify both original cells before pandas infers a dtype for either batch.
    stored = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        cells = stored.active.iter_rows(min_row=2, min_col=column, max_col=column, values_only=True)
        assert [value for (value,) in cells] == [exact_id, 1, exact_id, None]
    finally:
        stored.close()
    return path


class TestRowKeyReviewRegressions:
    def test_blank_csv_customer_key_survives_unsigned_integer_inference(self, tmp_path):
        rows = [line(Customer_ID=value) for value in (str(2**63), "", "C-1", "")]
        with csv_source(tmp_path, rows, batch_size=2) as source:
            first, second = source.extract()

        # An unsigned integer beside a blank can make pandas keep both as text.
        assert first.data["Customer ID"].tolist() == [str(2**63), ""]
        assert second.data["Customer ID"].iloc[0] == "C-1"
        assert pd.isna(second.data["Customer ID"].iloc[1])

        result = collect_batches((first, second), "CSV")
        assert result.confirmed(1, 3), "K3 gives both blank customer IDs the same missing value"

    def test_csv_stock_code_rounded_to_zero_gets_a_reading_notice(self, tmp_path):
        code = "0.00000000000000001"
        rows = [line(StockCode=value) for value in (code, "SKU-X", code, "2")]
        with csv_source(tmp_path, rows, batch_size=2) as source:
            first, second = source.extract()

        assert first.data["StockCode"].iloc[0] == code
        assert second.data["StockCode"].dtype == np.dtype("float64")
        assert second.data["StockCode"].iloc[0] == 0.0

        result = collect_batches((first, second), "CSV")
        assert not result.linked(0, 2)
        assert result.notices == (
            ReadingNotice("stock_code", text_batches=(0,), number_batches=(1,), boolean_batches=()),
        )

    def test_xlsx_integer_customer_id_promoted_to_float_gets_a_precision_notice(self, tmp_path):
        exact_id = 72057594037927945
        path = exact_customer_workbook(tmp_path)
        with ExcelSource(path, batch_size=2) as source:
            first, second = source.extract()
        assert first.data["Customer ID"].dtype == np.dtype("int64")
        assert int(first.data["Customer ID"].iloc[0]) == exact_id
        assert second.data["Customer ID"].dtype == np.dtype("float64")
        assert int(second.data["Customer ID"].iloc[0]) == 72057594037927952

        result = collect_batches((first, second), "EXCEL")
        assert not result.linked(0, 2)
        assert result.precision_notices == (PrecisionNotice("external_customer_id", batches=(1,)),)

    @pytest.mark.parametrize("marker", ["NA", "null"])
    def test_csv_default_missing_spellings_match_the_staged_null(self, tmp_path, marker):
        rows = [line(Customer_ID=value) for value in (str(2**63), marker, "C-1", marker)]
        with csv_source(tmp_path, rows, batch_size=2) as source:
            first, second = source.extract()
        assert first.data["Customer ID"].iloc[1] == marker
        assert pd.isna(second.data["Customer ID"].iloc[1])
        assert collect_batches((first, second), "CSV").confirmed(1, 3)

    def test_missing_spellings_preserve_csv_whitespace_and_xlsx_text(self):
        rows = [line(Customer_ID=value) for value in (None, "NA", " NA ", "null")]
        batch = frame_batch(rows, dtypes={"Customer ID": object})
        csv_result = collect_batches([batch], "CSV")
        assert csv_result.confirmed(0, 1) and csv_result.confirmed(0, 3)
        assert not csv_result.linked(0, 2)
        excel_result = collect_batches([batch], "EXCEL")
        assert len({key.digest for _, key in excel_result.keys}) == 4

    def test_rejected_csv_float_amount_still_gets_a_precision_notice(self, tmp_path):
        result = csv_result(tmp_path, [line(Price="1.23456"), line(Price="2.34567")], 2)
        assert result.dtype(0, "Price") == "float64"
        assert result.marks(0, 1) == [("unit_price", "spelling")]
        assert result.precision_notices == (PrecisionNotice("unit_price", batches=(0,)),)

    @pytest.mark.parametrize(
        ("words", "typed", "notice"),
        [
            (("0017", "SKU"), ("True", "False"), ()),
            (("true", "SKU"), ("17", "18"), (ReadingNotice("stock_code", (0,), (), (2,)),)),
            (
                ("0017", "SKU"),
                ("17", "18"),
                (ReadingNotice("stock_code", (0,), (1,), ()),),
            ),
        ],
    )
    def test_reading_notice_names_only_compatible_batches(self, tmp_path, words, typed, notice):
        # Batch 2 always holds booleans. It cannot support a numeric spelling notice.
        rows = [line(StockCode=value) for value in (*words, *typed, "TRUE", "FALSE")]
        result = csv_result(tmp_path, rows, 2)
        assert result.dtype(0, "StockCode") == "object"
        assert result.dtype(1, "StockCode") == ("bool" if typed[0] == "True" else "int64")
        assert result.dtype(2, "StockCode") == "bool"
        assert result.notices == notice


def test_a_float_label_is_never_confirmed_so_needs_no_precision_notice(tmp_path):
    result = csv_result(tmp_path, [line(Customer_ID="13085"), line(Customer_ID="")], 2)
    assert result.dtype(0, "Customer ID") == "float64"
    assert result.precision_notices == ()
    assert result.marks(0) == [CUSTOMER]


# --- A6: amounts ---------------------------------------------------------------------------


def test_amounts_compare_as_amounts():
    quantities = ["2", "02", 2, 2.0, np.int64(2), np.float64(2.0), " 2", "2.0", Decimal("2.000")]
    digests = {
        keys_of(frame_batch([line(Quantity=q)], dtypes={"Quantity": object}), "CSV")[0].digest
        for q in quantities
    }
    assert len(digests) == 1
    prices = ["1350", "1350.00", 1350, 1350.0, Decimal("1350.0000")]
    digests = {
        keys_of(frame_batch([line(Price=p)], dtypes={"Price": object}), "CSV")[0].digest
        for p in prices
    }
    assert len(digests) == 1


def test_amount_keys_carry_no_spelling_mark():
    for kind in ("CSV", "EXCEL"):
        (key,) = keys_of(frame_batch([line(Quantity=2, Price=6.95)]), kind)
        assert key.unconfirmed == ()


def test_an_unreadable_amount_compares_by_its_exact_text():
    def key(quantity, kind="CSV"):
        return keys_of(frame_batch([line(Quantity=quantity)], dtypes={"Quantity": object}), kind)[0]

    assert key("two").digest == key("two").digest
    assert key("two").digest != key("Two").digest
    assert key("2.5").digest != key("2.50").digest
    # A fraction read as a number falls back to the label rule: same text, not confirmed.
    assert key("2.5").digest == key(2.5).digest
    assert key(2.5).unconfirmed == (("quantity", "spelling"),)
    assert key(2.5, "EXCEL").unconfirmed == ()
    assert key(2.5, "EXCEL").digest != key("2.5", "EXCEL").digest


def test_a_boolean_is_never_an_amount(tmp_path):
    def key(quantity, kind):
        return keys_of(frame_batch([line(Quantity=quantity)], dtypes={"Quantity": object}), kind)[0]

    for kind in ("CSV", "EXCEL"):
        assert key(True, kind).digest != key(1, kind).digest
        assert key(np.bool_(True), kind).digest == key(True, kind).digest
    assert key(True, "CSV").unconfirmed == (("quantity", "spelling"),)
    result = csv_result(
        tmp_path, [line(Quantity="TRUE"), line(Quantity="TRUE"), line(Quantity="1")], 2
    )
    assert result.dtype(0, "Quantity") == "bool"
    assert result.linked(0, 1)
    assert not result.linked(0, 2)


# --- Missing values, text and unsupported types ---------------------------------------------


def test_every_missing_marker_is_one_no_value_and_blank_text_is_not_missing():
    missing = [
        None,
        np.nan,
        float("nan"),
        pd.NA,
        pd.NaT,
        Decimal("NaN"),
        np.datetime64("NaT", "ns"),
    ]
    digests = {
        keys_of(frame_batch([line(Customer_ID=value)], dtypes={"Customer ID": object}))[0].digest
        for value in missing
    }
    assert len(digests) == 1
    (blank,) = keys_of(frame_batch([line(Customer_ID="   ")]))
    (empty,) = keys_of(frame_batch([line(Customer_ID="")]))
    assert len(digests | {blank.digest, empty.digest}) == 3


def test_text_is_compared_letter_for_letter():
    def key(description):
        return keys_of(frame_batch([line(Description=description)]), "CSV")[0].digest

    assert key("Kurta") != key("kurta")
    assert key("Kurta") != key("Kurta ")
    assert key("ﬁ") != key("fi")
    assert key("\ud800") == key("\ud800")  # a lone surrogate is hashed without error


def test_a_repeated_canonical_column_is_refused_before_any_key_is_computed():
    batch = frame_batch([line()])
    batch.data.insert(8, "Country", "Pakistan", allow_duplicates=True)
    with pytest.raises(RowKeyError):
        iter_row_keys(batch, source_kind="CSV")


def test_an_unsupported_staged_type_is_refused():
    with pytest.raises(RowKeyError):
        keys_of(frame_batch([line(Description=["a", "list"])]))


def test_the_digest_is_the_documented_sha256():
    import hashlib
    import json

    (key,) = keys_of(frame_batch([line()], dtypes={"Quantity": object}), "EXCEL")
    forms = [
        ["text", "PK-1"],
        ["text", "A"],
        ["text", "Kurta"],
        ["amount", "2"],
        ["text", "2025-03-04 21:30:00"],
        ["amount", "1"],
        ["text", "C-1"],
        ["text", "Pakistan"],
    ]
    payload = json.dumps(["row-key-v1", forms], ensure_ascii=True, separators=(",", ":"))
    assert key.digest == hashlib.sha256(payload.encode("ascii")).digest()
    assert len(key.digest) == 32


# --- The notice ------------------------------------------------------------------------------


def test_xlsx_never_reports_readings(tmp_path):
    result = xlsx_result(tmp_path, [line(StockCode="0017"), line(StockCode=17)], 1)
    assert result.notices == ()


def test_a_mixed_csv_column_within_one_batch_gets_a_notice():
    batch = frame_batch(
        [line(StockCode="0017"), line(StockCode=np.int64(17))], dtypes={"StockCode": object}
    )
    tracker = ReadingTracker()
    for chunk in iter_row_keys(batch, source_kind="CSV"):
        tracker.add(0, chunk)
    assert tracker.notices() == (
        ReadingNotice("stock_code", text_batches=(0,), number_batches=(0,), boolean_batches=()),
    )


def test_text_that_cannot_be_read_as_a_number_gives_no_notice(tmp_path):
    result = csv_result(
        tmp_path,
        [
            line(StockCode="85123A"),
            line(StockCode="17"),
            line(StockCode="18"),
            line(StockCode="19"),
        ],
        batch_size=2,
    )
    assert result.dtype(0, "StockCode") == "object"
    assert result.dtype(1, "StockCode") == "int64"
    assert result.notices == ()


def test_an_unreadable_amount_text_that_a_number_reading_would_change_gets_a_notice(tmp_path):
    result = csv_result(
        tmp_path,
        [
            line(Quantity="2.00000000000000000001"),
            line(Quantity="two"),
            line(Quantity="2.00000000000000000001"),
            line(Quantity="3"),
        ],
        batch_size=2,
    )
    assert result.dtype(0, "Quantity") == "object"
    assert result.dtype(1, "Quantity") == "float64"
    assert not result.linked(0, 2)
    assert [notice.field for notice in result.notices] == ["quantity"]


def test_the_tracker_checks_its_batch_number():
    with pytest.raises(TypeError):
        ReadingTracker().add(True, next(iter_row_keys(frame_batch([line()]), source_kind="CSV")))


# --- A7: nothing changes -------------------------------------------------------------------


def test_the_batch_is_left_unchanged(tmp_path):
    rows = [line(StockCode="0017", Quantity="2", Customer_ID=""), line(Description="TRUE")]
    path = tmp_path / "s.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows([CANONICAL_COLUMNS, *rows])
    with CsvSource(path, batch_size=10) as source:
        (batch,) = list(source.extract())
    before_frame = batch.data.copy(deep=True)
    before_payload = copy.deepcopy(encode_source_batch(batch))
    before_fingerprint = fingerprint_source_batch(batch)
    for _ in iter_row_keys(batch, source_kind="CSV", chunk_size=1):
        pass
    pd.testing.assert_frame_equal(batch.data, before_frame, check_exact=True)
    assert list(batch.data.dtypes) == list(before_frame.dtypes)
    assert batch.data.index.equals(before_frame.index)
    assert encode_source_batch(batch) == before_payload
    assert fingerprint_source_batch(batch) == before_fingerprint
