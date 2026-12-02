"""Volume 4.9 Gate 2: generate the synthetic Pakistani presentation dataset (D18).

Implements ``docs/presentation-dataset-spec.md``, approved by the owner on 2026-12-02.
The data is fictional: "DataXAi Demo Store" is not a real business, and every customer
code is synthetic. Standard library plus openpyxl only; no Django, database or network.

Reproducibility: one ``random.Random(seed)`` instance, consumed in a fixed order. The
model uses only integer arithmetic, float multiplication and the generator's uniform
draws, never ``math.exp``/``log`` or the gamma, beta or exponential variates, whose
results depend on the platform's maths library. Identical seed, generator version,
options and Python minor version give byte-identical CSV and manifest files.

Usage, from the repository root:

    python -m scripts.generate_presentation_dataset --output-dir D:\\DataXAi-Data\\presentation
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import random
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

GENERATOR_VERSION = "1.0.0"
DEFAULT_SEED = 20261130
DEFAULT_STEM = "pk_presentation_v1"
SHOP_NAME = "DataXAi Demo Store"
REPO_ROOT = Path(__file__).resolve().parents[1]

HEADERS = (
    "Invoice",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "Price",
    "Customer ID",
    "Country",
)
MANIFEST_COLUMNS = (
    "data_row",
    "csv_line",
    "sheet",
    "sheet_row",
    "code",
    "field",
    "injected_value",
    "clean_value",
    "reference_row",
    "isolated_behaviour",
)
COUNTRY = "Pakistan"
BATCH_SIZE = 50_000

PERIOD_START = datetime(2024, 1, 1, 0, 0)
PERIOD_END = datetime(2025, 12, 31, 23, 59)
PERIOD_DAYS = (PERIOD_END.date() - PERIOD_START.date()).days + 1

# --- §5.1 Catalogue --------------------------------------------------------------------

CATALOGUE = (
    (
        "APP",
        1200,
        6500,
        (
            "Lawn Kurta 3-Piece",
            "Cotton Shalwar Kameez",
            "Embroidered Dupatta",
            "Khaddar Suit 2-Piece",
            "Linen Kurta",
            "Chiffon Dupatta",
            "Printed Lawn Shirt",
            "Mens Cotton Kurta",
            "Mens Waistcoat",
            "Silk Scarf",
            "Cambric Kurta",
            "Denim Jeans",
            "Cotton Trousers",
            "Kids Kurta Set",
            "Embroidered Shawl",
            "Wool Shawl",
            "Leather Sandals",
            "Peshawari Chappal",
            "Khussa Pair",
            "Cotton Socks Pack",
            "Fleece Hoodie",
            "Puffer Jacket",
            "Knitted Sweater",
            "Polo Shirt",
            "Graphic T-Shirt",
            "Formal Dress Shirt",
            "Prayer Cap",
            "Classic Abaya",
            "Jersey Hijab",
            "Kids Frock",
            "Winter Cardigan",
            "Track Suit",
            "Night Suit 2-Piece",
            "Leather Belt",
            "Woollen Gloves",
        ),
    ),
    (
        "HOM",
        500,
        8000,
        (
            "Ceramic Dinner Set 18-Piece",
            "Cotton Bedsheet Double",
            "Brass Diya Set",
            "Non-Stick Frying Pan",
            "Pressure Cooker 5L",
            "Steel Water Bottle",
            "Glass Tumbler Set 6-Piece",
            "Cushion Cover Set",
            "Velvet Prayer Mat",
            "Wooden Wall Clock",
            "Table Lamp",
            "Bath Towel Set",
            "Small Hand-Knotted Rug",
            "Storage Basket",
            "Spice Rack",
            "Tea Set 15-Piece",
            "Curtain Pair",
            "Quilt Cover Single",
            "Kitchen Knife Set",
            "Insulated Lunch Box",
            "Scented Candle Set",
            "Photo Frame Set",
            "Laundry Basket",
            "Ironing Board Cover",
            "Coir Door Mat",
        ),
    ),
    (
        "ELA",
        400,
        15000,
        (
            "Fast Charger 25W",
            "Wireless Earbuds",
            "Power Bank 20000mAh",
            "USB-C Cable 1m",
            "Silicone Phone Case",
            "Glass Screen Protector",
            "Mini Bluetooth Speaker",
            "Basic Smart Watch",
            "Dual Car Charger",
            "Wired Earphones",
            "Laptop Sleeve 15-Inch",
            "Wireless Mouse",
            "Compact Keyboard",
            "Ring Light 10-Inch",
            "Phone Tripod Stand",
            "HDMI Cable 2m",
            "Memory Card 64GB",
            "USB Flash Drive 32GB",
            "Neckband Headset",
            "Car Mobile Holder",
        ),
    ),
)
PRICE_STEP = 10
PRICE_CHANGE_SHARE_BP = 1500  # 15% of products change price once
PRICE_CHANGE_PERCENT = (5, 15)
POPULARITY_EXPONENT = 0.8
WINTER_MONTHS = (11, 12, 1)  # apparel weight x1.5

# --- §5.2 Customers --------------------------------------------------------------------

DEFAULT_CUSTOMERS = 3000
# Daily purchase probability on an ordinary day (seasonality multiplies it).
# (probability, weight); calibrated to about 22,000 invoices for 3,000 customers.
RATE_SEGMENTS = ((0.006, 45), (0.02, 25), (0.07, 18), (0.18, 12))
# Probability of becoming inactive after each order, (probability, weight).
DROPOUT_SEGMENTS = ((0.01, 30), (0.04, 25), (0.25, 20), (0.70, 25))
GUEST_SHARE_BP = 300  # 3% of sale invoices
CITY_TIERS = (("Karachi", 35, 150), ("major", 45, 200), ("elsewhere", 20, 250))
MAJOR_CITIES = (
    "Lahore",
    "Islamabad",
    "Rawalpindi",
    "Faisalabad",
    "Multan",
    "Peshawar",
    "Hyderabad",
    "Quetta",
)

# --- §5.3 Orders and returns -----------------------------------------------------------

LINE_WEIGHTS = ((1, 35), (2, 25), (3, 17), (4, 11), (5, 7), (6, 5))
QUANTITY_WEIGHTS = ((1, 55), (2, 25), (3, 10), (4, 6), (5, 4))
BULK_SHARE = 0.005
BULK_RANGE = (10, 20)
COD_SHARE = 0.65
REFUSAL_PROBABILITY = 0.03
ORDINARY_RETURN_PROBABILITY = 0.0464
REFUSED_RETURN_DAYS = (2, 10)
ORDINARY_RETURN_DAYS = (3, 21)
HOUR_WEIGHTS = (3, 2, 1, 1, 1, 1, 1, 2, 4, 6, 8, 10, 12, 14, 14, 13, 11, 10, 11, 13, 15, 15, 13, 8)
# Approximate festival dates; the data is synthetic.
EID_AL_FITR = (date(2024, 4, 10), date(2025, 3, 31))
EID_AL_ADHA = (date(2024, 6, 17), date(2025, 6, 7))

# --- §5.4 Non-product lines ------------------------------------------------------------

FREE_DELIVERY_FROM = 10_000
COD_FEE_BELOW = 10_000
COD_FEE = 75
DELIVERY = ("DELIVERY", "Delivery Charge")
COD_FEE_LINE = ("COD-FEE", "Cash on Delivery Fee")

# --- §6 Faults and conditions (dict order is the allocation order) ---------------------

FAULT_RATES_BP = {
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
CONDITION_RATES_BP = {"URDU_DIGITS": 5, "DATE_SLASH_DMY": 5}
TYPE_FAULT_CODES = ("QTY_UNPARSEABLE", "QTY_FRACTIONAL", "PRICE_UNPARSEABLE")
FIELD_OF = {
    "QTY_UNPARSEABLE": "Quantity",
    "QTY_FRACTIONAL": "Quantity",
    "PRICE_UNPARSEABLE": "Price",
    "INVOICE_BLANK": "Invoice",
    "PRICE_NEGATIVE": "Price",
    "PRICE_OUTLIER": "Price",
    "SIGN_CONFLICT_SALE": "Quantity",
    "SIGN_CONFLICT_RETURN": "Quantity",
    "DUPLICATE_ROW": "*",
    "DATE_INVALID": "InvoiceDate",
    "DATE_ORDER_CONFLICT": "InvoiceDate",
    "DATE_ONLY": "InvoiceDate",
    "DATE_UNSUPPORTED": "InvoiceDate",
    "URDU_DIGITS": "Quantity",
    "DATE_SLASH_DMY": "InvoiceDate",
}
ISOLATED_BEHAVIOUR = {
    "QTY_UNPARSEABLE": "TypeConversionError: the whole batch fails",
    "QTY_FRACTIONAL": "TypeConversionError: the whole batch fails",
    "PRICE_UNPARSEABLE": "TypeConversionError: the whole batch fails",
    "INVOICE_BLANK": "Date SAFE when the date is valid; is_cancellation = NA",
    "PRICE_NEGATIVE": "Accepted unchanged; no finding",
    "PRICE_OUTLIER": "Accepted unchanged; no finding",
    "SIGN_CONFLICT_SALE": "Accepted; is_cancellation follows the invoice prefix (false)",
    "SIGN_CONFLICT_RETURN": "Accepted; is_cancellation follows the invoice prefix (true)",
    "DUPLICATE_ROW": "Both rows staged and interpreted as separate positions",
    "DATE_INVALID": "Row UNRESOLVED, INVALID_CALENDAR_DATE",
    "DATE_ORDER_CONFLICT": "Row UNRESOLVED, DATE_ORDER_CONFLICT",
    "DATE_ONLY": "Row UNRESOLVED, DATE_ONLY",
    "DATE_UNSUPPORTED": "Row UNRESOLVED, UNSUPPORTED_DATE_FORMAT",
    "URDU_DIGITS": "Parsed correctly",
    "DATE_SLASH_DMY": "Row SAFE, read under the DMY profile",
    "NON_PRODUCT": "Accepted; non-product line (D5)",
}
NUMBER_WORDS = (
    "",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
    "twenty",
)
MONTHS = ("", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
URDU_DIGIT_TABLE = str.maketrans({str(n): chr(0x06F0 + n) for n in range(10)})
PRODUCT_LINE_MODE = "product-lines"
WHOLE_FILE_MODE = "whole-file"
MAX_SCALE_PERCENT = 1000


class InsufficientEligibleRows(ValueError):
    """A code has fewer eligible clean rows than its target count."""


@dataclass
class Config:
    seed: int = DEFAULT_SEED
    customers: int = DEFAULT_CUSTOMERS
    mode: str = PRODUCT_LINE_MODE
    xlsx: bool = True
    stem: str = DEFAULT_STEM


@dataclass(slots=True)
class CleanRow:
    invoice: str
    stock_code: str
    description: str
    quantity: int
    dt: datetime
    price: int
    customer: str  # "" for guest checkout
    kind: str  # "sale", "return" or "non_product"
    line_no: int
    cod: bool
    city: str
    refused: bool = False
    sale_row: int | None = None  # for returns: clean index of the sale line
    _sale: object = field(default=None, repr=False)

    def values(self) -> list[str]:
        return [
            self.invoice,
            self.stock_code,
            self.description,
            str(self.quantity),
            format_datetime(self.dt),
            str(self.price),
            self.customer,
            COUNTRY,
        ]


@dataclass(frozen=True, slots=True)
class Event:
    code: str
    field: str
    injected: str
    clean: str


@dataclass
class Dataset:
    config: Config
    variant: str  # "full" or "no-type-faults"
    clean: list[CleanRow]
    events: dict[int, Event]  # clean index -> field fault or condition
    duplicates: list[int]  # clean indexes copied by DUPLICATE_ROW
    targets: dict[str, int]
    scale_percent: int | None
    file_rows: list[list[str]]
    manifest: list[dict[str, str]]
    summary: dict


def format_datetime(dt: datetime) -> str:
    return f"{dt.year:04d}-{dt.month:02d}-{dt.day:02d} {dt.hour:02d}:{dt.minute:02d}:00"


def _round_half_up(numerator: int, denominator: int) -> int:
    return (2 * numerator + denominator) // (2 * denominator)


# --- §5 Clean generation ---------------------------------------------------------------


def _season(day: date) -> int:
    """Demand multiplier in tenths (10 = an ordinary day)."""
    for eid in EID_AL_FITR + EID_AL_ADHA:
        if timedelta(days=1) <= eid - day <= timedelta(days=14):
            return 18
    if day.month == 11 and day.day == 11:
        return 25
    if day.month == 11 and 24 <= day.day <= 30:
        return 16
    if day.month == 8 and 10 <= day.day <= 14:
        return 15
    return 10


def _day(index: int) -> date:
    return PERIOD_START.date() + timedelta(days=index)


def _build_catalogue(rng: random.Random) -> list[dict]:
    products = []
    for prefix, low, high, names in CATALOGUE:
        grid = list(range(low, high + 1, PRICE_STEP))
        weights = [1 / price for price in grid]  # density 1/x: log-uniform on the grid
        for number, name in enumerate(names, start=1):
            products.append(
                {
                    "stock_code": f"{prefix}-{number:04d}",
                    "description": name,
                    "category": prefix,
                    "price": rng.choices(grid, weights)[0],
                    "change_day": None,
                    "new_price": None,
                }
            )
    changed = _round_half_up(len(products) * PRICE_CHANGE_SHARE_BP, 10_000)
    for index in sorted(rng.sample(range(len(products)), changed)):
        product = products[index]
        percent = rng.randint(*PRICE_CHANGE_PERCENT) * rng.choice((-1, 1))
        product["change_day"] = rng.randrange(1, PERIOD_DAYS)
        product["new_price"] = _round_half_up(product["price"] * (100 + percent), 1000) * 10
    ranks = list(range(1, len(products) + 1))
    rng.shuffle(ranks)
    for product, rank in zip(products, ranks, strict=True):
        product["rank"] = rank
        weight = round(1_000_000 / rank**POPULARITY_EXPONENT)
        product["weight"] = 2 * weight
        product["winter_weight"] = (3 if product["category"] == "APP" else 2) * weight
    return products


def _draw_city(rng: random.Random) -> str:
    tier = rng.choices([t[0] for t in CITY_TIERS], [t[1] for t in CITY_TIERS])[0]
    if tier == "major":
        return rng.choice(MAJOR_CITIES)
    return "Karachi" if tier == "Karachi" else "Elsewhere"


def _delivery_price(city: str) -> int:
    if city == "Karachi":
        return CITY_TIERS[0][2]
    return CITY_TIERS[1][2] if city in MAJOR_CITIES else CITY_TIERS[2][2]


def _invoice_days(rng: random.Random, customers: int) -> list[tuple[int, str, str]]:
    """(day index, customer code or "", city) per sale invoice."""
    season = [_season(_day(i)) / 10 for i in range(PERIOD_DAYS)]
    invoices = []
    for number in range(1, customers + 1):
        code = f"PKC-{number:06d}"
        city = _draw_city(rng)
        rate = rng.choices([s[0] for s in RATE_SEGMENTS], [s[1] for s in RATE_SEGMENTS])[0]
        dropout = rng.choices([s[0] for s in DROPOUT_SEGMENTS], [s[1] for s in DROPOUT_SEGMENTS])[0]
        day = rng.randrange(PERIOD_DAYS)
        invoices.append((day, code, city))
        while rng.random() >= dropout:
            day += 1
            while day < PERIOD_DAYS and rng.random() >= rate * season[day]:
                day += 1
            if day >= PERIOD_DAYS:
                break
            invoices.append((day, code, city))
    guests = _round_half_up(len(invoices) * GUEST_SHARE_BP, 10_000 - GUEST_SHARE_BP)
    season_weights = [_season(_day(i)) for i in range(PERIOD_DAYS)]
    for day in rng.choices(range(PERIOD_DAYS), season_weights, k=guests):
        invoices.append((day, "", _draw_city(rng)))
    return invoices


def _return_time(rng: random.Random, sale: datetime, days: tuple[int, int]) -> datetime:
    day = sale.date() + timedelta(days=rng.randint(*days))
    hour = rng.choices(range(24), HOUR_WEIGHTS)[0]
    return datetime(day.year, day.month, day.day, hour, rng.randrange(60))


def build_clean_rows(config: Config, rng: random.Random) -> tuple[list[CleanRow], dict]:
    """Generate and sort the clean rows (§5). Returns the rows and model facts."""
    products = _build_catalogue(rng)
    invoices = _invoice_days(rng, config.customers)
    timed = []
    for order, (day, customer, city) in enumerate(invoices):
        when = _day(day)
        hour = rng.choices(range(24), HOUR_WEIGHTS)[0]
        moment = datetime(when.year, when.month, when.day, hour, rng.randrange(60))
        timed.append((moment, order, customer, city))
    timed.sort()

    rows: list[CleanRow] = []
    facts = Counter()
    for number, (moment, _order, customer, city) in enumerate(timed, start=100_001):
        invoice = f"PK-{number:06d}"
        key = "winter_weight" if moment.month in WINTER_MONTHS else "weight"
        weights = [p[key] for p in products]
        wanted = rng.choices([w[0] for w in LINE_WEIGHTS], [w[1] for w in LINE_WEIGHTS])[0]
        chosen: list[int] = []
        while len(chosen) < wanted:
            pick = rng.choices(range(len(products)), weights)[0]
            if pick not in chosen:
                chosen.append(pick)
        lines = []
        for line_no, index in enumerate(chosen, start=1):
            product = products[index]
            if rng.random() < BULK_SHARE:
                quantity = rng.randint(*BULK_RANGE)
            else:
                quantity = rng.choices(
                    [q[0] for q in QUANTITY_WEIGHTS], [q[1] for q in QUANTITY_WEIGHTS]
                )[0]
            price = product["price"]
            if (
                product["change_day"] is not None
                and (moment.date() - _day(0)).days >= product["change_day"]
            ):
                price = product["new_price"]
            lines.append(
                CleanRow(
                    invoice,
                    product["stock_code"],
                    product["description"],
                    quantity,
                    moment,
                    price,
                    customer,
                    "sale",
                    line_no,
                    False,
                    city,
                )
            )
        cod = rng.random() < COD_SHARE
        for line in lines:
            line.cod = cod
        rows.extend(lines)
        facts["sale_invoices"] += 1
        facts["guest_invoices"] += customer == ""
        facts["cod_invoices"] += cod

        returns: list[tuple[CleanRow, int]] = []
        when = None
        refused = cod and rng.random() < REFUSAL_PROBABILITY
        if refused:
            when = _return_time(rng, moment, REFUSED_RETURN_DAYS)
            returns = [(line, line.quantity) for line in lines]
        else:
            picked = [line for line in lines if rng.random() < ORDINARY_RETURN_PROBABILITY]
            if picked:
                when = _return_time(rng, moment, ORDINARY_RETURN_DAYS)
                returns = [(line, rng.randint(1, line.quantity)) for line in picked]
        if returns and when > PERIOD_END:
            facts["returns_cut_at_period_end"] += 1
            returns = []
        for line_no, (line, quantity) in enumerate(returns, start=1):
            rows.append(
                CleanRow(
                    f"C-{invoice}",
                    line.stock_code,
                    line.description,
                    -quantity,
                    when,
                    line.price,
                    customer,
                    "return",
                    line_no,
                    cod,
                    city,
                    refused=refused,
                    _sale=line,
                )
            )
        facts["refused_invoices"] += bool(returns) and refused

        subtotal = sum(line.price * line.quantity for line in lines)
        extra = []
        if subtotal < FREE_DELIVERY_FROM:
            extra.append((DELIVERY, _delivery_price(city)))
        if cod and subtotal < COD_FEE_BELOW:
            extra.append((COD_FEE_LINE, COD_FEE))
        for offset, ((code, description), price) in enumerate(extra, start=len(lines) + 1):
            rows.append(
                CleanRow(
                    invoice,
                    code,
                    description,
                    1,
                    moment,
                    price,
                    customer,
                    "non_product",
                    offset,
                    cod,
                    city,
                )
            )

    rows.sort(key=lambda r: (format_datetime(r.dt), r.invoice, r.line_no))
    position = {id(row): index for index, row in enumerate(rows)}
    for row in rows:
        if row._sale is not None:
            row.sale_row = position[id(row._sale)]
            row._sale = None
    return rows, {"products": products, "facts": dict(facts)}


# --- §6 Allocation and injection -------------------------------------------------------


def is_eligible(code: str, row: CleanRow) -> bool:
    if row.kind not in ("sale", "return"):
        return False
    if code == "SIGN_CONFLICT_SALE":
        return row.kind == "sale"
    if code == "SIGN_CONFLICT_RETURN":
        return row.kind == "return"
    if code == "DATE_ORDER_CONFLICT":
        return row.dt.day >= 13
    if code == "DATE_SLASH_DMY":
        return row.dt.day <= 12 and row.dt.day != row.dt.month
    return True


def compute_targets(
    product_lines: int, clean_rows: int, mode: str = PRODUCT_LINE_MODE
) -> tuple[dict[str, int], int | None]:
    """Effective targets for the full variant (§6.2), in allocation order."""
    if mode == PRODUCT_LINE_MODE:
        scale = None
        faults = {
            code: _round_half_up(bp * product_lines, 10_000) for code, bp in FAULT_RATES_BP.items()
        }
    elif mode == WHOLE_FILE_MODE:
        for scale in range(100, MAX_SCALE_PERCENT + 1):
            faults = {
                code: _round_half_up(bp * product_lines * scale, 1_000_000)
                for code, bp in FAULT_RATES_BP.items()
            }
            if 100 * sum(faults.values()) >= 3 * (clean_rows + faults["DUPLICATE_ROW"]):
                break
        else:
            raise ValueError("No scale up to 10x reaches 3% of the file.")
    else:
        raise ValueError(f"Unknown fault denominator mode: {mode!r}")
    conditions = {
        code: _round_half_up(bp * product_lines, 10_000) for code, bp in CONDITION_RATES_BP.items()
    }
    return {**faults, **conditions}, scale


def allocate(rows: list[CleanRow], targets: dict[str, int], rng: random.Random) -> dict[int, str]:
    """Clean index -> code, sampled without replacement in target order."""
    chosen: dict[int, str] = {}
    for code, target in targets.items():
        eligible = [i for i, row in enumerate(rows) if i not in chosen and is_eligible(code, row)]
        if len(eligible) < target:
            raise InsufficientEligibleRows(
                f"{code}: {target} rows wanted, {len(eligible)} eligible"
            )
        for index in rng.sample(eligible, target):
            chosen[index] = code
    return chosen


def injected_value(code: str, row: CleanRow, rng: random.Random) -> str:
    """The defining relationship of §6.3: the injected value for a clean row."""
    q, p, dt = row.quantity, row.price, row.dt
    year, month, day = f"{dt.year:04d}", f"{dt.month:02d}", f"{dt.day:02d}"
    clock = f"{dt.hour:02d}:{dt.minute:02d}"
    if code == "QTY_UNPARSEABLE":
        return rng.choice((NUMBER_WORDS[q], f"{q} pcs")) if q > 0 else f"-{-q} pcs"
    if code == "QTY_FRACTIONAL":
        return f"{q}.5"
    if code == "PRICE_UNPARSEABLE":
        if p < 1000:
            return f"Rs. {p}"
        grouped = f"{p:,}"
        return rng.choice((f"Rs. {grouped}", grouped, grouped.replace(",", ".") + ",00"))
    if code == "INVOICE_BLANK":
        return " " * rng.randint(1, 3)
    if code == "PRICE_NEGATIVE":
        return str(-p)
    if code == "PRICE_OUTLIER":
        return str(10 * p)
    if code in ("SIGN_CONFLICT_SALE", "SIGN_CONFLICT_RETURN"):
        return str(-q)
    if code == "DATE_INVALID":
        if dt.month == 2 or dt.month not in (4, 6, 9, 11):
            month_day = "02-30"
        else:
            month_day = f"{month}-31"
        return f"{year}-{month_day} {clock}:00"
    if code == "DATE_ORDER_CONFLICT":
        return f"{month}/{day}/{year} {clock}"
    if code == "DATE_ONLY":
        return f"{year}-{month}-{day}"
    if code == "DATE_UNSUPPORTED":
        return f"{dt.day} {MONTHS[dt.month]} {year} {clock}"
    if code == "URDU_DIGITS":
        return str(q).translate(URDU_DIGIT_TABLE)
    if code == "DATE_SLASH_DMY":
        return f"{day}/{month}/{year} {clock}"
    raise ValueError(f"No injected value for {code!r}")


def _clean_value(row: CleanRow, column: str) -> str:
    return row.values()[HEADERS.index(column)]


# --- Assembly --------------------------------------------------------------------------


def _assemble(
    config: Config,
    variant: str,
    clean: list[CleanRow],
    events: dict[int, Event],
    duplicates: list[int],
    targets: dict[str, int],
    scale: int | None,
    model: dict,
) -> Dataset:
    duplicate_set = set(duplicates)
    file_rows: list[list[str]] = []
    origin: list[tuple[int, str | None]] = []  # (clean index, event kind on this file row)
    for index, row in enumerate(clean):
        values = row.values()
        event = events.get(index)
        if event is not None:
            values[HEADERS.index(event.field)] = event.injected
        file_rows.append(values)
        origin.append((index, "event" if event else None))
        if index in duplicate_set:
            file_rows.append(row.values())
            origin.append((index, "copy"))

    sheets: list[tuple[str, int]] = []
    sheet_of: list[tuple[str, int]] = []
    if config.xlsx:
        counts: Counter = Counter()
        for index, _kind in origin:
            name = f"Year {clean[index].dt.year}"
            counts[name] += 1
            sheet_of.append((name, counts[name] + 1))
        sheets = sorted(counts.items())

    manifest: list[dict[str, str]] = []
    for data_row, (index, kind) in enumerate(origin):
        row = clean[index]
        line = {
            "data_row": str(data_row),
            "csv_line": str(data_row + 2),
            "sheet": sheet_of[data_row][0] if sheet_of else "",
            "sheet_row": str(sheet_of[data_row][1]) if sheet_of else "",
            "reference_row": "",
        }
        if kind == "copy":
            line.update(code="DUPLICATE_ROW", field="*", injected_value="", clean_value="")
            line["reference_row"] = str(data_row - 1)
        elif kind == "event":
            event = events[index]
            line.update(
                code=event.code,
                field=event.field,
                injected_value=event.injected,
                clean_value=event.clean,
            )
        elif row.kind == "non_product":
            line.update(
                code="NON_PRODUCT",
                field="StockCode",
                injected_value=row.stock_code,
                clean_value=row.stock_code,
            )
        else:
            continue
        line["isolated_behaviour"] = ISOLATED_BEHAVIOUR[line["code"]]
        manifest.append({column: line[column] for column in MANIFEST_COLUMNS})

    dataset = Dataset(
        config, variant, clean, events, duplicates, targets, scale, file_rows, manifest, {}
    )
    dataset.summary = _summary(dataset, sheets, model)
    return dataset


def generate(config: Config) -> Dataset:
    """Build the full dataset in memory, following the approved specification."""
    rng = random.Random(config.seed)
    clean, model = build_clean_rows(config, rng)
    product_lines = sum(row.kind in ("sale", "return") for row in clean)
    if product_lines == 0:
        raise ValueError("The model produced no product lines.")
    targets, scale = compute_targets(product_lines, len(clean), config.mode)
    allocation = allocate(clean, targets, rng)
    events: dict[int, Event] = {}
    duplicates: list[int] = []
    for code in targets:
        for index in sorted(i for i, c in allocation.items() if c == code):
            if code == "DUPLICATE_ROW":
                duplicates.append(index)
                continue
            column = FIELD_OF[code]
            value = injected_value(code, clean[index], rng)
            events[index] = Event(code, column, value, _clean_value(clean[index], column))
    duplicates.sort()
    return _assemble(config, "full", clean, events, duplicates, targets, scale, model)


def derive_no_type_fault_variant(dataset: Dataset) -> Dataset:
    """O4: restore the type-fault fields; keep every other event and position (§6.2)."""
    events = {i: e for i, e in dataset.events.items() if e.code not in TYPE_FAULT_CODES}
    targets = {c: (0 if c in TYPE_FAULT_CODES else t) for c, t in dataset.targets.items()}
    config = Config(
        dataset.config.seed,
        dataset.config.customers,
        dataset.config.mode,
        False,
        f"{dataset.config.stem}_no_type_faults",
    )
    model = dataset.summary["_model"]
    return _assemble(
        config,
        "no-type-faults",
        dataset.clean,
        events,
        dataset.duplicates,
        targets,
        dataset.scale_percent,
        model,
    )


# --- Summary ---------------------------------------------------------------------------


def _batches(sizes: list[tuple[str, int]], type_rows: list[tuple[str, int]]) -> dict:
    """Predicted per-batch results (§6.1). sizes: (part, rows); type_rows: (part, index)."""
    batches = []
    for part, rows in sizes:
        for start in range(0, rows, BATCH_SIZE):
            batches.append({"part": part, "rows": min(BATCH_SIZE, rows - start), "start": start})
    for number, batch in enumerate(batches):
        batch["batch"] = number
        batch["type_faults"] = sum(
            1
            for part, index in type_rows
            if part == batch["part"] and batch["start"] <= index < batch["start"] + batch["rows"]
        )
    first = next((b["batch"] for b in batches if b["type_faults"]), None)
    for batch in batches:
        if first is None or batch["batch"] < first:
            batch["predicted"] = "complete"
        elif batch["batch"] == first:
            batch["predicted"] = "staged, then fails with TYPE_CONVERSION_ERROR"
        else:
            batch["predicted"] = "not read"
        del batch["start"]
    return {"first_failing_batch": first, "batches": batches}


def _summary(dataset: Dataset, sheets: list[tuple[str, int]], model: dict) -> dict:
    clean = dataset.clean
    facts = model["facts"]
    product_lines = sum(row.kind in ("sale", "return") for row in clean)
    sale_lines = sum(row.kind == "sale" for row in clean)
    return_lines = sum(row.kind == "return" for row in clean)
    counts = Counter(event.code for event in dataset.events.values())
    counts["DUPLICATE_ROW"] = len(dataset.duplicates)
    fault_total = sum(counts[code] for code in FAULT_RATES_BP)
    type_total = sum(counts[code] for code in TYPE_FAULT_CODES)
    file_rows = len(dataset.file_rows)

    per_customer = Counter()
    for row in clean:
        if row.kind == "sale" and row.line_no == 1 and row.customer:
            per_customer[row.customer] += 1
    ordered = sorted(per_customer.values(), reverse=True)
    top = ordered[: max(1, len(ordered) // 10)]
    cities = Counter(
        row.city for row in clean if row.kind == "sale" and row.line_no == 1 and row.customer
    )

    cutoff = datetime(2025, 12, 11)
    late_sales = sum(row.kind == "sale" and row.dt >= cutoff for row in clean)
    late_returns = sum(row.kind == "return" and clean[row.sale_row].dt >= cutoff for row in clean)

    type_rows = [
        (index, manifest["sheet"], int(manifest["sheet_row"] or 0))
        for index, manifest in enumerate(dataset.manifest)
        if manifest["code"] in TYPE_FAULT_CODES
    ]
    csv_layout = _batches(
        [("csv", file_rows)],
        [("csv", int(dataset.manifest[i]["data_row"])) for i, _s, _r in type_rows],
    )
    layouts = {"csv": csv_layout}
    if sheets:
        layouts["xlsx"] = _batches(sheets, [(s, r - 2) for _i, s, r in type_rows])

    products = model["products"]
    return {
        "dataset": dataset.config.stem,
        "variant": dataset.variant,
        "shop": SHOP_NAME,
        "generator_version": GENERATOR_VERSION,
        "python_version": platform.python_version(),
        "seed": dataset.config.seed,
        "options": {
            "customers": dataset.config.customers,
            "fault_denominator": dataset.config.mode,
            "xlsx": dataset.config.xlsx,
        },
        "parameters": {
            "period": [format_datetime(PERIOD_START), format_datetime(PERIOD_END)],
            "catalogue": [[c[0], c[1], c[2], len(c[3])] for c in CATALOGUE],
            "price_draw": "log-uniform on a PKR 10 grid (weights 1/price)",
            "price_change_share_bp": PRICE_CHANGE_SHARE_BP,
            "price_change_percent": list(PRICE_CHANGE_PERCENT),
            "popularity_exponent": POPULARITY_EXPONENT,
            "winter_apparel_multiplier": 1.5,
            "rate_segments": [list(s) for s in RATE_SEGMENTS],
            "dropout_segments": [list(s) for s in DROPOUT_SEGMENTS],
            "guest_share_bp": GUEST_SHARE_BP,
            "city_tiers": [list(t) for t in CITY_TIERS],
            "line_weights": [list(w) for w in LINE_WEIGHTS],
            "quantity_weights": [list(w) for w in QUANTITY_WEIGHTS],
            "bulk_share": BULK_SHARE,
            "bulk_range": list(BULK_RANGE),
            "cod_share": COD_SHARE,
            "refusal_probability": REFUSAL_PROBABILITY,
            "ordinary_return_probability": ORDINARY_RETURN_PROBABILITY,
            "refused_return_days": list(REFUSED_RETURN_DAYS),
            "ordinary_return_days": list(ORDINARY_RETURN_DAYS),
            "free_delivery_from": FREE_DELIVERY_FROM,
            "cod_fee_below": COD_FEE_BELOW,
            "cod_fee": COD_FEE,
            "batch_size": BATCH_SIZE,
        },
        "counts": {
            "file_rows": file_rows,
            "clean_rows": len(clean),
            "clean_product_lines": product_lines,
            "sale_lines": sale_lines,
            "return_lines": return_lines,
            "refused_return_lines": sum(row.kind == "return" and row.refused for row in clean),
            "delivery_lines": sum(row.stock_code == DELIVERY[0] for row in clean),
            "cod_fee_lines": sum(row.stock_code == COD_FEE_LINE[0] for row in clean),
            "duplicate_copies": len(dataset.duplicates),
            "sale_invoices": facts.get("sale_invoices", 0),
            "guest_invoices": facts.get("guest_invoices", 0),
            "cod_invoices": facts.get("cod_invoices", 0),
            "refused_invoices": facts.get("refused_invoices", 0),
            "returns_cut_at_period_end": facts.get("returns_cut_at_period_end", 0),
            "return_share_of_sale_lines": round(return_lines / sale_lines, 4),
            "guest_share_of_sale_invoices": round(
                facts.get("guest_invoices", 0) / facts["sale_invoices"], 4
            ),
        },
        "december_2025_return_dip": {
            "sale_lines_from_2025_12_11": late_sales,
            "their_return_lines": late_returns,
        },
        "customers": {
            "with_invoices": len(per_customer),
            "one_time_share": (
                round(sum(v == 1 for v in ordered) / len(ordered), 4) if ordered else 0
            ),
            "top_10_percent_invoice_share": round(sum(top) / sum(ordered), 4) if ordered else 0,
            "customer_invoices": sum(ordered),
        },
        "cities": dict(sorted(cities.items())),
        "price_changes": [
            {
                "stock_code": p["stock_code"],
                "old_price": p["price"],
                "new_price": p["new_price"],
                "from": _day(p["change_day"]).isoformat(),
            }
            for p in products
            if p["change_day"] is not None
        ],
        "faults": {
            "mode": dataset.config.mode,
            "scale_percent": dataset.scale_percent,
            "targets": dict(dataset.targets),
            "actual": {code: counts.get(code, 0) for code in dataset.targets},
            "fault_total": fault_total,
            "type_fault_total": type_total,
            "product_line_ratio": round(fault_total / product_lines, 6),
            "whole_file_ratio": round(fault_total / file_rows, 6),
        },
        "guest_checkout": "not a fault; counted in counts.guest_invoices",
        "predicted_batches": {
            "note": "Predictions for the current pipeline until an ingestion run confirms them.",
            **layouts,
        },
        "sheets": dict(sheets),
        "_model": model,
    }


# --- Output ----------------------------------------------------------------------------


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def output_paths(output_dir: Path, stem: str, xlsx: bool) -> dict[str, Path]:
    paths = {
        "csv": output_dir / f"{stem}.csv",
        "manifest": output_dir / f"{stem}_manifest.csv",
        "summary": output_dir / f"{stem}_summary.json",
    }
    if xlsx:
        paths["xlsx"] = output_dir / f"{stem}.xlsx"
    return paths


def _write_csv(path: Path, header, rows) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def _write_xlsx(path: Path, dataset: Dataset) -> None:
    from openpyxl import Workbook

    workbook = Workbook(write_only=True)
    sheets = {}
    customer = HEADERS.index("Customer ID")
    for clean_index, values in _file_rows_with_clean_index(dataset):
        name = f"Year {dataset.clean[clean_index].dt.year}"
        if name not in sheets:
            sheets[name] = workbook.create_sheet(name)
            sheets[name].append(list(HEADERS))
        cells = list(values)
        if cells[customer] == "":
            cells[customer] = None
        sheets[name].append(cells)
    workbook.save(path)


def _file_rows_with_clean_index(dataset: Dataset):
    duplicate_set = set(dataset.duplicates)
    rows = iter(dataset.file_rows)
    for index in range(len(dataset.clean)):
        yield index, next(rows)
        if index in duplicate_set:
            yield index, next(rows)


def write_dataset(dataset: Dataset, output_dir: Path, *, overwrite: bool = False) -> dict:
    """Write the files of one dataset variant; returns their paths."""
    output_dir = Path(output_dir)
    paths = output_paths(output_dir, dataset.config.stem, dataset.config.xlsx)
    existing = [p.name for p in paths.values() if p.exists()]
    if existing and not overwrite:
        raise FileExistsError(f"Refusing to overwrite: {', '.join(existing)}")
    output_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(paths["csv"], HEADERS, dataset.file_rows)
    _write_csv(
        paths["manifest"],
        MANIFEST_COLUMNS,
        ([line[c] for c in MANIFEST_COLUMNS] for line in dataset.manifest),
    )
    if dataset.config.xlsx:
        _write_xlsx(paths["xlsx"], dataset)
    summary = {k: v for k, v in dataset.summary.items() if k != "_model"}
    summary["files"] = {p.name: _sha256(p) for key, p in paths.items() if key != "summary"}
    with paths["summary"].open("w", encoding="utf-8", newline="") as handle:
        handle.write(json.dumps(summary, indent=2, sort_keys=True, ensure_ascii=True) + "\n")
    return paths


# --- CLI -------------------------------------------------------------------------------


def _inside_repository(path: Path) -> bool:
    try:
        path.resolve().relative_to(REPO_ROOT)
    except ValueError:
        return False
    return True


def main(argv: list[str] | None = None, *, out=None) -> int:
    out = out or sys.stdout
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--customers", type=int, default=DEFAULT_CUSTOMERS)
    parser.add_argument(
        "--fault-denominator",
        choices=(PRODUCT_LINE_MODE, WHOLE_FILE_MODE),
        default=PRODUCT_LINE_MODE,
    )
    parser.add_argument("--no-xlsx", action="store_true", help="skip the two-sheet workbook")
    parser.add_argument(
        "--no-type-fault-variant", action="store_true", help="skip the O4 variant files"
    )
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    if _inside_repository(args.output_dir):
        print("Refusing to write generated data inside the repository.", file=out)
        return 2
    config = Config(args.seed, args.customers, args.fault_denominator, not args.no_xlsx)
    dataset = generate(config)
    datasets = [dataset]
    if not args.no_type_fault_variant:
        datasets.append(derive_no_type_fault_variant(dataset))
    for item in datasets:
        try:
            paths = write_dataset(item, args.output_dir, overwrite=args.overwrite)
        except FileExistsError as exc:
            print(f"{exc}. Use --overwrite to replace them.", file=out)
            return 2
        faults = item.summary["faults"]
        counts = item.summary["counts"]
        print(
            f"{item.config.stem}: {counts['file_rows']} rows, {faults['fault_total']} faults "
            f"({faults['type_fault_total']} type faults)",
            file=out,
        )
        for path in paths.values():
            print(f"  wrote {path.name}", file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
