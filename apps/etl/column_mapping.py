"""Confirmed column mapping for CSV and XLSX sales files (``column-mapping-v1``).

A shop's file keeps its own column names. A person confirms once which of the
shop's columns holds each field of the DataXAi Standard Sales Format. This module
holds that confirmed mapping as a small frozen object. It checks the mapping
strictly, gives it a stable JSON form and a SHA-256 digest, and applies it to a
parsed frame.

Applying a mapping only renames, selects and rearranges columns. It never changes,
trims, rounds, guesses or drops a value, and it never adds or removes a row. The
shop's unmapped columns are not part of the result: they stay only in the retained
original file. Staging keeps the eight internal column names
(``CANONICAL_COLUMNS``). Mapped optional fields follow them, under their Standard
Format names. ``Country`` is always blank for a mapped file.

Messages name DataXAi fields, counts and column positions only, never a shop
column name or a cell value. In a file without a heading row, the "column names"
would be a real sale.

The contract is described in ``docs/import-mapping-contract.md``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

import pandas as pd

from etl.exceptions import MalformedSourceError
from etl.sources.contract import CANONICAL_COLUMNS

MAPPING_CONTRACT = "column-mapping-v1"

MAX_COLUMNS = 512
MAX_NAME_CHARS = 255
# The mapping is stored inside the parser recipe, which PostgreSQL limits to 16,384
# characters. This budget leaves room for the recipe's other members.
MAX_MAPPING_CHARS = 12_000
MAX_VERSION = 2**31 - 1

REQUIRED = "required"
CODE_OR_NAME = "code_or_name"
DECLARED = "declared"
OPTIONAL = "optional"


@dataclass(frozen=True, slots=True)
class StandardField:
    """One Standard Sales Format field and the staged column that holds it."""

    name: str
    column: str
    need: str


# Order matters: it is the order of the optional columns after the eight internal ones.
STANDARD_FIELDS = (
    StandardField("order_id", "Invoice", REQUIRED),
    StandardField("order_datetime", "InvoiceDate", REQUIRED),
    StandardField("product_code", "StockCode", CODE_OR_NAME),
    StandardField("product_name", "Description", CODE_OR_NAME),
    StandardField("quantity", "Quantity", REQUIRED),
    StandardField("unit_price", "Price", REQUIRED),
    StandardField("customer_id", "Customer ID", DECLARED),
    StandardField("unit", "unit", OPTIONAL),
    StandardField("order_status", "order_status", OPTIONAL),
    StandardField("discount", "discount", OPTIONAL),
    StandardField("city", "city", OPTIONAL),
    StandardField("payment_method", "payment_method", OPTIONAL),
)
FIELDS = {field.name: field for field in STANDARD_FIELDS}
# Fields that may be declared "not supplied". Country is never a Standard Format
# field: a mapped file always stages it blank.
DECLARABLE = ("product_code", "product_name", "customer_id")


class ColumnMappingError(MalformedSourceError):
    """A mapping that cannot be used, or a file that does not match its confirmed layout.

    ``reason`` is a stable code for callers. ``field`` is a Standard Format field
    name or None. ``position`` is a 1-based column position or None. None of them,
    nor the message, ever holds a shop column name or a cell value.
    """

    default_message = "The column mapping cannot be used."
    code = "column_mapping_error"

    def __init__(self, reason: str, message: str, *, field=None, position=None):
        super().__init__(message)
        self.reason = reason
        self.field = field
        self.position = position


def _fail(reason, message, *, field=None, position=None):
    raise ColumnMappingError(reason, message, field=field, position=position)


def _check_header(header):
    if isinstance(header, (str, bytes)) or not isinstance(header, Iterable):
        _fail("mapping_invalid", "The confirmed header must be a list of column names.")
    header = tuple(header)
    if not 1 <= len(header) <= MAX_COLUMNS:
        _fail("header_invalid", f"The confirmed header must have 1 to {MAX_COLUMNS} columns.")
    seen = {}
    for position, name in enumerate(header, start=1):
        if type(name) is not str or not name.strip() or "\0" in name:
            _fail(
                "header_invalid",
                f"Column {position} of the confirmed header has a blank or invalid name.",
                position=position,
            )
        if len(name) > MAX_NAME_CHARS:
            _fail(
                "header_invalid",
                f"Column {position} of the confirmed header has a name longer than "
                f"{MAX_NAME_CHARS} characters.",
                position=position,
            )
        if name in seen:
            _fail(
                "header_repeated",
                f"Columns {seen[name]} and {position} of the confirmed header have the same "
                "name. Every column needs its own name.",
                position=position,
            )
        seen[name] = position
    return header, seen


def recipe_length(value) -> int:
    """An upper bound on the stored length of a JSON value in PostgreSQL's text form.

    PostgreSQL writes jsonb as text with ", " and ": ". ASCII escaping can only make
    this count larger than PostgreSQL's own, so it is a safe upper bound.
    """
    return len(json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(", ", ": ")))


@dataclass(frozen=True, slots=True, init=False, repr=False)
class ColumnMapping:
    """A confirmed, checked mapping. Build it with ``create`` or ``from_content``.

    ``header`` is the exact confirmed header, in order. ``fields`` pairs each mapped
    Standard Format field with its shop column, in Standard Format order.
    ``not_supplied`` lists declared fields, in Standard Format order.
    ``version`` is the mapping record's version number. It is stored with the
    import but is not part of ``content`` or ``digest``, so equal content always
    has an equal digest.
    """

    header: tuple[str, ...]
    fields: tuple[tuple[str, str], ...]
    not_supplied: tuple[str, ...]
    product_code_from_name: bool
    version: int
    digest: str

    @classmethod
    def create(
        cls,
        *,
        header: Iterable[str],
        pairs: Iterable[tuple[str, str]],
        not_supplied: Iterable[str] = (),
        product_code_from_name: bool = False,
        version: int = 1,
    ) -> ColumnMapping:
        """Check and build a mapping from (shop column, Standard Format field) pairs."""
        header, positions = _check_header(header)
        if isinstance(pairs, (str, bytes, Mapping)) or not isinstance(pairs, Iterable):
            _fail("mapping_invalid", "The mapping must be a list of (column, field) pairs.")
        chosen = {}
        used = {}
        for pair in pairs:
            if not isinstance(pair, tuple) or len(pair) != 2:
                _fail("mapping_invalid", "Each mapping entry must be one (column, field) pair.")
            column, field = pair
            if type(field) is not str or field not in FIELDS:
                _fail("field_unknown", "The mapping names a field that is not in the format.")
            if type(column) is not str or column not in positions:
                _fail(
                    "column_not_in_header",
                    f"{field} is mapped to a column that is not in the confirmed header.",
                    field=field,
                )
            if field in chosen:
                _fail(
                    "field_repeated",
                    f"Two columns are mapped to {field}. Choose one column for each field.",
                    field=field,
                )
            if column in used:
                _fail(
                    "column_reused",
                    f"Column {positions[column]} is mapped to both {used[column]} and {field}. "
                    "Each column can supply one field.",
                    field=field,
                    position=positions[column],
                )
            chosen[field] = column
            used[column] = field
        if isinstance(not_supplied, (str, bytes)) or not isinstance(not_supplied, Iterable):
            _fail("mapping_invalid", "The declarations must be a list of field names.")
        declared = tuple(not_supplied)
        for field in declared:
            if type(field) is not str or field not in FIELDS:
                _fail("field_unknown", "A declaration names a field that is not in the format.")
            if field not in DECLARABLE:
                _fail(
                    "declaration_invalid",
                    f"{field} cannot be declared not supplied.",
                    field=field,
                )
        if len(set(declared)) != len(declared):
            _fail("mapping_invalid", "A field is declared not supplied twice.")
        if type(product_code_from_name) is not bool:
            _fail("mapping_invalid", "The 'use the name as the code' choice must be true or false.")
        if type(version) is not int or not 1 <= version <= MAX_VERSION:
            _fail("version_invalid", "The mapping version must be a positive whole number.")
        mapping = object.__new__(cls)
        set_value = object.__setattr__
        set_value(mapping, "header", header)
        set_value(
            mapping,
            "fields",
            tuple((f.name, chosen[f.name]) for f in STANDARD_FIELDS if f.name in chosen),
        )
        set_value(mapping, "not_supplied", tuple(f for f in FIELDS if f in declared))
        set_value(mapping, "product_code_from_name", product_code_from_name)
        set_value(mapping, "version", version)
        mapping._check_needs()
        content = mapping.content()
        if recipe_length(content) > MAX_MAPPING_CHARS:
            _fail(
                "too_large",
                f"The mapping is longer than {MAX_MAPPING_CHARS} characters and cannot be "
                "stored with the import.",
            )
        set_value(mapping, "digest", _digest(content))
        return mapping

    def _check_needs(self):
        mapped = dict(self.fields)
        declared = set(self.not_supplied)
        for field in declared:
            if field in mapped:
                _fail(
                    "declaration_invalid",
                    f"{field} is both mapped and declared not supplied.",
                    field=field,
                )
        for field in STANDARD_FIELDS:
            if field.need == REQUIRED and field.name not in mapped:
                _fail(
                    "field_required",
                    f"{field.name} is required. Map the column that holds it.",
                    field=field.name,
                )
        if "product_code" not in mapped and "product_name" not in mapped:
            _fail(
                "field_required",
                "product_code or product_name is required. Map at least one of them.",
                field="product_code",
            )
        # Reaching here with product_code unmapped means product_name is mapped.
        if self.product_code_from_name and ("product_code" in mapped or "product_code" in declared):
            _fail(
                "declaration_invalid",
                "product_code is taken from the product name, so it cannot also be mapped "
                "or declared not supplied.",
                field="product_code",
            )
        for name in DECLARABLE:
            settled = (
                name in mapped
                or name in declared
                or (name == "product_code" and self.product_code_from_name)
            )
            if not settled:
                _fail(
                    "declaration_missing",
                    f"{name} needs a column or a 'not supplied' declaration.",
                    field=name,
                )

    @classmethod
    def from_content(cls, content, *, version: int) -> ColumnMapping:
        """Rebuild a mapping from ``content()`` output, refusing anything else."""
        keys = {"contract", "header", "fields", "not_supplied", "product_code_from_name"}
        if type(content) is not dict or set(content) != keys:
            _fail("mapping_invalid", "The stored column mapping has an unexpected form.")
        if content["contract"] != MAPPING_CONTRACT:
            _fail("mapping_invalid", "The stored column mapping has an unsupported contract.")
        fields = content["fields"]
        header = content["header"]
        declared = content["not_supplied"]
        if type(fields) is not dict or type(header) is not list or type(declared) is not list:
            _fail("mapping_invalid", "The stored column mapping has an unexpected form.")
        mapping = cls.create(
            header=header,
            pairs=[(column, field) for field, column in fields.items()],
            not_supplied=declared,
            product_code_from_name=content["product_code_from_name"],
            version=version,
        )
        if mapping.content() != content:
            _fail("mapping_invalid", "The stored column mapping is not in its canonical form.")
        return mapping

    def __repr__(self) -> str:
        # Never show the shop's column names: a repr can reach a log or an error.
        return (
            f"ColumnMapping(version={self.version}, columns={len(self.header)}, "
            f"digest={self.digest[:12]})"
        )

    def content(self) -> dict:
        """The JSON-compatible content covered by ``digest``. It excludes ``version``."""
        return {
            "contract": MAPPING_CONTRACT,
            "header": list(self.header),
            "fields": dict(self.fields),
            "not_supplied": list(self.not_supplied),
            "product_code_from_name": self.product_code_from_name,
        }

    @property
    def unmapped_positions(self) -> tuple[int, ...]:
        """1-based positions of the shop columns that are not imported."""
        used = {column for _, column in self.fields}
        return tuple(i for i, name in enumerate(self.header, start=1) if name not in used)

    @property
    def staged_columns(self) -> tuple[str, ...]:
        """The staged column names, in order: the eight internal ones, then mapped extras."""
        mapped = dict(self.fields)
        extras = tuple(f.column for f in STANDARD_FIELDS if f.need == OPTIONAL and f.name in mapped)
        return CANONICAL_COLUMNS + extras

    def check_header(self, header) -> None:
        """Refuse a file header that is not exactly the confirmed one, in the same order."""
        header = tuple(header)
        if len(header) != len(self.header):
            _fail(
                "header_changed",
                f"The file has {len(header)} columns but the confirmed layout has "
                f"{len(self.header)}. Confirm the new layout before importing it.",
            )
        for position, (found, expected) in enumerate(
            zip(header, self.header, strict=True), start=1
        ):
            if type(found) is not str or found != expected:
                _fail(
                    "header_changed",
                    f"Column {position} differs from the confirmed layout. Confirm the new "
                    "layout before importing it.",
                    position=position,
                )

    def apply(self, frame: pd.DataFrame, *, missing) -> pd.DataFrame:
        """Return the staged frame for one parsed chunk. ``frame`` is not changed.

        ``missing`` is the reader's own blank cell (NaN for text CSV, None for XLSX),
        used for Country and for declared fields. Columns are taken by position, so
        an unmapped shop column can never reach a staged column, even one with the
        same name.
        """
        self.check_header(frame.columns)
        positions = {name: i for i, name in enumerate(self.header)}
        mapped = {field: frame.iloc[:, positions[column]] for field, column in self.fields}
        index = frame.index

        def blank():
            return pd.Series([missing] * len(frame), index=index, dtype=object)

        source = {field.column: mapped.get(field.name) for field in STANDARD_FIELDS}
        if self.product_code_from_name:
            source["StockCode"] = mapped["product_name"]
        columns = {}
        for name in self.staged_columns:
            values = source.get(name)
            columns[name] = blank() if values is None else values.copy()
        result = pd.DataFrame(columns, index=index)
        result.columns = pd.Index(list(self.staged_columns), dtype=object)
        return result


def _digest(content):
    text = json.dumps(
        content, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(text.encode("ascii")).hexdigest()
