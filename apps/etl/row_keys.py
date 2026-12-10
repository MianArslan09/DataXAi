"""Batch-independent row keys for possible-duplicate detection (``row-key-v1``).

Read-only. This module computes, for every row of one staged SourceBatch, a
32-byte key from its staged values. Volume 5 compares keys across batches
and reports readings that can hide a repeat.
It writes nothing, touches no database and never modifies the batch.

Rule (design: docs/etl-row-key-proposal.md, Draft 2, decision K1):

* Amounts (``Quantity``, ``Price``) compare by the amount the accepted
  converters read (``2`` = ``2.0`` = ``"02"``). A boolean is never an amount.
  An amount the converter cannot read is compared like a label.
* Labels (the other six fields) compare by spelling. Missing values compare as
  one "no value". XLSX numbers and booleans are real cell values; a CSV number
  or boolean is pandas' reading of some text, so it is rebuilt as text and
  marked "spelling".
* Every number is compared at 15 significant digits. A number with more digits,
  or a magnitude at or beyond 2**53, is marked "precision". This arithmetic is
  done on exact integers, so Python's decimal context (precision, rounding,
  traps) never changes a key or a mark; the converters are also called under
  Python's documented default context.

A key with no mark is a repeat confirmed from staged data. A key with a mark is
a repeat staged data cannot confirm; the mark names the field and the reason.

ReadingTracker reports field and batch numbers for two limits of staged data:

* A CSV reading notice pairs text susceptible to respelling or parser rounding
  with a numeric or boolean reading of the corresponding kind.
* A precision notice covers CSV amounts staged as floats and precision-marked
  floats in either source. Digits lost during reading cannot be recovered.

Working-set cap: keys are produced lazily in chunks of at most 50,000
(``MAX_KEYS_PER_CHUNK``, the SRS ``DUPLICATE_KEY_CHUNK``). A chunk's keys are
released when the next chunk is requested, when the batch is finished, or when
the iterator is closed; reading them afterwards raises ``RowKeyError``. So this
module never keeps more than one chunk of keys alive. Keys a caller copies out
are the caller's to hold. The batch itself is already in memory, as
``load_source_batch`` returns it.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import (
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    localcontext,
)

import numpy as np
import pandas as pd

from etl.exceptions import ETLError, TypeConversionError
from etl.sources.contract import CANONICAL_COLUMNS, SourceBatch
from etl.transforms.contract import ALIAS_MAP
from etl.transforms.type_converter import _convert_quantity, _convert_unit_price

ROW_KEY_VERSION = "row-key-v1"
MAX_KEYS_PER_CHUNK = 50_000

SOURCE_KINDS = ("CSV", "EXCEL")
SPELLING = "spelling"
PRECISION = "precision"
TEXT = "text"
NUMBER = "number"
BOOLEAN = "boolean"
DECIMAL = "decimal"
_TEXT_NUMBER = "text_number"
_TEXT_BOOLEAN = "text_boolean"

_AMOUNT_READERS = {"Quantity": _convert_quantity, "Price": _convert_unit_price}
_SIGNIFICANT_DIGITS = 15
_EXACT_INTEGER_LIMIT = 2**53
_NO_VALUE = ("none",)
# Default read_csv missing markers (K3). A uint64 conflict can leave them as
# literal strings. Compare the entire cell, including whitespace and case.
_CSV_MISSING_TEXT = frozenset(
    {
        "",
        "#N/A",
        "#N/A N/A",
        "#NA",
        "-1.#IND",
        "-1.#QNAN",
        "-NaN",
        "-nan",
        "1.#IND",
        "1.#QNAN",
        "<NA>",
        "N/A",
        "NA",
        "NULL",
        "NaN",
        "None",
        "n/a",
        "nan",
        "null",
    }
)
# Python's documented default decimal context, built explicitly so that a caller's
# own settings (or a changed decimal.DefaultContext) cannot reach the converters.
_CONVERTER_CONTEXT = Context(
    prec=28,
    rounding=ROUND_HALF_EVEN,
    Emin=-999999,
    Emax=999999,
    capitals=1,
    clamp=0,
    flags=[],
    traps=[InvalidOperation, DivisionByZero, Overflow],
)


class RowKeyError(ETLError):
    """A batch or value row-key-v1 does not define, or a released chunk was read."""

    default_message = "Row keys cannot be computed or read for this batch."
    code = "row_key_error"


@dataclass(frozen=True, slots=True)
class RowKey:
    """One row's key. ``unconfirmed`` lists (target field, reason) marks."""

    position: int
    digest: bytes
    unconfirmed: tuple[tuple[str, str], ...]


class RowKeyChunk:
    """Keys for positions ``start`` (inclusive) to ``stop`` (exclusive).

    ``keys`` can be read until the next chunk is requested, the batch is
    finished or the iterator is closed; then they are released and reading
    them raises ``RowKeyError``.

    ``readings`` lists the distinct (target field, kind) pairs for the tracker.
    CSV records typed numbers and booleans and the corresponding at-risk text
    kinds. Both file kinds record float precision warnings as ``decimal``.
    Readings stay available after the keys are released.
    """

    __slots__ = ("_start", "_stop", "_keys", "_readings")

    def __init__(self, start, stop, keys, readings):
        self._start = start
        self._stop = stop
        self._keys = keys
        self._readings = readings

    @property
    def start(self) -> int:
        return self._start

    @property
    def stop(self) -> int:
        return self._stop

    @property
    def readings(self) -> tuple[tuple[str, str], ...]:
        return self._readings

    @property
    def released(self) -> bool:
        return self._keys is None

    @property
    def keys(self) -> tuple[RowKey, ...]:
        if self._keys is None:
            raise RowKeyError(
                f"the keys of positions {self._start} to {self._stop} were released when "
                "the next chunk was requested; copy what you need before asking for it"
            )
        return self._keys

    def _release(self) -> None:
        self._keys = None

    def __repr__(self) -> str:
        state = "released" if self._keys is None else f"{len(self._keys)} keys"
        return f"RowKeyChunk(start={self._start}, stop={self._stop}, {state})"


@dataclass(frozen=True, slots=True)
class ReadingNotice:
    """A CSV field whose repeats staged data cannot fully reveal."""

    field: str
    text_batches: tuple[int, ...]
    number_batches: tuple[int, ...]
    boolean_batches: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class PrecisionNotice:
    """A field staged as a binary float in these batches, where digits may be lost.

    Amounts: matches are equal to 15 significant digits; digits beyond are unchecked.
    Other fields (long numeric identifiers): a repeat read exactly in another batch
    may get a different key, so staged data cannot show it.
    """

    field: str
    batches: tuple[int, ...]


class ReadingTracker:
    """Collects chunk readings across one import and reports the notices.

    CSV text is paired only with a compatible reading. Precision notices
    identify CSV amounts staged as floats and marked floats in either source.
    """

    def __init__(self) -> None:
        self._seen: dict[str, dict[str, set[int]]] = {}

    def add(self, batch_number: int, chunk: RowKeyChunk) -> None:
        if type(batch_number) is not int:
            raise TypeError("batch_number must be an int")
        for field, kind in chunk.readings:
            self._seen.setdefault(field, {}).setdefault(kind, set()).add(batch_number)

    def notices(self) -> tuple[ReadingNotice, ...]:
        found = []
        for column in CANONICAL_COLUMNS:
            field = ALIAS_MAP[column]
            kinds = self._seen.get(field, {})
            numbers = kinds.get(NUMBER, ()) if _TEXT_NUMBER in kinds else ()
            booleans = kinds.get(BOOLEAN, ()) if _TEXT_BOOLEAN in kinds else ()
            if numbers or booleans:
                text_batches = set()
                if numbers:
                    text_batches.update(kinds[_TEXT_NUMBER])
                if booleans:
                    text_batches.update(kinds[_TEXT_BOOLEAN])
                found.append(
                    ReadingNotice(
                        field=field,
                        text_batches=tuple(sorted(text_batches)),
                        number_batches=tuple(sorted(numbers)),
                        boolean_batches=tuple(sorted(booleans)),
                    )
                )
        return tuple(found)

    def precision_notices(self) -> tuple[PrecisionNotice, ...]:
        return tuple(
            PrecisionNotice(field=ALIAS_MAP[column], batches=tuple(sorted(batches)))
            for column in CANONICAL_COLUMNS
            if (batches := self._seen.get(ALIAS_MAP[column], {}).get(DECIMAL))
        )


def iter_row_keys(
    batch: SourceBatch,
    *,
    source_kind: str,
    chunk_size: int = MAX_KEYS_PER_CHUNK,
) -> Iterator[RowKeyChunk]:
    """Yield the batch's keys in position order, one chunk at a time.

    Arguments are checked before any key is computed. Each chunk is computed
    only when the caller asks for it, after the previous chunk's keys have been
    released. An empty batch yields no chunk.
    """
    if not isinstance(batch, SourceBatch):
        raise TypeError("batch must be a SourceBatch")
    if type(source_kind) is not str or source_kind not in SOURCE_KINDS:
        raise ValueError("source_kind must be 'CSV' or 'EXCEL'")
    if type(chunk_size) is not int:
        raise TypeError("chunk_size must be an int")
    if not 1 <= chunk_size <= MAX_KEYS_PER_CHUNK:
        raise ValueError(f"chunk_size must be from 1 to {MAX_KEYS_PER_CHUNK}")
    names = list(batch.data.columns)
    repeated = [column for column in CANONICAL_COLUMNS if names.count(column) != 1]
    if repeated:
        raise RowKeyError(
            f"{batch.source_name} batch {batch.batch_number}: "
            f"canonical columns not present exactly once: {repeated}"
        )
    return _chunks(batch, source_kind == "CSV", chunk_size)


def _chunks(batch: SourceBatch, csv: bool, chunk_size: int) -> Iterator[RowKeyChunk]:
    data = batch.data
    columns = [_column_values(data[column]) for column in CANONICAL_COLUMNS]
    total = len(data)
    current = None
    try:
        for start in range(0, total, chunk_size):
            if current is not None:
                current._release()
                current = None
            stop = min(start + chunk_size, total)
            with localcontext(_CONVERTER_CONTEXT):
                current = _chunk(batch, csv, columns, start, stop)
            yield current
    finally:
        if current is not None:
            current._release()


def _column_values(series: pd.Series):
    """The column's cells as the staged scalars, without copying or widening."""
    dtype = series.dtype
    if isinstance(dtype, np.dtype) and dtype.kind not in "mM":
        return series.to_numpy()  # NumPy scalars, or the stored objects
    return series.array  # Timestamps, and the scalars of extension arrays


def _chunk(batch, csv, columns, start, stop) -> RowKeyChunk:
    slices = [values[start:stop] for values in columns]
    readings: set[tuple[str, str]] = set()
    keys = []
    for offset, row in enumerate(zip(*slices, strict=True)):
        position = start + offset
        forms = []
        marks = []
        for column, value in zip(CANONICAL_COLUMNS, row, strict=True):
            form, reasons, kinds = _cell(value, column, csv, batch, position)
            forms.append(form)
            field = ALIAS_MAP[column]
            marks.extend((field, reason) for reason in reasons)
            readings.update((field, kind) for kind in kinds)
        payload = json.dumps([ROW_KEY_VERSION, forms], ensure_ascii=True, separators=(",", ":"))
        digest = hashlib.sha256(payload.encode("ascii")).digest()
        keys.append(RowKey(position=position, digest=digest, unconfirmed=tuple(marks)))
    order = {ALIAS_MAP[c]: i for i, c in enumerate(CANONICAL_COLUMNS)}
    return RowKeyChunk(
        start,
        stop,
        tuple(keys),
        tuple(sorted(readings, key=lambda item: (order[item[0]], item[1]))),
    )


def _cell(value, column, csv, batch, position):
    """(form, reasons, readings) for one staged cell.

    Readings are field-level observations for the import tracker.
    """
    if _is_missing(value) or (csv and isinstance(value, str) and value in _CSV_MISSING_TEXT):
        return _NO_VALUE, (), ()
    is_boolean = isinstance(value, (bool, np.bool_))
    if csv and is_boolean:
        kinds = (BOOLEAN,)
    elif csv and _is_number(value):
        kinds = (NUMBER,)
    else:
        kinds = ()

    if column in _AMOUNT_READERS and not is_boolean:
        amount = _read_amount(value, column, batch, position)
        if amount is not None:
            text, lost = _at_15_digits(amount)
            reasons = (PRECISION,) if lost or _imprecise_source(value) else ()
            if csv and type(value) is str:
                kinds = _text_reading(value, column, batch, position, ("amount", text))
            elif isinstance(value, (float, np.floating)) and (csv or reasons):
                kinds = (*kinds, DECIMAL)
            return ("amount", text), reasons, kinds

    if type(value) is str:
        if csv:
            kinds = _text_reading(value, column, batch, position, (TEXT, value))
        return (TEXT, value), (), kinds
    if is_boolean:
        if csv:
            return (TEXT, "TRUE" if value else "FALSE"), (SPELLING,), kinds
        return ("bool", bool(value)), (), ()
    if _is_number(value):
        text, lost = _number_text(value)
        reasons = (PRECISION,) if lost else ()
        # An unreadable amount uses the label form, but a CSV float still
        # lost its source spelling. XLSX batch inference can also round an ID.
        if isinstance(value, (float, np.floating)) and (
            lost or (csv and column in _AMOUNT_READERS)
        ):
            kinds = (*kinds, DECIMAL)
        if csv:
            return (TEXT, text), (SPELLING, *reasons), kinds
        return (NUMBER, text), reasons, kinds
    if isinstance(value, (pd.Timestamp, datetime, np.datetime64)):
        return ("datetime", pd.Timestamp(value).isoformat()), (), ()
    if isinstance(value, date):
        return ("date", value.isoformat()), (), ()
    raise RowKeyError(
        f"{batch.source_name} batch {batch.batch_number}, column {column!r}, "
        f"position {position}: unsupported staged type {type(value).__name__}"
    )


def _is_missing(value) -> bool:
    if value is None or value is pd.NA or value is pd.NaT:
        return True
    if isinstance(value, (float, np.floating)):
        return math.isnan(value)
    if isinstance(value, Decimal):
        return value.is_qnan()
    if isinstance(value, np.datetime64):
        return bool(np.isnat(value))
    return False


def _is_number(value) -> bool:
    return isinstance(value, (int, float, Decimal, np.integer, np.floating)) and not isinstance(
        value, (bool, np.bool_)
    )


def _read_amount(value, column, batch, position):
    """The accepted converter's reading, or None when it cannot read the value."""
    try:
        amount = _AMOUNT_READERS[column](
            value,
            source_name=batch.source_name,
            batch_number=batch.batch_number,
            row_index=position,
        )
    except TypeConversionError:
        return None
    if _is_missing(amount):
        return None
    return Decimal(amount) if not isinstance(amount, Decimal) else amount


def _exact_decimal(value) -> Decimal:
    """The number as the shortest decimal its storage type round-trips."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, np.integer)):
        return Decimal(int(value))
    return Decimal(str(value))  # shortest repr, for Python and NumPy floats alike


def _stripped(number: Decimal) -> tuple[int, int, int]:
    """(sign, coefficient without trailing zeros, exponent) of a finite Decimal.

    Exact integer arithmetic: no decimal context is consulted.
    """
    sign, digits, exponent = number.as_tuple()
    coefficient = int("".join(map(str, digits))) if digits else 0
    if coefficient == 0:
        return 0, 0, 0
    while coefficient % 10 == 0:
        coefficient //= 10
        exponent += 1
    return sign, coefficient, exponent


def _at_least_exact_limit(coefficient: int, exponent: int) -> bool:
    """Whether coefficient * 10**exponent >= 2**53, without building huge powers."""
    magnitude = len(str(coefficient)) + exponent - 1  # power of ten of the first digit
    if magnitude >= 16:  # 10**16 > 2**53
        return True
    if magnitude <= 14:  # < 10**15 < 2**53
        return False
    if exponent >= 0:
        return coefficient * 10**exponent >= _EXACT_INTEGER_LIMIT
    return coefficient >= _EXACT_INTEGER_LIMIT * 10**-exponent


def _at_15_digits(number: Decimal) -> tuple[str, bool]:
    """Canonical text of ``number`` at 15 significant digits, and whether digits were lost.

    Rounds half to even on exact integers; independent of the decimal context.
    """
    if not number.is_finite():
        return str(number), False
    sign, coefficient, exponent = _stripped(number)
    if coefficient == 0:
        return "0", False
    lost = _at_least_exact_limit(coefficient, exponent)
    digits = len(str(coefficient))
    if digits > _SIGNIFICANT_DIGITS:
        lost = True
        drop = digits - _SIGNIFICANT_DIGITS
        kept, rest = divmod(coefficient, 10**drop)
        half = 5 * 10 ** (drop - 1)
        if rest > half or (rest == half and kept % 2 == 1):
            kept += 1
        _, coefficient, exponent = _stripped(
            Decimal((0, tuple(map(int, str(kept))), exponent + drop))
        )
    text = str(coefficient)
    if exponent >= 0:
        text += "0" * exponent
    else:
        text = text.rjust(1 - exponent, "0")
        text = f"{text[:exponent]}.{text[exponent:]}"
    return ("-" if sign else "") + text, lost


def _number_text(value) -> tuple[str, bool]:
    text, lost = _at_15_digits(_exact_decimal(value))
    return text, lost or _imprecise_source(value)


def _imprecise_source(value) -> bool:
    """A binary float that may already have rounded the decimal it was read from."""
    if not isinstance(value, (float, np.floating)) or not math.isfinite(value):
        return False
    info = np.finfo(value.dtype if isinstance(value, np.floating) else np.float64)
    _, coefficient, _ = _stripped(Decimal(str(value)))
    digits = len(str(coefficient)) if coefficient else 0
    return digits > min(info.precision, _SIGNIFICANT_DIGITS) or abs(float(value)) >= 2.0 ** (
        info.nmant + 1
    )


def _text_reading(text, column, batch, position, own_form):
    """Which numeric or boolean reading could give this CSV text another form."""
    for reading in _possible_readings(text):
        if isinstance(reading, bool):
            kind = _TEXT_BOOLEAN
        else:
            kind = _TEXT_NUMBER
            # pandas' default CSV reader can truncate a long fixed-point mantissa
            # even when Python's float round-trips it (e.g. 0.00000000000000001).
            mantissa = text.lower().partition("e")[0].strip().lstrip("+-")
            if len(mantissa.replace(".", "")) > _SIGNIFICANT_DIGITS or _is_missing(reading):
                return (kind,)
        form, _, _ = _cell(reading, column, True, batch, position)
        if form != own_form:
            return (kind,)
    return ()


def _possible_readings(text: str):
    """Values pandas could produce from this CSV text in a numeric or boolean batch.

    Deliberately generous: a wrong extra reading only adds a notice.
    """
    stripped = text.strip()
    lowered = stripped.lower()
    if lowered in ("true", "false"):
        yield lowered == "true"
    try:
        yield int(stripped)
    except ValueError:
        pass
    try:
        yield float(stripped)
    except ValueError:
        pass
