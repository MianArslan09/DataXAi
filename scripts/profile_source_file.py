"""Volume 4.9 Gate 2: read-only source-file profiler (plan v2, section 5.1 item 3).

Reads a CSV or XLSX source through the project's own ``CsvSource`` or ``ExcelSource``,
so every value is seen exactly as the pipeline sees it. Quantity and price values are
checked with the current type converter, value by value. The profiler never modifies
the source, never connects to a database, and never prints a customer identifier:
customer fields are only counted.

For the synthetic presentation dataset, ``--manifest`` and ``--summary`` add an
independent conformance check against docs/presentation-dataset-spec.md (section 8).

Usage, from the repository root:

    python -m scripts.profile_source_file SOURCE --output-dir EVIDENCE_FOLDER
        [--manifest MANIFEST.csv --summary SUMMARY.json [--spec-ranges]] [--overwrite]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "apps") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "apps"))

import django  # noqa: E402
from django.conf import settings  # noqa: E402

if not settings.configured:  # stand-alone run: no database, no project settings needed
    settings.configure()
    django.setup()

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from etl.exceptions import TypeConversionError  # noqa: E402
from etl.sources import CANONICAL_COLUMNS, CsvSource, ExcelSource  # noqa: E402
from etl.transforms.type_converter import _convert_quantity, _convert_unit_price  # noqa: E402

PROFILER_VERSION = "1.3.0"
BATCH_SIZE = 50_000
MAX_EXAMPLES = 20
MAX_SHAPES = 30
MAX_CANDIDATES_SHOWN = 100  # text preview only; the JSON report lists every candidate
FEE_WORDS = re.compile(
    r"postage|carriage|delivery|\bfee|\bcharges?\b|manual|discount|adjust|bank charge|"
    r"commission|"
    r"\btest|\bcod\b|amazon|sample|voucher",
    re.IGNORECASE,
)
ISO_TIME = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})")
EXPLICIT_OFFSET = re.compile(r"(?:[+-]\d{2}:?\d{2}|Z)$")
MAX_SCALE_PERCENT = 1_000  # whole-file mode never scales the rates beyond 10x (spec 6.2)

# The synthetic dataset's own rules (spec sections 5.4, 6.2 and 8), restated here so the
# conformance check does not depend on the generator's code.
SPEC_NON_PRODUCT = {"DELIVERY", "COD-FEE"}
SPEC_FAULT_BP = {
    "QTY_UNPARSEABLE": 20,
    "QTY_FRACTIONAL": 5,
    "PRICE_UNPARSEABLE": 35,
    "INVOICE_BLANK": 35,
    "PRICE_NEGATIVE": 35,
    "PRICE_OUTLIER": 50,
    "SIGN_CONFLICT_SALE": 20,
    "SIGN_CONFLICT_RETURN": 20,
    "DUPLICATE_ROW": 60,
    "DATE_INVALID": 10,
    "DATE_ORDER_CONFLICT": 10,
    "DATE_ONLY": 10,
    "DATE_UNSUPPORTED": 10,
}
SPEC_CONDITION_BP = {"URDU_DIGITS": 5, "DATE_SLASH_DMY": 5}
SPEC_TYPE_CODES = {"QTY_UNPARSEABLE", "QTY_FRACTIONAL", "PRICE_UNPARSEABLE"}
SPEC_DATE_CODES = {
    "DATE_INVALID",
    "DATE_ORDER_CONFLICT",
    "DATE_ONLY",
    "DATE_UNSUPPORTED",
    "DATE_SLASH_DMY",
}
SPEC_FIELDS = {  # spec 6.3, "Required field"
    "QTY_UNPARSEABLE": "Quantity",
    "QTY_FRACTIONAL": "Quantity",
    "SIGN_CONFLICT_SALE": "Quantity",
    "SIGN_CONFLICT_RETURN": "Quantity",
    "URDU_DIGITS": "Quantity",
    "PRICE_UNPARSEABLE": "Price",
    "PRICE_NEGATIVE": "Price",
    "PRICE_OUTLIER": "Price",
    "INVOICE_BLANK": "Invoice",
    "DUPLICATE_ROW": "*",
    "NON_PRODUCT": "StockCode",
    **{code: "InvoiceDate" for code in SPEC_DATE_CODES},
}
SPEC_WORDS = (
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen twenty"
).split()
SPEC_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
URDU_DIGITS = str.maketrans("0123456789", "".join(chr(0x06F0 + d) for d in range(10)))
CLEAN_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2}):00$")
CLEAN_INVOICE = re.compile(r"^(?:C-)?PK-\d{6}$")
CLEAN_INTEGER = re.compile(r"^-?[1-9]\d*$")
SPEC_RANGES = {
    "rows": (65_000, 85_000),
    "return_share": (0.05, 0.08),
    "guest_share": (0.02, 0.04),
}
CONVERTERS = {"Quantity": _convert_quantity, "Price": _convert_unit_price}


# --- Value helpers ---------------------------------------------------------------------


def is_missing(value) -> bool:
    if value is None or value is pd.NaT or value is pd.NA:
        return True
    if isinstance(value, float) and value != value:
        return True
    if isinstance(value, np.floating) and np.isnan(value):
        return True
    return False


def as_text(value) -> str:
    """A value's text as written in the source, for comparisons with the manifest."""
    if is_missing(value):
        return ""
    if isinstance(value, (bool, np.bool_)):
        return str(bool(value))
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    if isinstance(value, (float, np.floating)):
        number = float(value)
        return str(int(number)) if number.is_integer() else repr(number)
    if isinstance(value, (datetime, pd.Timestamp)):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value)


def is_blank(value) -> bool:
    return is_missing(value) or (isinstance(value, str) and not value.strip())


def short(value) -> str:
    text = repr(value)
    return text if len(text) <= 40 else text[:37] + "..."


def convert(column: str, value) -> tuple[object, str | None]:
    """(converted value, None), or (None, the current converter's reason for rejecting it)."""
    try:
        return CONVERTERS[column](value, source_name="profile", batch_number=0, row_index=0), None
    except TypeConversionError as exc:
        return None, str(exc).rsplit(" — ", 1)[-1]


def date_shape(value) -> tuple[str, bool, tuple[str, int] | None, bool]:
    """(shape, has explicit offset, (year-month, hour) when readable, malformed clock).

    A text date that looks like ``YYYY-MM-DD HH:MM`` but has an impossible hour or
    minute (``24:00``, ``10:75``) is counted as a malformed clock, never used as an hour.
    """
    if isinstance(value, (datetime, pd.Timestamp)):
        aware = value.tzinfo is not None
        return (
            "<datetime cell>",
            aware,
            (f"{value.year:04d}-{value.month:02d}", value.hour),
            False,
        )
    if isinstance(value, date):
        return "<date cell>", False, None, False
    if is_missing(value):
        return "<missing>", False, None, False
    text = str(value).strip()
    shape = re.sub(r"[A-Za-z]+", "A", re.sub(r"\d", "9", text))
    shape = shape if len(shape) <= 40 else shape[:37] + "..."
    offset = bool(EXPLICIT_OFFSET.search(text))
    match = ISO_TIME.match(text)
    if match is None:
        return shape, offset, None, False
    hour, minute = int(match.group(4)), int(match.group(5))
    if hour > 23 or minute > 59:
        return shape, offset, None, True
    return shape, offset, (f"{match.group(1)}-{match.group(2)}", hour), False


def invoice_prefix(text: str) -> str:
    if not text.strip():
        return "<blank>"
    prefix = re.match(r"\D*", text).group()
    return prefix or "<digits only>"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


# --- Headers ---------------------------------------------------------------------------


def read_headers(path: Path) -> dict[str, list[str]]:
    """Header row of the file, or of each worksheet, read without the source adapters."""
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as handle:
            return {path.name: next(csv.reader(handle), [])}
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        headers = {}
        for sheet in workbook.worksheets:
            first = next(sheet.iter_rows(max_row=1, values_only=True), ())
            headers[sheet.title] = ["" if cell is None else str(cell) for cell in first]
        return headers
    finally:
        workbook.close()


def header_report(headers: dict[str, list[str]]) -> dict:
    """Missing, extra and repeated headers. A repeated required header blocks profiling:
    with two ``Price`` columns nobody can tell which one the pipeline would read."""
    parts = {}
    for part, names in headers.items():
        positions = defaultdict(list)
        for number, name in enumerate(names, start=1):
            positions[name].append(number)
        repeated = {name: cols for name, cols in positions.items() if len(cols) > 1}
        parts[part] = {
            "headers": names,
            "missing": [c for c in CANONICAL_COLUMNS if c not in names],
            "extra": [n for n in dict.fromkeys(names) if n not in CANONICAL_COLUMNS],
            "repeated": repeated,
            "repeated_required": sorted(c for c in repeated if c in CANONICAL_COLUMNS),
        }
    return {
        "canonical": list(CANONICAL_COLUMNS),
        "parts": parts,
        "canonical_ok": all(
            not p["missing"] and not p["repeated_required"] for p in parts.values()
        ),
    }


# --- Profiling -------------------------------------------------------------------------


def _batches(path: Path):
    """(part name, batch data) in file order, through the project's source adapters."""
    if path.suffix.lower() == ".csv":
        with CsvSource(path, batch_size=BATCH_SIZE) as source:
            for batch in source.extract():
                yield path.name, batch.data
    else:
        with ExcelSource(path, batch_size=BATCH_SIZE) as source:
            for batch in source.extract():
                yield batch.source_name.split(":", 2)[2], batch.data


class Profile:
    def __init__(self):
        self.rows = 0
        self.part_rows: Counter = Counter()
        self.null: Counter = Counter()
        self.blank: Counter = Counter()
        self.failures = {c: Counter() for c in CONVERTERS}
        self.failure_count = Counter()
        self.examples = {c: [] for c in CONVERTERS}
        self.failed_cells: list[tuple[int, str]] = []
        self.shapes: Counter = Counter()
        self.offsets = 0
        self.malformed_clocks = 0
        self.hours: dict[str, list[int]] = defaultdict(lambda: [0] * 24)
        self.seen_invoices: set[str] = set()
        self.prefix_rows: Counter = Counter()
        self.negative = 0
        self.negative_without_c = 0
        self.c_not_negative = 0
        self.codes: dict[str, dict] = {}
        self.customer_blank = 0
        self.customers: set[str] = set()
        self.invoices_blank_customer: set[str] = set()

    def add(self, index: int, row: dict) -> None:
        self.rows += 1
        for column in CANONICAL_COLUMNS:
            value = row[column]
            if is_missing(value):
                self.null[column] += 1
            elif isinstance(value, str) and not value.strip():
                self.blank[column] += 1

        parsed = {}
        for column in CONVERTERS:
            converted, reason = convert(column, row[column])
            if reason is None:
                parsed[column] = converted
                continue
            self.failure_count[column] += 1
            self.failures[column][reason] += 1
            self.failed_cells.append((index, column))
            example = short(row[column])
            if len(self.examples[column]) < MAX_EXAMPLES and example not in self.examples[column]:
                self.examples[column].append(example)

        shape, offset, clock, malformed = date_shape(row["InvoiceDate"])
        self.shapes[shape] += 1
        self.offsets += offset
        self.malformed_clocks += malformed

        invoice = as_text(row["Invoice"])
        self.prefix_rows[invoice_prefix(invoice)] += 1
        first_row_of_invoice = invoice.strip() and invoice not in self.seen_invoices
        if first_row_of_invoice:
            self.seen_invoices.add(invoice)
            if clock is not None:
                self.hours[clock[0]][clock[1]] += 1

        quantity = parsed.get("Quantity")
        # The accepted production rule (transforms/business_rules.py) tests the text as
        # received, without trimming, so " C-123" is not a return there and not here.
        is_c = invoice.startswith("C")
        if quantity is not None and not is_missing(quantity):
            negative = quantity < 0
            self.negative += negative
            self.negative_without_c += negative and not is_c
            self.c_not_negative += is_c and not negative

        code = as_text(row["StockCode"]).strip()
        entry = self.codes.get(code)
        if entry is None:
            entry = self.codes[code] = {
                "rows": 0,
                "descriptions": Counter(),
                "prices": set(),
                "unit_quantity_only": True,
            }
        entry["rows"] += 1
        entry["descriptions"][as_text(row["Description"]).strip()] += 1
        if len(entry["prices"]) < 50:
            entry["prices"].add(as_text(row["Price"]))
        if quantity is None or is_missing(quantity) or abs(quantity) != 1:
            entry["unit_quantity_only"] = False

        customer = row["Customer ID"]
        if is_blank(customer):
            self.customer_blank += 1
            if first_row_of_invoice:
                self.invoices_blank_customer.add(invoice)
        else:
            self.customers.add(as_text(customer).strip())

    def candidates(self) -> list[dict]:
        """Stock codes worth a human look, never a decision.

        Every distinct nonblank description is read, not only the most frequent one, so a
        voucher description is found even when blank descriptions outnumber it. A code that
        shares a lettered family stem with a code flagged by its name or a description
        (``gift_0001_60`` beside ``gift_0001_20``) is surfaced as a sibling for review.
        """
        found = {}
        for code, entry in self.codes.items():
            reasons = []
            texts = [d for d, _n in entry["descriptions"].most_common() if d]
            fee_like = [d for d in texts if FEE_WORDS.search(d)]
            if not any(ch.isdigit() for ch in code):
                reasons.append("code has no digits")
            if fee_like:
                reasons.append("fee-like description")
            if entry["unit_quantity_only"] and entry["rows"] >= 3 and len(entry["prices"]) >= 3:
                reasons.append("quantity always 1 with varying price")
            shown = texts[:3] + [d for d in fee_like[:3] if d not in texts[:3]]
            if entry["descriptions"].get("", 0):
                shown.append("")  # a blank description occurs too
            found[code] = {
                "stock_code": code,
                "rows": entry["rows"],
                "reasons": reasons,
                "descriptions": shown,
                "distinct_prices": len(entry["prices"]),
            }

        families = defaultdict(list)
        for code in found:
            stem = re.sub(r"\d+$", "", code)
            if stem != code and any(ch.isalpha() for ch in stem):
                families[stem].append(code)
        strong = {"code has no digits", "fee-like description"}
        for stem, members in families.items():
            flagged = sorted(c for c in members if strong & set(found[c]["reasons"]))
            if not flagged or len(members) < 2:
                continue
            for code in members:
                if code not in flagged:
                    found[code]["reasons"].append(f"same code family as {flagged[0]} ({stem}*)")

        # Every candidate is returned; only the text preview is capped. Codes flagged by
        # their name, a description or their family come first, so a rare voucher is never
        # pushed below the many single-quantity products, which are weaker hints.
        listed = [c for c in found.values() if c["reasons"]]
        weak = {"quantity always 1 with varying price"}
        listed.sort(key=lambda c: (set(c["reasons"]) <= weak, -c["rows"], c["stock_code"]))
        return listed

    def report(self) -> dict:
        hours = {}
        for month in sorted(self.hours):
            counts = self.hours[month]
            total = sum(counts)
            start = next((h for h, n in enumerate(counts) if n * 100 >= total), None)
            hours[month] = {
                "invoices": total,
                "start_hour": start,
                "peak_hour": max(range(24), key=lambda h: (counts[h], -h)),
                "hours": counts,
            }
        invoices = len(self.seen_invoices)
        return {
            "rows": {"total": self.rows, "by_part": dict(self.part_rows)},
            "columns": {
                c: {"null": self.null[c], "blank": self.blank[c]} for c in CANONICAL_COLUMNS
            },
            "conversion": {
                column: {
                    "unparseable": self.failure_count[column],
                    "reasons": dict(self.failures[column].most_common()),
                    "examples": self.examples[column],
                }
                for column in CONVERTERS
            },
            "dates": {
                "shapes": dict(self.shapes.most_common(MAX_SHAPES)),
                "distinct_shapes": len(self.shapes),
                "explicit_offsets": self.offsets,
                "malformed_clock_times": self.malformed_clocks,
            },
            "hours_by_month": hours,
            "invoices": {
                "distinct": invoices,
                "prefix_rows": dict(sorted(self.prefix_rows.items())),
            },
            "quantity": {
                "negative_rows": self.negative,
                "negative_without_c_prefix": self.negative_without_c,
                "c_prefix_not_negative": self.c_not_negative,
            },
            "non_product_candidates": self.candidates(),
            "customers": {
                "blank_rows": self.customer_blank,
                "blank_row_rate": round(self.customer_blank / self.rows, 6) if self.rows else 0,
                "distinct_identified": len(self.customers),
                "invoices_with_blank_customer": len(self.invoices_blank_customer),
                "blank_invoice_rate": (
                    round(len(self.invoices_blank_customer) / invoices, 6) if invoices else 0
                ),
                "note": "Customer identifiers are counted, never printed.",
            },
        }


# --- Conformance with the synthetic dataset's spec and manifest -------------------------


def _half_up(numerator: int, denominator: int) -> int:
    return (2 * numerator + denominator) // (2 * denominator)


def spec_targets(product_lines: int, clean_rows: int, mode: str, variant: str) -> dict:
    """The spec's exact targets. Raises ValueError for an unknown mode, or when whole-file
    mode cannot reach 3% of the file within the spec's 10x limit (for example a file with
    fee rows but no product lines), instead of searching forever."""
    if mode == "product-lines":
        faults = {c: _half_up(bp * product_lines, 10_000) for c, bp in SPEC_FAULT_BP.items()}
    elif mode == "whole-file":
        for scale in range(100, MAX_SCALE_PERCENT + 1):
            faults = {
                c: _half_up(bp * product_lines * scale, 1_000_000)
                for c, bp in SPEC_FAULT_BP.items()
            }
            if 100 * sum(faults.values()) >= 3 * (clean_rows + faults["DUPLICATE_ROW"]):
                break
        else:
            raise ValueError(
                f"whole-file mode: no scale up to 10x reaches 3% of {clean_rows} clean rows "
                f"from {product_lines} product lines"
            )
    else:
        raise ValueError(f"unknown fault denominator mode {mode!r}")
    if variant == "no-type-faults":
        faults.update({c: 0 for c in SPEC_TYPE_CODES})
    conditions = {c: _half_up(bp * product_lines, 10_000) for c, bp in SPEC_CONDITION_BP.items()}
    return {**faults, **conditions}


def _template_date_ok(text: str) -> bool:
    """True for a valid clean template date, ``YYYY-MM-DD HH:MM:00``."""
    match = CLEAN_DATE.match(text)
    if match is None:
        return False
    year, month, day, hour, minute = (int(part) for part in match.groups())
    try:
        datetime(year, month, day, hour, minute)
    except ValueError:
        return False
    return True


def relationship_error(line: dict, texts: dict) -> str | None:
    """Why a manifest entry breaks the spec's defining relationship (spec 6.3), or None.

    The injected value must follow from the clean value, so an entry whose clean value was
    changed (an outlier recorded as restoring to the wrong price) is caught even though its
    injected value still matches the file. ``texts`` is the row as written, used only for
    the invoice preconditions of the sign-conflict codes.
    """
    code, field = line["code"], line["field"]
    injected, clean = line["injected_value"], line["clean_value"]
    required = SPEC_FIELDS.get(code)
    if required is None:
        return f"unknown code {code!r}"
    if field != required:
        return f"{code} must name field {required}, not {field!r}"
    if code == "DUPLICATE_ROW":
        return None if injected == clean == "" else "DUPLICATE_ROW entry carries values"
    if code == "NON_PRODUCT":
        if injected == clean and clean in SPEC_NON_PRODUCT:
            return None
        return f"NON_PRODUCT entry {injected!r} -> {clean!r} is not an unchanged fee code"
    if field == "Quantity":
        if not CLEAN_INTEGER.match(clean):
            return f"{code}: clean quantity {clean!r} is not a nonzero integer"
        q = int(clean)
        invoice = texts["Invoice"]
        if code == "QTY_UNPARSEABLE":
            if q < 0:
                allowed = {f"-{-q} pcs"}
            else:
                allowed = {f"{q} pcs"} | ({SPEC_WORDS[q - 1]} if q <= len(SPEC_WORDS) else set())
        elif code == "QTY_FRACTIONAL":
            allowed = {f"{q}.5"}
        elif code == "URDU_DIGITS":
            allowed = {str(q).translate(URDU_DIGITS)}
        elif code == "SIGN_CONFLICT_SALE":
            if q < 0 or not invoice.startswith("PK-"):
                return "SIGN_CONFLICT_SALE needs a positive clean quantity on a sale invoice"
            allowed = {str(-q)}
        else:  # SIGN_CONFLICT_RETURN
            if q > 0 or not invoice.startswith("C-PK-"):
                return "SIGN_CONFLICT_RETURN needs a negative clean quantity on a return invoice"
            allowed = {str(-q)}
    elif field == "Price":
        if not re.fullmatch(r"[1-9]\d*", clean):
            return f"{code}: clean price {clean!r} is not a positive whole number"
        p = int(clean)
        if code == "PRICE_UNPARSEABLE":
            grouped = f"{p:,}"
            european = grouped.replace(",", ".") + ",00"
            allowed = {f"Rs. {grouped}", grouped, european} if p >= 1_000 else {f"Rs. {p}"}
        elif code == "PRICE_NEGATIVE":
            allowed = {str(-p)}
        else:  # PRICE_OUTLIER
            allowed = {str(10 * p)}
    elif field == "Invoice":  # INVOICE_BLANK
        if not CLEAN_INVOICE.match(clean):
            return f"INVOICE_BLANK: clean invoice {clean!r} is not a template invoice number"
        allowed = {" ", "  ", "   "}
    else:  # InvoiceDate
        if not _template_date_ok(clean):
            return f"{code}: clean date {clean!r} is not a valid template date"
        y, mo, d, hh, mi = CLEAN_DATE.match(clean).groups()
        month, day = int(mo), int(d)
        if code == "DATE_INVALID":
            invalid = f"{mo}-31" if month in (4, 6, 9, 11) else "02-30"
            allowed = {f"{y}-{invalid} {hh}:{mi}:00"}
        elif code == "DATE_ORDER_CONFLICT":
            if day < 13:
                return "DATE_ORDER_CONFLICT needs a clean day of 13 or more"
            allowed = {f"{mo}/{d}/{y} {hh}:{mi}"}
        elif code == "DATE_ONLY":
            allowed = {f"{y}-{mo}-{d}"}
        elif code == "DATE_UNSUPPORTED":
            allowed = {f"{day} {SPEC_MONTHS[month - 1]} {y} {hh}:{mi}"}
        else:  # DATE_SLASH_DMY
            if day > 12 or day == month:
                return "DATE_SLASH_DMY needs a clean day of 12 or less that differs from the month"
            allowed = {f"{d}/{mo}/{y} {hh}:{mi}"}
    if injected not in allowed:
        return f"{code}: injected {injected!r} does not follow from clean {clean!r}"
    return None


def _unlisted_events(texts: dict, code: str | None) -> list[str]:
    """Planted values visible in the row that the row's manifest entry does not explain."""
    found = []

    def need(codes: set[str], what: str) -> None:
        if code not in codes:
            found.append(f"{what}, but the manifest lists {code or 'nothing'}")

    if texts["StockCode"].strip() in SPEC_NON_PRODUCT:
        need({"NON_PRODUCT"}, "fee row")
    if not texts["Invoice"].strip():
        need({"INVOICE_BLANK"}, "blank invoice")
    if texts["Price"].startswith("-"):
        need({"PRICE_NEGATIVE"}, "negative price")
    if not _template_date_ok(texts["InvoiceDate"]):
        need(SPEC_DATE_CODES, "date not in the template format")
    quantity = texts["Quantity"]
    if any(ch.isdigit() and not ch.isascii() for ch in quantity):
        need({"URDU_DIGITS"}, "non-ASCII digits in the quantity")
    elif CLEAN_INTEGER.match(quantity):
        q, invoice = int(quantity), texts["Invoice"]
        if q < 0 and invoice.startswith("PK-"):
            need({"SIGN_CONFLICT_SALE"}, "negative quantity on a sale invoice")
        if q > 0 and invoice.startswith("C-PK-"):
            need({"SIGN_CONFLICT_RETURN"}, "positive quantity on a return invoice")
    return found


def _as_row(text) -> int | None:
    """A manifest row number written as a plain integer, or None."""
    if not isinstance(text, str) or not re.fullmatch(r"-?\d+", text):
        return None
    return int(text)


class Conformance:
    def __init__(self, manifest_path: Path, summary_path: Path, xlsx: bool):
        self.manifest_path = manifest_path
        with manifest_path.open(encoding="utf-8", newline="") as handle:
            self.lines = list(csv.DictReader(handle))
        self.summary = json.loads(summary_path.read_text(encoding="utf-8"))
        # A malformed data_row is kept as None and reported by the location check.
        self.row_numbers = [_as_row(line.get("data_row")) for line in self.lines]
        located = [
            (row, line)
            for row, line in zip(self.row_numbers, self.lines, strict=True)
            if row is not None
        ]
        per_row = Counter(row for row, _line in located)
        self.repeated_rows = sorted(row for row, n in per_row.items() if n > 1)
        self.by_row = dict(located)
        self.xlsx = xlsx
        self.problems: dict[str, list[str]] = defaultdict(list)
        self.problem_counts: Counter = Counter()
        self.previous: dict | None = None
        self.sheet_rows: Counter = Counter()
        self.clean_rows = 0
        self.product_lines = 0
        self.sale_lines = 0
        self.return_lines = 0
        self.sale_invoices: set[str] = set()
        self.guest_invoices: set[str] = set()
        self.rows = 0

    def add(self, index: int, part: str, row: dict) -> None:
        self.rows += 1
        self.sheet_rows[part] += 1
        texts = {c: as_text(row[c]) for c in CANONICAL_COLUMNS}
        line = self.by_row.get(index)
        if line is not None:
            self._check_line(index, part, texts, line)
        for text in _unlisted_events(texts, None if line is None else line["code"]):
            self._note("unlisted", index, text)
        if self.xlsx and line is not None and line["sheet"]:
            if line["sheet"] != part or int(line["sheet_row"]) != self.sheet_rows[part] + 1:
                self._note("manifest", index, "sheet location differs from the manifest")
        previous, self.previous = self.previous, texts
        if line is not None and line["code"] == "DUPLICATE_ROW":
            if previous != texts:
                self._note("manifest", index, "duplicate copy differs from the preceding row")
            return
        clean = dict(texts)
        if line is not None and line["field"] in clean:
            clean[line["field"]] = line["clean_value"]
        self.clean_rows += 1
        if clean["StockCode"].strip() in SPEC_NON_PRODUCT:
            return
        self.product_lines += 1
        invoice = clean["Invoice"]
        if invoice.startswith("C-"):
            self.return_lines += 1
        else:
            self.sale_lines += 1
            if invoice not in self.sale_invoices:
                self.sale_invoices.add(invoice)
                if not clean["Customer ID"].strip():
                    self.guest_invoices.add(invoice)

    def _check_line(self, index: int, part: str, texts: dict, line: dict) -> None:
        field = line["field"]
        error = relationship_error(line, texts)
        if error is not None:
            self._note("relationship", index, error)
        if line["code"] == "DUPLICATE_ROW":
            if line["reference_row"] != str(index - 1):
                self._note("manifest", index, "duplicate reference is not the preceding row")
            return
        if field not in texts:
            self._note("manifest", index, f"unknown manifest field {field!r}")
        elif texts[field] != line["injected_value"]:
            self._note("manifest", index, f"{field} differs from the manifest's injected value")

    def _note(self, kind: str, index: int, text: str) -> None:
        self.problem_counts[kind] += 1
        if len(self.problems[kind]) < MAX_EXAMPLES:
            self.problems[kind].append(f"data row {index}: {text}")

    def _problems(self, kind: str, ok: str) -> tuple[bool, str]:
        count = self.problem_counts[kind]
        if not count:
            return True, ok
        return False, "; ".join(self.problems[kind][:5]) + f" ({count} in total)"

    def checks(self, source: Path, profile: Profile, spec_ranges: bool) -> list[dict]:
        results = []

        def check(name, passed, detail):
            results.append({"name": name, "passed": bool(passed), "detail": detail})

        summary = self.summary
        files = summary.get("files", {})
        check(
            "summary describes this file",
            files.get(source.name) == sha256(source),
            "SHA-256 of the profiled file equals the summary's recorded digest",
        )
        # Spec section 7: data_row is 0-based inside the file, and csv_line = data_row + 2.
        misplaced = [
            (line.get("data_row"), line.get("csv_line"))
            for row, line in zip(self.row_numbers, self.lines, strict=True)
            if row is None or not 0 <= row < self.rows or line.get("csv_line") != str(row + 2)
        ]
        manifest_name = self.manifest_path.name
        check(
            "summary describes this manifest",
            files.get(manifest_name) == sha256(self.manifest_path),
            (
                f"SHA-256 of {manifest_name} equals the summary's recorded digest"
                if manifest_name in files
                else f"the summary records no digest for {manifest_name}"
            ),
        )
        check(
            "manifest lines point inside the file",
            not misplaced,
            f"{len(self.lines)} manifest lines, {self.rows} data rows; every data_row is "
            "between 0 and the last row and its csv_line is data_row + 2"
            + (
                ""
                if not misplaced
                else f"; invalid locations (data_row, csv_line): {misplaced[:5]} "
                f"({len(misplaced)} in total)"
            ),
        )
        check(
            "one manifest line per row",
            not self.repeated_rows,
            (
                "no data row has two manifest lines"
                if not self.repeated_rows
                else f"rows with several lines: {self.repeated_rows[:5]}"
            ),
        )
        check(
            "manifest matches the file",
            *self._problems("manifest", "every injected value, duplicate copy and location agrees"),
        )
        check(
            "manifest entries follow the spec's relationships",
            *self._problems(
                "relationship", "every injected value follows from its clean value (spec 6.3)"
            ),
        )
        check(
            "every planted value in the file is listed",
            *self._problems(
                "unlisted",
                "every fee row, blank invoice, negative price, non-template date, "
                "non-ASCII quantity and sign conflict has its manifest entry",
            ),
        )
        manifest_type = {
            (row, m["field"])
            for row, m in zip(self.row_numbers, self.lines, strict=True)
            if row is not None and m["code"] in SPEC_TYPE_CODES
        }
        found = set(profile.failed_cells)
        check(
            "unparseable values equal the manifest's type faults",
            found == manifest_type,
            f"profiler found {len(found)}, manifest lists {len(manifest_type)}"
            + (
                ""
                if found == manifest_type
                else f"; only in file {len(found - manifest_type)}, "
                f"only in manifest {len(manifest_type - found)}"
            ),
        )
        mode = summary.get("options", {}).get("fault_denominator", "product-lines")
        variant = summary.get("variant", "full")
        try:
            targets = spec_targets(self.product_lines, self.clean_rows, mode, variant)
        except ValueError as exc:
            check("fault and condition counts equal the spec's targets", False, str(exc))
        else:
            counts = Counter(m["code"] for m in self.lines if m["code"] != "NON_PRODUCT")
            actual = {code: counts.get(code, 0) for code in targets}
            differing = {c: (actual[c], t) for c, t in targets.items() if actual[c] != t}
            check(
                "fault and condition counts equal the spec's targets",
                not differing,
                f"recomputed from {self.product_lines} clean product lines ({mode}, {variant})"
                + ("" if not differing else f"; differing (actual, target): {differing}"),
            )
        layout = "xlsx" if self.xlsx else "csv"
        recorded = summary.get("predicted_batches", {}).get(layout, {})
        first = self._first_failing_batch(manifest_type)
        check(
            f"predicted first failing batch ({layout}, batch size {BATCH_SIZE})",
            recorded.get("first_failing_batch", "absent") == first,
            f"recomputed {first}, summary records {recorded.get('first_failing_batch', 'absent')}",
        )
        if spec_ranges:
            low, high = SPEC_RANGES["rows"]
            check("file rows in range", low <= self.rows <= high, f"{self.rows} rows")
            share = self.return_lines / self.sale_lines if self.sale_lines else 0
            low, high = SPEC_RANGES["return_share"]
            check(
                "return lines 5-8% of sale lines",
                low <= share <= high,
                f"{share:.4f} ({self.return_lines} of {self.sale_lines}, clean rows)",
            )
            share = len(self.guest_invoices) / len(self.sale_invoices) if self.sale_invoices else 0
            low, high = SPEC_RANGES["guest_share"]
            check(
                "guest invoices 2-4% of sale invoices",
                low <= share <= high,
                f"{share:.4f} ({len(self.guest_invoices)} of {len(self.sale_invoices)})",
            )
        return results

    def _first_failing_batch(self, type_cells: set[tuple[int, str]]) -> int | None:
        rows = sorted({index for index, _field in type_cells})
        if not rows:
            return None
        if not self.xlsx:
            return rows[0] // BATCH_SIZE
        offset_rows, offset_batches = 0, 0
        for count in self.sheet_rows.values():  # insertion order is file order
            for index in rows:
                if offset_rows <= index < offset_rows + count:
                    return offset_batches + (index - offset_rows) // BATCH_SIZE
            offset_rows += count
            offset_batches += -(-count // BATCH_SIZE)
        return None


# --- Running ---------------------------------------------------------------------------


def profile_file(
    source: Path,
    manifest: Path | None = None,
    summary: Path | None = None,
    spec_ranges: bool = False,
) -> dict:
    source = Path(source)
    headers = header_report(read_headers(source))
    result = {
        "profiler_version": PROFILER_VERSION,
        "source": {
            "file": source.name,
            "type": source.suffix.lower().lstrip("."),
            "bytes": source.stat().st_size,
            "sha256": sha256(source),
        },
        "headers": headers,
    }
    if not headers["canonical_ok"]:
        result["status"] = "HEADER_MISMATCH: not profiled beyond the headers"
        return result
    profile = Profile()
    conformance = (
        Conformance(Path(manifest), Path(summary), source.suffix.lower() != ".csv")
        if manifest is not None
        else None
    )
    index = 0
    for part, data in _batches(source):
        columns = [data[c].tolist() for c in CANONICAL_COLUMNS]
        for values in zip(*columns, strict=True):
            row = dict(zip(CANONICAL_COLUMNS, values, strict=True))
            profile.add(index, row)
            profile.part_rows[part] += 1
            if conformance is not None:
                conformance.add(index, part, row)
            index += 1
    result.update(profile.report())
    if conformance is not None:
        checks = conformance.checks(source, profile, spec_ranges)
        result["conformance"] = {
            "manifest": Path(manifest).name,
            "summary": Path(summary).name,
            "spec_ranges": spec_ranges,
            "checks": checks,
            "passed": all(c["passed"] for c in checks),
        }
        result["status"] = "CONFORMANCE PASS" if result["conformance"]["passed"] else "FAIL"
    else:
        result["status"] = "PROFILED"
    return result


def render(result: dict) -> str:
    out = [
        f"DataXAi source profile v{result['profiler_version']}: {result['source']['file']}",
        f"SHA-256 {result['source']['sha256']}, {result['source']['bytes']} bytes",
        "",
        "Headers",
    ]
    for part, info in result["headers"]["parts"].items():
        state = "canonical" if not info["missing"] else f"MISSING {info['missing']}"
        extra = f", extra {info['extra']}" if info["extra"] else ""
        repeated = "".join(
            f", REPEATED {name!r} in columns {cols}" for name, cols in info["repeated"].items()
        )
        out.append(f"  {part}: {state}{extra}{repeated}")
    if "rows" not in result:
        out += ["", f"STATUS: {result['status']}"]
        return "\n".join(out) + "\n"
    out += ["", f"Rows: {result['rows']['total']}"]
    out += [f"  {part}: {n}" for part, n in result["rows"]["by_part"].items()]
    out += ["", "Null and blank cells"]
    out += [f"  {c}: null {v['null']}, blank {v['blank']}" for c, v in result["columns"].items()]
    out += ["", "Values the current converter cannot parse"]
    for column, info in result["conversion"].items():
        out.append(f"  {column}: {info['unparseable']}")
        out += [f"    {reason}: {n}" for reason, n in info["reasons"].items()]
        if info["examples"]:
            out.append(f"    examples: {', '.join(info['examples'])}")
    dates = result["dates"]
    out += ["", f"Date shapes ({dates['distinct_shapes']} distinct; 9 = digit, A = letters)"]
    out += [f"  {shape}: {n}" for shape, n in dates["shapes"].items()]
    out.append(f"  explicit offsets: {dates['explicit_offsets']}")
    out.append(
        f"  malformed clock times (hour or minute out of range): {dates['malformed_clock_times']}"
    )
    out += ["", "Invoices by month: start hour (first hour with 1% of invoices), peak hour"]
    for month, info in result["hours_by_month"].items():
        out.append(
            f"  {month}: {info['invoices']} invoices, start {info['start_hour']}, "
            f"peak {info['peak_hour']}"
        )
    invoices = result["invoices"]
    out += ["", f"Invoices: {invoices['distinct']} distinct; rows by prefix:"]
    out += [f"  {prefix}: {n}" for prefix, n in invoices["prefix_rows"].items()]
    quantity = result["quantity"]
    out += [
        f"Negative quantities: {quantity['negative_rows']} "
        f"({quantity['negative_without_c_prefix']} without a C prefix); "
        f"C-prefixed rows not negative: {quantity['c_prefix_not_negative']}",
        "",
        f"Candidate non-product codes: {len(result['non_product_candidates'])} "
        "(name, description or family matches first, then single-quantity products)",
    ]
    for candidate in result["non_product_candidates"][:MAX_CANDIDATES_SHOWN]:
        out.append(
            f"  {candidate['stock_code']}: {candidate['rows']} rows, "
            f"{candidate['distinct_prices']} prices; {'; '.join(candidate['reasons'])}; "
            f"{' / '.join(candidate['descriptions'])}"
        )
    omitted = len(result["non_product_candidates"]) - MAX_CANDIDATES_SHOWN
    if omitted > 0:
        out.append(f"  ... {omitted} more not shown here; the JSON report lists every candidate")
    customers = result["customers"]
    out += [
        "",
        f"Customers: {customers['distinct_identified']} identified; blank on "
        f"{customers['blank_rows']} rows ({customers['blank_row_rate']:.2%}) and "
        f"{customers['invoices_with_blank_customer']} invoices "
        f"({customers['blank_invoice_rate']:.2%}). {customers['note']}",
    ]
    if "conformance" in result:
        out += ["", "Conformance with the presentation-dataset spec and manifest"]
        for item in result["conformance"]["checks"]:
            mark = "PASS" if item["passed"] else "FAIL"
            out.append(f"  {mark}  {item['name']}: {item['detail']}")
    out += ["", f"STATUS: {result['status']}"]
    return "\n".join(out) + "\n"


def _inside_repository(path: Path) -> bool:
    try:
        path.resolve().relative_to(REPO_ROOT)
    except ValueError:
        return False
    return True


def main(argv: list[str] | None = None, *, out=None) -> int:
    if out is None:
        out = sys.stdout
        if hasattr(out, "reconfigure"):  # a description the console cannot encode
            out.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", type=Path, help="CSV or XLSX source file (read only)")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--manifest", type=Path, help="ground-truth manifest of a generated file")
    parser.add_argument("--summary", type=Path, help="summary JSON of a generated file")
    parser.add_argument(
        "--spec-ranges", action="store_true", help="also check the full-size acceptance ranges"
    )
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    if (args.manifest is None) != (args.summary is None):
        print("--manifest and --summary must be given together.", file=out)
        return 2
    if args.source.suffix.lower() not in (".csv", ".xlsx"):
        print("The source must be a .csv or .xlsx file.", file=out)
        return 2
    if _inside_repository(args.output_dir):
        print("Refusing to write evidence inside the repository.", file=out)
        return 2
    stem = f"{args.source.stem}_{args.source.suffix.lower().lstrip('.')}_profile"
    paths = [args.output_dir / f"{stem}.json", args.output_dir / f"{stem}.txt"]
    existing = [p.name for p in paths if p.exists()]
    if existing and not args.overwrite:
        print(f"Refusing to overwrite: {', '.join(existing)}. Use --overwrite.", file=out)
        return 2
    result = profile_file(args.source, args.manifest, args.summary, args.spec_ranges)
    text = render(result)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    paths[0].write_text(
        json.dumps(result, indent=2, sort_keys=True, ensure_ascii=True) + "\n", encoding="utf-8"
    )
    paths[1].write_text(text, encoding="utf-8")
    out.write(text)
    for path in paths:
        print(f"wrote {path.name}", file=out)
    if result["status"] in ("PROFILED", "CONFORMANCE PASS"):
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
