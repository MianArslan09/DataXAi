"""Typed date evidence and batch accounting for Volume 4.3.3.

Volume 4.9 Gate 4 adds row-level conversion issues and the registry of
transformation versions that use them.
"""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pandas as pd

from etl.exceptions import ETLError
from etl.transforms.contract import TARGET_COLUMNS, TransformedBatch

# Canonical column order: conversion issues for one row are always listed in it.
_COLUMN_ORDER = tuple(TARGET_COLUMNS)


class DateIssueCode(StrEnum):
    MISSING_DATE = "MISSING_DATE"
    INVALID_CALENDAR_DATE = "INVALID_CALENDAR_DATE"
    AMBIGUOUS_DATE_FORMAT = "AMBIGUOUS_DATE_FORMAT"
    UNSUPPORTED_DATE_FORMAT = "UNSUPPORTED_DATE_FORMAT"
    AMBIGUOUS_LOCAL_TIME = "AMBIGUOUS_LOCAL_TIME"
    NONEXISTENT_LOCAL_TIME = "NONEXISTENT_LOCAL_TIME"
    DATE_ORDER_CONFLICT = "DATE_ORDER_CONFLICT"
    DATE_ONLY = "DATE_ONLY"
    OUT_OF_RANGE = "OUT_OF_RANGE"


class TimezoneStatus(StrEnum):
    UTC_NORMALIZED = "UTC_NORMALIZED"
    TIMEZONE_UNKNOWN = "TIMEZONE_UNKNOWN"
    UNRESOLVED = "UNRESOLVED"


class ConversionIssueCode(StrEnum):
    """Why one source value could not be converted (Volume 4.9 Gate 4).

    One code per converter raise site that a single value can trigger. See
    docs/etl-row-conversion-outcomes.md, section 4.
    """

    QUANTITY_UNPARSEABLE = "QUANTITY_UNPARSEABLE"
    QUANTITY_FRACTIONAL = "QUANTITY_FRACTIONAL"
    QUANTITY_OUT_OF_RANGE = "QUANTITY_OUT_OF_RANGE"
    QUANTITY_NON_FINITE = "QUANTITY_NON_FINITE"
    QUANTITY_NOT_REPRESENTABLE = "QUANTITY_NOT_REPRESENTABLE"
    PRICE_UNPARSEABLE = "PRICE_UNPARSEABLE"
    PRICE_NON_FINITE = "PRICE_NON_FINITE"
    PRICE_TOO_MANY_DECIMALS = "PRICE_TOO_MANY_DECIMALS"
    PRICE_TOO_LARGE = "PRICE_TOO_LARGE"
    IDENTIFIER_NON_INTEGRAL = "IDENTIFIER_NON_INTEGRAL"
    IDENTIFIER_NON_FINITE = "IDENTIFIER_NON_FINITE"
    SIGNALING_NAN = "SIGNALING_NAN"
    UNSUPPORTED_VALUE_TYPE = "UNSUPPORTED_VALUE_TYPE"


_IDENTIFIERS = frozenset({"invoice_no", "stock_code", "external_customer_id"})

# Which fields each code may be reported for. invoice_date never appears: date
# problems are always date issues, and failures on the date bridge stay fatal.
CONVERSION_CODE_FIELDS: dict[ConversionIssueCode, frozenset[str]] = {
    ConversionIssueCode.QUANTITY_UNPARSEABLE: frozenset({"quantity"}),
    ConversionIssueCode.QUANTITY_FRACTIONAL: frozenset({"quantity"}),
    ConversionIssueCode.QUANTITY_OUT_OF_RANGE: frozenset({"quantity"}),
    ConversionIssueCode.QUANTITY_NON_FINITE: frozenset({"quantity"}),
    ConversionIssueCode.QUANTITY_NOT_REPRESENTABLE: frozenset({"quantity"}),
    ConversionIssueCode.PRICE_UNPARSEABLE: frozenset({"unit_price"}),
    ConversionIssueCode.PRICE_NON_FINITE: frozenset({"unit_price"}),
    ConversionIssueCode.PRICE_TOO_MANY_DECIMALS: frozenset({"unit_price"}),
    ConversionIssueCode.PRICE_TOO_LARGE: frozenset({"unit_price"}),
    ConversionIssueCode.IDENTIFIER_NON_INTEGRAL: _IDENTIFIERS,
    ConversionIssueCode.IDENTIFIER_NON_FINITE: _IDENTIFIERS,
    ConversionIssueCode.SIGNALING_NAN: frozenset(
        {
            "invoice_no",
            "stock_code",
            "description",
            "quantity",
            "unit_price",
            "external_customer_id",
            "country",
        }
    ),
    ConversionIssueCode.UNSUPPORTED_VALUE_TYPE: frozenset({"quantity", "unit_price"}),
}

# Transformation versions that record unconvertible values per row instead of
# failing the batch. Entries are permanent: removing or renaming one would make
# every stored ledger of that version fail verification. A version must also be
# activated in each database before use (see etl.transformation_attempts).
ROW_CONVERSION_VERSIONS = frozenset({"interpretation-v2"})


def uses_row_conversion(transformation_version: str) -> bool:
    return transformation_version in ROW_CONVERSION_VERSIONS


@dataclass(frozen=True, slots=True)
class SourceDateProfile:
    """Caller-supplied source evidence; never inferred or learned from rows.

    date_order governs slash dates only. Explicit timestamp offsets take
    precedence over the timezone used to interpret naive source clocks.
    A configured profile requires a provenance description, not credentials.
    """

    name: str = "unconfigured"
    date_order: Literal["DMY", "MDY"] | None = None
    timezone: str | None = None
    provenance: str | None = None

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise ETLError("Invalid date profile: a nonblank name is required")
        if self.date_order not in (None, "DMY", "MDY"):
            raise ETLError(f"Invalid date profile {self.name!r}: date_order must be DMY or MDY")
        if self.provenance is not None and (
            not isinstance(self.provenance, str) or not self.provenance.strip()
        ):
            raise ETLError(f"Invalid date profile {self.name!r}: provenance must be nonblank")
        if (self.date_order is not None or self.timezone is not None) and not self.provenance:
            raise ETLError(
                f"Invalid date profile {self.name!r}: configured settings need provenance"
            )
        if self.timezone is not None:
            if not isinstance(self.timezone, str) or not self.timezone:
                raise ETLError(f"Invalid date profile {self.name!r}: timezone must be an IANA name")
            try:
                ZoneInfo(self.timezone)
            except (ZoneInfoNotFoundError, ValueError) as exc:
                raise ETLError(
                    f"Invalid date profile {self.name!r}: unknown IANA timezone"
                ) from exc


@dataclass(frozen=True, slots=True)
class SourceRow:
    """Position is zero-based within (source_name, batch_number), not index label."""

    source_name: str
    batch_number: int
    position: int
    index_label: object = field(repr=False)


@dataclass(frozen=True, slots=True)
class DateIssue:
    row: SourceRow
    code: DateIssueCode
    reason: str
    column: str = "invoice_date"


@dataclass(frozen=True, slots=True)
class ConversionIssue:
    """One source value that could not be converted, located by staged position.

    Holds no value and no free-text reason, so nothing from the source can leak
    into stored evidence through it. The raw value stays in SER-v1 staging.
    """

    row: SourceRow
    column: str
    code: ConversionIssueCode

    def __post_init__(self):
        if type(self.code) is not ConversionIssueCode or self.column not in (
            CONVERSION_CODE_FIELDS[self.code]
        ):
            raise ETLError("Conversion issue code is not allowed for its field")


@dataclass(frozen=True, slots=True)
class DateEvidence:
    row: SourceRow
    original_value: object = field(repr=False)
    local_datetime: pd.Timestamp | None
    utc_datetime: pd.Timestamp | None
    timezone_status: TimezoneStatus
    timezone_origin: Literal["explicit_offset", "source_profile", "unspecified"]
    source_timezone: str | None

    def iso_value(self) -> str | None:
        """Output boundary: UTC uses Z; unknown local clocks have no suffix."""
        if self.timezone_status == TimezoneStatus.UNRESOLVED:
            return None
        if self.utc_datetime is not None:
            return self.utc_datetime.isoformat().removesuffix("+00:00") + "Z"
        return self.local_datetime.isoformat()


@dataclass(frozen=True, slots=True)
class DateInterpretationResult:
    """Safe typed/enriched rows and unresolved ORIGINAL alias-mapped rows.

    Safe invoice_date is an object column of Timestamp scalars: UTC-aware
    for known instants, naive for unknown zones. Evidence is in input order.
    The profile is shared provenance for this batch. DataFrames remain mutable,
    just as in TransformedBatch; consumers can recheck accounting explicitly.

    `issues` holds date issues only. Under row-level conversion (Volume 4.9 Gate 4)
    a row can also be unresolved because of `conversion_issues`; a row can have
    both. Without conversion issues the accounting rule is exactly the original one.
    """

    safe_batch: TransformedBatch
    unresolved_batch: TransformedBatch
    safe_positions: tuple[int, ...]
    unresolved_positions: tuple[int, ...]
    issues: tuple[DateIssue, ...]
    date_evidence: tuple[DateEvidence, ...]
    profile: SourceDateProfile
    input_rows: int
    conversion_issues: tuple[ConversionIssue, ...] = ()

    def __post_init__(self):
        self.check_accounting()

    def check_accounting(self) -> None:
        safe, unresolved = self.safe_positions, self.unresolved_positions
        date_positions = tuple(issue.row.position for issue in self.issues)
        if (
            len(self.safe_batch) != len(safe)
            or len(self.unresolved_batch) != len(unresolved)
            or tuple(sorted(safe)) != safe
            or tuple(sorted(unresolved)) != unresolved
            or sorted((*safe, *unresolved)) != list(range(self.input_rows))
            or tuple(e.row.position for e in self.date_evidence) != tuple(range(self.input_rows))
            or type(self.conversion_issues) is not tuple
        ):
            raise ETLError("Date interpretation result violates positional row accounting")
        if not self.conversion_issues:
            if date_positions != unresolved:
                raise ETLError("Date interpretation result violates positional row accounting")
            return
        order = {column: rank for rank, column in enumerate(_COLUMN_ORDER)}
        keys = [
            (issue.row.position, order.get(issue.column, -1)) for issue in self.conversion_issues
        ]
        conversion_positions = {position for position, _ in keys}
        if (
            any(type(issue) is not ConversionIssue for issue in self.conversion_issues)
            or any(rank < 0 for _, rank in keys)
            or keys != sorted(set(keys))
            or list(date_positions) != sorted(set(date_positions))
            or set(date_positions) | conversion_positions != set(unresolved)
        ):
            raise ETLError("Date interpretation result violates positional row accounting")
