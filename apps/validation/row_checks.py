"""R01–R06, X01–X02 and H01. All decisions are local to one staged position."""

import math
from decimal import Decimal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict

from etl.transforms import TimezoneStatus

from .codes import CheckCode as Check
from .codes import ClassificationCode as Classification
from .codes import HoldCode
from .handoff import Batch, RowStageError

R01 = Check.VALUE_UNREADABLE
R02 = Check.DATE_UNRESOLVED
R03 = Check.INVOICE_NUMBER_REQUIRED
R04 = Check.REQUIRED_VALUE_MISSING
R05 = Check.UNIT_PRICE_NEGATIVE
R06 = Check.SIGN_CONFLICT_UNEXPLAINED
X01 = Classification.EXCLUDED_NON_PRODUCT
X02 = Classification.EXCLUDED_UNIDENTIFIED_CUSTOMER

# Each dependency refers to an actual finding on the same sale.
_DEPENDENCIES = {
    R05: ((R01, "unit_price"), (R04, "unit_price")),
    R06: ((R01, "invoice_no"), (R01, "quantity"), (R03, "invoice_no"), (R04, "quantity")),
    X01: ((R01, "stock_code"), (R04, "stock_code")),
    X02: ((R01, "external_customer_id"),),
}
# rules-v1.2: only the UCI convention reads the order number, so the others need
# only a readable quantity.
_QUANTITY_ONLY = ((R01, "quantity"), (R04, "quantity"))
C_PREFIX = "INVOICE_PREFIX_C"
Pair = tuple[Check, str]
Finding = tuple[Check, str, str | None]


class _Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, hide_input_in_errors=True)


class Sale(_Strict):
    """Keep raw presence separate from nulls produced by failed conversions."""

    conversions: tuple[tuple[str, str], ...]
    date_issue: str | None
    timezone_status: TimezoneStatus
    invoice_blank: bool
    stock_blank: bool
    stock_code: str
    customer_blank: bool
    quantity_missing: bool
    price_missing: bool
    quantity: int | None
    unit_price: Decimal | None
    cancellation: bool | None
    # The staged order status, trimmed and case-folded; None when blank. Mapped
    # files only. Held in memory for the R06 decision, never stored or logged.
    status_column: bool
    order_status: str | None

    @classmethod
    def at(cls, batch: Batch, position: int):
        evidence = batch.evidence[position]
        unreadable = {name for name, _ in evidence.conversions}

        def missing(name):
            return name not in unreadable and bool(pd.isna(batch.raw[name][position]))

        def label(name):
            if name in unreadable or missing(name):
                return ""
            return str(batch.raw[name][position]).strip()

        def scalar(name):
            value = batch.typed[name][position]
            if value is pd.NA:
                return None
            return value.item() if isinstance(value, np.generic) else value

        customer_readable = "external_customer_id" not in unreadable
        status_column = "order_status" in batch.source.data.columns
        status = None
        if status_column:
            # By position, never by index label. Staged values are usually text or null.
            value = batch.source.data["order_status"].array[position]
            if isinstance(value, str):
                status = value.strip().casefold() or None
            elif not (
                value is None
                or value is pd.NA
                or value is pd.NaT
                or (isinstance(value, float) and math.isnan(value))
            ):
                # A number or date in a status cell is compared as its text form.
                status = str(value).strip().casefold() or None
        return cls(
            conversions=evidence.conversions,
            date_issue=evidence.date_issue,
            timezone_status=TimezoneStatus(evidence.timezone_status),
            invoice_blank="invoice_no" not in unreadable and not label("invoice_no"),
            stock_blank="stock_code" not in unreadable and not label("stock_code"),
            stock_code=str(batch.typed["stock_code"][position]).strip(),
            customer_blank=customer_readable and not label("external_customer_id"),
            quantity_missing=missing("quantity"),
            price_missing=missing("unit_price"),
            quantity=scalar("quantity"),
            unit_price=scalar("unit_price"),
            cancellation=scalar("is_cancellation"),
            status_column=status_column,
            order_status=status,
        )


class Assessment(_Strict):
    findings: tuple[Finding, ...]
    blocked: tuple[tuple[Check, tuple[Pair, ...]], ...]
    excluded: tuple[Classification, ...]
    unassessed: tuple[tuple[Classification, tuple[Pair, ...]], ...]
    holds: tuple[HoldCode, ...]


def blockers(findings, dependencies=_DEPENDENCIES):
    present = {(check, field) for check, field, _ in findings}
    return {
        code: matches
        for code, inputs in dependencies.items()
        if (matches := tuple(pair for pair in inputs if pair in present))
    }


def holds_for(findings, definitions, unknown):
    holds = dict.fromkeys(
        HoldCode(hold) for code, _, _ in findings if (hold := definitions[code]["hold"])
    )
    if unknown:
        holds[HoldCode.HELD_TIMEZONE_UNKNOWN] = None
    return tuple(holds)


def _return_conflict(sale: Sale, rule, convention: str) -> tuple[bool, str | None]:
    """R06 under the declared return convention. Returns (flagged, detail)."""
    if sale.quantity is None:
        raise RowStageError()
    if convention == C_PREFIX:
        if sale.cancellation is None:
            raise RowStageError()
        marker, detail = sale.cancellation, None
    elif convention == "NEGATIVE_QUANTITY":
        return False, None
    elif convention == "NO_RETURNS":
        marker, detail = False, "NO_RETURNS_DECLARED"
    elif convention == "STATUS_COLUMN":
        if not sale.status_column:
            raise RowStageError()
        marker = sale.order_status in rule["return_status_words"]
        detail = "STATUS_DISAGREES"
    else:
        raise RowStageError()
    return sale.quantity != 0 and (sale.quantity < 0) != marker, detail


def evaluate(
    sale: Sale, definitions, non_products: frozenset[str], convention: str = C_PREFIX
) -> Assessment:
    findings = [(R01, name, code) for name, code in sale.conversions]
    if sale.date_issue:
        findings.append((R02, "invoice_date", sale.date_issue))
    if sale.invoice_blank:
        findings.append((R03, "invoice_no", None))
    if sale.stock_blank:
        findings.append((R04, "stock_code", None))
    if sale.quantity_missing:
        findings.append((R04, "quantity", None))
    if sale.price_missing:
        findings.append((R04, "unit_price", None))

    dependencies = (
        _DEPENDENCIES if convention == C_PREFIX else {**_DEPENDENCIES, R06: _QUANTITY_ONLY}
    )
    blocked = blockers(findings, dependencies)
    if R05 not in blocked:
        if sale.unit_price is None:
            raise RowStageError()
        if sale.unit_price < 0:
            findings.append((R05, "unit_price", None))
    if R06 not in blocked:
        flagged, detail = _return_conflict(sale, definitions[R06], convention)
        if flagged:
            findings.append((R06, "quantity", detail))

    excluded = []
    if X01 not in blocked and sale.stock_code in non_products:
        excluded.append(X01)
    if X02 not in blocked and sale.customer_blank:
        excluded.append(X02)
    return Assessment(
        findings=tuple(findings),
        blocked=tuple((c, blocked[c]) for c in (R05, R06) if c in blocked),
        excluded=tuple(excluded),
        unassessed=tuple((c, blocked[c]) for c in (X01, X02) if c in blocked),
        holds=holds_for(
            findings, definitions, sale.timezone_status == TimezoneStatus.TIMEZONE_UNKNOWN
        ),
    )
