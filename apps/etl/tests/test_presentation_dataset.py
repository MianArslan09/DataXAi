"""Volume 4.9 Gate 2: the synthetic presentation dataset generator (spec §8, tests 1-11).

Database-free. The spec's rules are reimplemented here independently of the generator,
so a generator that mislabels or mis-sizes a fault cannot pass by agreeing with itself.
"""

import csv
import io
import random
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook
from scripts import generate_presentation_dataset as gen

from etl.exceptions import TypeConversionError
from etl.sources import CANONICAL_COLUMNS, CsvSource, SourceBatch
from etl.transforms import AliasMapper, DateNormalizer
from etl.transforms.date_contract import SourceDateProfile

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE_STEM = "pk_presentation_sample"
SAMPLE_CUSTOMERS = 12
MEDIUM_CUSTOMERS = 300
PROFILE = SourceDateProfile(
    name="pk-presentation",
    date_order="DMY",
    timezone="Asia/Karachi",
    provenance="Synthetic presentation data; times generated as Pakistan Standard Time.",
)
PERIOD_START = datetime(2024, 1, 1, 0, 0)
PERIOD_END = datetime(2025, 12, 31, 23, 59)
FAULT_BP = {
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
CONDITION_BP = {"URDU_DIGITS": 5, "DATE_SLASH_DMY": 5}
TYPE_CODES = {"QTY_UNPARSEABLE", "QTY_FRACTIONAL", "PRICE_UNPARSEABLE"}
REQUIRED_FIELD = {
    "QTY_UNPARSEABLE": "Quantity",
    "QTY_FRACTIONAL": "Quantity",
    "PRICE_UNPARSEABLE": "Price",
    "INVOICE_BLANK": "Invoice",
    "PRICE_NEGATIVE": "Price",
    "PRICE_OUTLIER": "Price",
    "SIGN_CONFLICT_SALE": "Quantity",
    "SIGN_CONFLICT_RETURN": "Quantity",
    "DATE_INVALID": "InvoiceDate",
    "DATE_ORDER_CONFLICT": "InvoiceDate",
    "DATE_ONLY": "InvoiceDate",
    "DATE_UNSUPPORTED": "InvoiceDate",
    "URDU_DIGITS": "Quantity",
    "DATE_SLASH_DMY": "InvoiceDate",
}
DATE_ISSUE = {
    "DATE_INVALID": "INVALID_CALENDAR_DATE",
    "DATE_ORDER_CONFLICT": "DATE_ORDER_CONFLICT",
    "DATE_ONLY": "DATE_ONLY",
    "DATE_UNSUPPORTED": "UNSUPPORTED_DATE_FORMAT",
}
WORDS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen twenty"
).split()
MONTH_ABBR = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


# --- Independent implementations of the spec ------------------------------------------


def half_up(numerator, denominator):
    return int(Decimal(numerator) / Decimal(denominator) + Decimal("0.5"))


def expected_targets(product_lines, clean_rows, mode="product-lines", variant="full"):
    """§6.2, written separately from the generator."""
    if mode == "product-lines":
        faults = {c: half_up(bp * product_lines, 10_000) for c, bp in FAULT_BP.items()}
    else:
        scale = 100
        while True:
            faults = {
                c: half_up(bp * product_lines * scale, 1_000_000) for c, bp in FAULT_BP.items()
            }
            if 100 * sum(faults.values()) >= 3 * (clean_rows + faults["DUPLICATE_ROW"]):
                break
            scale += 1
    if variant == "no-type-faults":
        faults.update({c: 0 for c in TYPE_CODES})
    conditions = {c: half_up(bp * product_lines, 10_000) for c, bp in CONDITION_BP.items()}
    return {**faults, **conditions}


def eligible(code, row):
    """§6 eligibility for a clean CSV row (a dict of the eight headers)."""
    if row["StockCode"] in ("DELIVERY", "COD-FEE"):
        return False
    is_return = row["Invoice"].startswith("C-")
    day, month = int(row["InvoiceDate"][8:10]), int(row["InvoiceDate"][5:7])
    return {
        "SIGN_CONFLICT_SALE": not is_return,
        "SIGN_CONFLICT_RETURN": is_return,
        "DATE_ORDER_CONFLICT": day >= 13,
        "DATE_SLASH_DMY": day <= 12 and day != month,
    }.get(code, True)


def grouped(number):
    digits = str(number)
    parts = []
    while len(digits) > 3:
        parts.insert(0, digits[-3:])
        digits = digits[:-3]
    return ",".join([digits, *parts])


def relationship_holds(code, clean, injected):
    """§6.3 defining relationship between a clean row and the injected value."""
    q, p = int(clean["Quantity"]), int(clean["Price"])
    stamp = clean["InvoiceDate"]
    y, mo, d, hh, mi = stamp[0:4], stamp[5:7], stamp[8:10], stamp[11:13], stamp[14:16]
    if code == "QTY_UNPARSEABLE":
        return injected in ({WORDS[q], f"{q} pcs"} if q > 0 else {f"-{-q} pcs"})
    if code == "QTY_FRACTIONAL":
        half = Decimal("0.5") if q > 0 else Decimal("-0.5")
        return injected.endswith(".5") and Decimal(injected) == q + half
    if code == "PRICE_UNPARSEABLE":
        if p < 1000:
            return injected == f"Rs. {p}"
        g = grouped(p)
        european = g.replace(",", ".") + ",00"
        return injected in {f"Rs. {g}", g, european}
    if code == "INVOICE_BLANK":
        return injected in {" ", "  ", "   "}
    if code == "PRICE_NEGATIVE":
        return int(injected) == -p
    if code == "PRICE_OUTLIER":
        return int(injected) == 10 * p
    if code == "SIGN_CONFLICT_SALE":
        return q > 0 and not clean["Invoice"].startswith("C-") and int(injected) == -q
    if code == "SIGN_CONFLICT_RETURN":
        return q < 0 and clean["Invoice"].startswith("C-") and int(injected) == -q
    if code == "DATE_INVALID":
        month_day = f"{mo}-31" if mo in ("04", "06", "09", "11") else "02-30"
        return injected == f"{y}-{month_day} {hh}:{mi}:00"
    if code == "DATE_ORDER_CONFLICT":
        return int(d) >= 13 and injected == f"{mo}/{d}/{y} {hh}:{mi}"
    if code == "DATE_ONLY":
        return injected == f"{y}-{mo}-{d}"
    if code == "DATE_UNSUPPORTED":
        return injected == f"{int(d)} {MONTH_ABBR[int(mo) - 1]} {y} {hh}:{mi}"
    if code == "URDU_DIGITS":
        if any(ch.isascii() and ch.isdigit() for ch in injected):
            return False
        ascii_form = "".join(str(unicodedata.digit(ch)) if ch != "-" else ch for ch in injected)
        return ascii_form == str(q) and all(
            ch == "-" or 0x06F0 <= ord(ch) <= 0x06F9 for ch in injected
        )
    if code == "DATE_SLASH_DMY":
        return int(d) <= 12 and int(d) != int(mo) and injected == f"{d}/{mo}/{y} {hh}:{mi}"
    raise AssertionError(f"no relationship for {code}")


# --- Helpers ---------------------------------------------------------------------------


def read_csv_rows(path):
    with Path(path).open(encoding="utf-8", newline="") as handle:
        return list(csv.reader(handle))


def manifest_lines(path):
    with Path(path).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def one_batch(header, rows):
    """A batch read exactly as CsvSource reads it."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    buffer.seek(0)
    frame = pd.read_csv(buffer)
    return SourceBatch(frame, "presentation-test", 0, datetime(2026, 12, 2, tzinfo=timezone.utc))


class Generated:
    def __init__(self, dataset, paths):
        self.dataset = dataset
        self.paths = paths
        rows = read_csv_rows(paths["csv"])
        self.header, self.rows = rows[0], rows[1:]
        self.manifest = manifest_lines(paths["manifest"])
        self.by_row = {int(line["data_row"]): line for line in self.manifest}
        copies = {int(m["data_row"]) for m in self.manifest if m["code"] == "DUPLICATE_ROW"}
        self.aligned = [i for i in range(len(self.rows)) if i not in copies]
        self.clean = [row.values() for row in dataset.clean]


@pytest.fixture(scope="module")
def medium(tmp_path_factory):
    out = tmp_path_factory.mktemp("presentation")
    dataset = gen.generate(gen.Config(customers=MEDIUM_CUSTOMERS, stem="medium"))
    variant = gen.derive_no_type_fault_variant(dataset)
    return (
        Generated(dataset, gen.write_dataset(dataset, out)),
        Generated(variant, gen.write_dataset(variant, out)),
    )


@pytest.fixture(scope="module")
def full(medium):
    return medium[0]


@pytest.fixture(scope="module")
def no_type(medium):
    return medium[1]


# --- Test 1: reproducibility -----------------------------------------------------------


def test_same_seed_gives_identical_files_and_another_seed_differs(tmp_path):
    def files(seed, folder):
        config = gen.Config(seed=seed, customers=25, xlsx=False, stem="repro")
        paths = gen.write_dataset(gen.generate(config), tmp_path / folder)
        return paths["csv"].read_bytes(), paths["manifest"].read_bytes()

    first, second = files(gen.DEFAULT_SEED, "a"), files(gen.DEFAULT_SEED, "b")
    assert first == second
    assert files(gen.DEFAULT_SEED + 1, "c")[0] != first[0]


def test_committed_fixture_sample_matches_the_generator(tmp_path):
    config = gen.Config(customers=SAMPLE_CUSTOMERS, xlsx=False, stem=SAMPLE_STEM)
    paths = gen.write_dataset(gen.generate(config), tmp_path)
    for key in ("csv", "manifest"):
        committed = (FIXTURES / paths[key].name).read_bytes().replace(b"\r\n", b"\n")
        assert committed == paths[key].read_bytes(), paths[key].name
    assert 150 <= len(read_csv_rows(paths["csv"])) - 1 <= 260


# --- Test 2: headers -------------------------------------------------------------------


def test_headers_are_the_canonical_template(full):
    assert tuple(full.header) == tuple(CANONICAL_COLUMNS) == gen.HEADERS


# --- Test 3: clean-row invariants, before injection ------------------------------------


def test_clean_rows_follow_the_generation_model(full):
    clean = full.dataset.clean
    keys = [(gen.format_datetime(r.dt), r.invoice, r.line_no) for r in clean]
    assert keys == sorted(keys)
    assert all(PERIOD_START <= r.dt <= PERIOD_END and r.dt.second == 0 for r in clean)

    return_invoices = defaultdict(list)
    for row in clean:
        if row.kind != "return":
            continue
        sale = clean[row.sale_row]
        assert sale.kind == "sale" and row.invoice == f"C-{sale.invoice}"
        assert row.quantity < 0 and 0 < abs(row.quantity) <= sale.quantity
        assert (row.stock_code, row.price, row.customer) == (
            sale.stock_code,
            sale.price,
            sale.customer,
        )
        days = (row.dt.date() - sale.dt.date()).days
        assert (2 <= days <= 10) if row.refused else (3 <= days <= 21)
        return_invoices[row.invoice].append(row)

    sale_lines = defaultdict(list)
    extras = defaultdict(dict)
    for row in clean:
        if row.kind == "sale":
            sale_lines[row.invoice].append(row)
        elif row.kind == "non_product":
            assert row.quantity == 1 and row.invoice.startswith("PK-")
            extras[row.invoice][row.stock_code] = row.price
    for invoice, lines in return_invoices.items():
        assert len({r.dt for r in lines}) == 1  # one return event per sale
        if lines[0].refused:
            sale = sale_lines[invoice[2:]]
            assert all(r.cod for r in lines)
            assert sorted((r.stock_code, -r.quantity) for r in lines) == sorted(
                (s.stock_code, s.quantity) for s in sale
            )
    for invoice, lines in sale_lines.items():
        subtotal = sum(r.price * r.quantity for r in lines)
        city = lines[0].city
        expected = {}
        if subtotal < 10_000:
            expected["DELIVERY"] = (
                150 if city == "Karachi" else (250 if city == "Elsewhere" else 200)
            )
            if lines[0].cod:
                expected["COD-FEE"] = 75
        assert extras.get(invoice, {}) == expected, invoice


# --- Test 4: eligibility and counts ----------------------------------------------------


@pytest.mark.parametrize("which", ["full", "no_type"])
def test_event_counts_equal_independent_targets(which, request):
    data = request.getfixturevalue(which)
    clean_rows = [dict(zip(gen.HEADERS, values, strict=True)) for values in data.clean]
    product_lines = sum(r["StockCode"] not in ("DELIVERY", "COD-FEE") for r in clean_rows)
    variant = "full" if which == "full" else "no-type-faults"
    targets = expected_targets(product_lines, len(clean_rows), variant=variant)
    counts = Counter(m["code"] for m in data.manifest if m["code"] != "NON_PRODUCT")
    assert {code: counts.get(code, 0) for code in targets} == targets
    assert all(t > 0 for c, t in targets.items() if variant == "full" or c not in TYPE_CODES)


def test_every_event_is_on_an_eligible_row_and_no_row_has_two(full):
    events = [m for m in full.manifest if m["code"] not in ("NON_PRODUCT", "DUPLICATE_ROW")]
    clean_index = {data_row: i for i, data_row in enumerate(full.aligned)}
    seen = Counter(int(m["data_row"]) for m in full.manifest)
    assert max(seen.values()) == 1
    originals = {int(m["reference_row"]) for m in full.manifest if m["code"] == "DUPLICATE_ROW"}
    assert not originals & {int(m["data_row"]) for m in events}
    for line in events:
        clean = dict(zip(gen.HEADERS, full.clean[clean_index[int(line["data_row"])]], strict=True))
        assert eligible(line["code"], clean), line


@pytest.mark.parametrize(
    ("product_lines", "clean_rows"),
    [(57_000, 74_000), (57_500, 71_000), (58_000, 76_000), (5_701, 7_300), (200, 260)],
)
@pytest.mark.parametrize("mode", ["product-lines", "whole-file"])
def test_target_formula_matches_the_specification(product_lines, clean_rows, mode):
    targets, scale = gen.compute_targets(product_lines, clean_rows, mode)
    assert targets == expected_targets(product_lines, clean_rows, mode)
    assert list(targets) == [*FAULT_BP, *CONDITION_BP]  # allocation order
    if mode == "whole-file":
        faults = sum(targets[c] for c in FAULT_BP)
        assert 100 * faults >= 3 * (clean_rows + targets["DUPLICATE_ROW"])
        assert scale is not None and scale >= 100
    else:
        assert scale is None


def test_whole_file_mode_reaches_three_percent():
    config = gen.Config(customers=MEDIUM_CUSTOMERS, mode="whole-file", xlsx=False)
    summary = gen.generate(config).summary["faults"]
    assert summary["whole_file_ratio"] >= 0.03
    assert summary["actual"] == summary["targets"]


# --- Test 5: field mutations -----------------------------------------------------------


def test_every_field_mutation_satisfies_its_defining_relationship(full):
    clean_index = {data_row: i for i, data_row in enumerate(full.aligned)}
    mutations = [m for m in full.manifest if m["code"] not in ("NON_PRODUCT", "DUPLICATE_ROW")]
    assert {m["code"] for m in mutations} == set(REQUIRED_FIELD)
    for line in mutations:
        data_row = int(line["data_row"])
        written = dict(zip(gen.HEADERS, full.rows[data_row], strict=True))
        clean = dict(zip(gen.HEADERS, full.clean[clean_index[data_row]], strict=True))
        field = line["field"]
        assert field == REQUIRED_FIELD[line["code"]], line
        assert written[field] == line["injected_value"] != clean[field], line
        assert line["clean_value"] == clean[field], line
        assert relationship_holds(line["code"], clean, line["injected_value"]), line
        assert {k: v for k, v in written.items() if k != field} == {
            k: v for k, v in clean.items() if k != field
        }, line


def test_a_mislabelled_outlier_fails_the_relationship():
    clean = {"Quantity": "2", "Price": "1250", "InvoiceDate": "2025-03-02 14:05:00"}
    assert relationship_holds("PRICE_OUTLIER", clean, "12500")
    assert not relationship_holds("PRICE_OUTLIER", clean, "1251")


# --- Test 6: duplicates ----------------------------------------------------------------


def test_duplicate_copies_equal_their_originals_and_restore_alignment(full):
    copies = [m for m in full.manifest if m["code"] == "DUPLICATE_ROW"]
    assert copies
    for line in copies:
        data_row = int(line["data_row"])
        assert line["field"] == "*" and line["injected_value"] == line["clean_value"] == ""
        assert int(line["reference_row"]) == data_row - 1
        assert full.rows[data_row] == full.rows[data_row - 1]
        assert data_row - 1 not in full.by_row  # the original carries no event
    assert len(full.aligned) == len(full.clean)
    for clean_position, data_row in enumerate(full.aligned):
        if data_row not in full.by_row or full.by_row[data_row]["code"] == "NON_PRODUCT":
            assert full.rows[data_row] == full.clean[clean_position]


def test_no_type_variant_keeps_every_position_and_reference(full, no_type):
    assert len(no_type.rows) == len(full.rows)

    def positions(manifest):  # the variant has no XLSX, so no sheet columns
        return {
            m["data_row"]: {k: v for k, v in m.items() if k not in ("sheet", "sheet_row")}
            for m in manifest
            if m["code"] not in TYPE_CODES
        }

    assert positions(no_type.manifest) == positions(full.manifest)
    assert not any(m["code"] in TYPE_CODES for m in no_type.manifest)
    for line in full.manifest:
        if line["code"] in TYPE_CODES:
            data_row = int(line["data_row"])
            assert no_type.rows[data_row] == full.clean[full.aligned.index(data_row)]


# --- Test 7: non-product lines ---------------------------------------------------------


def test_non_product_lines_each_have_one_manifest_line(full):
    clean_index = {data_row: i for i, data_row in enumerate(full.aligned)}
    non_product_rows = {i for i in full.aligned if full.rows[i][1] in ("DELIVERY", "COD-FEE")}
    lines = [m for m in full.manifest if m["code"] == "NON_PRODUCT"]
    assert {int(m["data_row"]) for m in lines} == non_product_rows
    assert len(lines) == len(non_product_rows)
    for line in lines:
        data_row = int(line["data_row"])
        assert line["field"] == "StockCode" and line["reference_row"] == ""
        assert line["injected_value"] == line["clean_value"] == full.rows[data_row][1]
        assert full.rows[data_row] == full.clean[clean_index[data_row]]


# --- Test 8: null-token safety ---------------------------------------------------------


def test_only_guest_customer_ids_read_back_as_missing(full):
    with CsvSource(full.paths["csv"], batch_size=2_000) as source:
        frame = pd.concat([batch.data for batch in source.extract()], ignore_index=True)
    missing = {(int(i), c) for c in frame.columns for i in frame.index[frame[c].isna()]}
    guests = {(i, "Customer ID") for i, row in enumerate(full.rows) if row[6] == ""}
    assert guests and missing == guests
    blanks = [m for m in full.manifest if m["code"] == "INVOICE_BLANK"]
    assert blanks
    for line in blanks:
        assert frame.at[int(line["data_row"]), "Invoice"] == line["injected_value"]


def test_xlsx_cells_equal_the_csv_except_the_guest_blank(full):
    workbook = load_workbook(full.paths["xlsx"], read_only=True, data_only=True)
    try:
        cells = []
        assert workbook.sheetnames == ["Year 2024", "Year 2025"]
        for sheet in workbook.worksheets:
            rows = list(sheet.iter_rows(values_only=True))
            assert list(rows[0]) == list(gen.HEADERS)
            cells.extend(rows[1:])
    finally:
        workbook.close()
    assert len(cells) == len(full.rows)
    for written, row in zip(cells, full.rows, strict=True):
        expected = [None if (i == 6 and v == "") else v for i, v in enumerate(row)]
        assert list(written) == expected
    for line in full.manifest:
        sheet_row = int(line["sheet_row"])
        assert line["sheet"] in ("Year 2024", "Year 2025") and sheet_row >= 2


# --- Test 9: behaviour through the live transform --------------------------------------


def test_type_fault_values_fail_conversion_in_their_field(full):
    column = {"Quantity": "'quantity'", "Price": "'unit_price'"}
    for line in full.manifest:
        if line["code"] in TYPE_CODES:
            row = full.rows[int(line["data_row"])]
            with pytest.raises(TypeConversionError) as caught:
                DateNormalizer(PROFILE).apply(
                    AliasMapper().transform(one_batch(gen.HEADERS, [row]))
                )
            assert f"column {column[line['field']]}" in str(caught.value), line


def test_no_type_variant_interprets_every_other_event_as_specified(no_type):
    with CsvSource(no_type.paths["csv"], batch_size=50_000) as source:
        batches = list(source.extract())
    assert len(batches) == 1
    result = DateNormalizer(PROFILE).apply(AliasMapper().transform(batches[0]))
    issues = {issue.row.position: str(issue.code) for issue in result.issues}
    evidence = {item.row.position: item for item in result.date_evidence}
    safe = {position: i for i, position in enumerate(result.safe_positions)}
    data = result.safe_batch.data
    clean_index = {data_row: i for i, data_row in enumerate(no_type.aligned)}
    expected_unresolved = {
        int(m["data_row"]): DATE_ISSUE[m["code"]]
        for m in no_type.manifest
        if m["code"] in DATE_ISSUE
    }
    assert expected_unresolved
    assert set(result.unresolved_positions) == set(expected_unresolved)
    assert {p: issues[p] for p in expected_unresolved} == expected_unresolved
    for line in no_type.manifest:
        data_row, code = int(line["data_row"]), line["code"]
        if code in ("DUPLICATE_ROW", "NON_PRODUCT"):
            continue  # a copy has no clean row of its own; non-product rows are unchanged
        clean = dict(zip(gen.HEADERS, no_type.clean[clean_index[data_row]], strict=True))
        if code == "DATE_SLASH_DMY":
            local = evidence[data_row].local_datetime
            assert local.strftime("%Y-%m-%d %H:%M") == clean["InvoiceDate"][:16]
        elif code == "URDU_DIGITS":
            assert int(data.iloc[safe[data_row]]["quantity"]) == int(clean["Quantity"])
        elif code == "INVOICE_BLANK" and data_row in safe:
            assert pd.isna(data.iloc[safe[data_row]]["is_cancellation"])


# --- Test 10: no personal-data patterns ------------------------------------------------


def test_no_value_looks_like_personal_data(full):
    patterns = [
        re.compile(r"(?:\+92|\b0)3\d{2}[- ]?\d{7}\b"),  # mobile number
        re.compile(r"\b\d{5}-\d{7}-\d\b"),  # CNIC
        re.compile(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}"),  # e-mail address
    ]
    for row in full.rows:
        for value in row:
            assert not any(p.search(value) for p in patterns), value


# --- Test 11: rare codes and edge cases ------------------------------------------------


def _row(**overrides):
    values = {
        "invoice": "PK-104233",
        "stock_code": "APP-0012",
        "description": "Lawn Kurta 3-Piece",
        "quantity": 2,
        "dt": datetime(2025, 4, 13, 14, 5),
        "price": 1250,
        "customer": "PKC-000123",
        "kind": "sale",
        "line_no": 1,
        "cod": True,
        "city": "Karachi",
    }
    values.update(overrides)
    return gen.CleanRow(**values)


CONTROLLED = [
    ("QTY_UNPARSEABLE", {}),
    ("QTY_UNPARSEABLE", {"invoice": "C-PK-104233", "kind": "return", "quantity": -2}),
    ("QTY_FRACTIONAL", {}),
    ("QTY_FRACTIONAL", {"invoice": "C-PK-104233", "kind": "return", "quantity": -1}),
    ("PRICE_UNPARSEABLE", {}),
    ("PRICE_UNPARSEABLE", {"price": 750}),
    ("INVOICE_BLANK", {}),
    ("PRICE_NEGATIVE", {}),
    ("PRICE_OUTLIER", {}),
    ("SIGN_CONFLICT_SALE", {}),
    ("SIGN_CONFLICT_RETURN", {"invoice": "C-PK-104233", "kind": "return", "quantity": -1}),
    ("DATE_INVALID", {"dt": datetime(2025, 2, 14, 9, 30)}),
    ("DATE_INVALID", {"dt": datetime(2024, 4, 20, 9, 30)}),
    ("DATE_INVALID", {"dt": datetime(2025, 7, 20, 9, 30)}),
    ("DATE_ORDER_CONFLICT", {}),
    ("DATE_ONLY", {}),
    ("DATE_UNSUPPORTED", {"dt": datetime(2025, 3, 2, 14, 5)}),
    ("URDU_DIGITS", {"quantity": 12}),
    ("URDU_DIGITS", {"invoice": "C-PK-104233", "kind": "return", "quantity": -1}),
    ("DATE_SLASH_DMY", {"dt": datetime(2025, 3, 2, 14, 5)}),
]


@pytest.mark.parametrize(("code", "overrides"), CONTROLLED)
def test_each_code_on_a_hand_built_row(code, overrides):
    row = _row(**overrides)
    assert gen.is_eligible(code, row)
    clean = dict(zip(gen.HEADERS, row.values(), strict=True))
    rng = random.Random(1)
    forms = set()
    for _ in range(30):
        forms.add(gen.injected_value(code, row, rng))
    for value in forms:
        assert relationship_holds(code, clean, value), (code, value)
        written = row.values()
        written[gen.HEADERS.index(REQUIRED_FIELD[code])] = value
        batch = one_batch(gen.HEADERS, [written])
        if code in TYPE_CODES:
            with pytest.raises(TypeConversionError):
                DateNormalizer(PROFILE).apply(AliasMapper().transform(batch))
            continue
        result = DateNormalizer(PROFILE).apply(AliasMapper().transform(batch))
        if code in DATE_ISSUE:
            assert [str(i.code) for i in result.issues] == [DATE_ISSUE[code]]
        else:
            assert result.safe_positions == (0,), (code, value)
    if code in ("QTY_UNPARSEABLE", "PRICE_UNPARSEABLE") and row.quantity > 0 and row.price >= 1000:
        assert len(forms) > 1  # the seeded choice covers more than one form


def test_ineligible_rows_are_rejected():
    assert not gen.is_eligible("SIGN_CONFLICT_RETURN", _row())
    assert not gen.is_eligible("DATE_ORDER_CONFLICT", _row(dt=datetime(2025, 4, 12, 9, 0)))
    assert not gen.is_eligible("DATE_SLASH_DMY", _row(dt=datetime(2025, 3, 3, 9, 0)))
    assert not gen.is_eligible("PRICE_OUTLIER", _row(stock_code="DELIVERY", kind="non_product"))


def test_too_few_eligible_rows_stop_the_generator():
    rows = [_row(), _row(invoice="C-PK-104233", kind="return", quantity=-1)]
    with pytest.raises(gen.InsufficientEligibleRows):
        gen.allocate(rows, {"SIGN_CONFLICT_RETURN": 2}, random.Random(1))


def test_batch_prediction_names_the_first_failing_batch_per_layout(monkeypatch):
    monkeypatch.setattr(gen, "BATCH_SIZE", 50)
    csv_layout = gen._batches([("csv", 120)], [("csv", 70)])
    assert csv_layout["first_failing_batch"] == 1
    assert [b["predicted"] for b in csv_layout["batches"]] == [
        "complete",
        "staged, then fails with TYPE_CONVERSION_ERROR",
        "not read",
    ]
    xlsx_layout = gen._batches([("Year 2024", 60), ("Year 2025", 30)], [("Year 2025", 5)])
    assert [b["rows"] for b in xlsx_layout["batches"]] == [50, 10, 30]
    assert xlsx_layout["first_failing_batch"] == 2
    clean_layout = gen._batches([("csv", 120)], [])
    assert clean_layout["first_failing_batch"] is None
    assert {b["predicted"] for b in clean_layout["batches"]} == {"complete"}


# --- Command line ----------------------------------------------------------------------


def test_command_line_writes_both_variants_outside_the_repository(tmp_path):
    out = io.StringIO()
    code = gen.main(["--output-dir", str(tmp_path), "--customers", "20"], out=out)
    assert code == 0
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == sorted(
        [
            "pk_presentation_v1.csv",
            "pk_presentation_v1.xlsx",
            "pk_presentation_v1_manifest.csv",
            "pk_presentation_v1_summary.json",
            "pk_presentation_v1_no_type_faults.csv",
            "pk_presentation_v1_no_type_faults_manifest.csv",
            "pk_presentation_v1_no_type_faults_summary.json",
        ]
    )
    assert gen.main(["--output-dir", str(tmp_path), "--customers", "20"], out=out) == 2
    assert "Refusing to overwrite" in out.getvalue()


def test_command_line_refuses_an_output_folder_inside_the_repository():
    out = io.StringIO()
    target = gen.REPO_ROOT / "data" / "never-written"
    assert gen.main(["--output-dir", str(target), "--customers", "5"], out=out) == 2
    assert not target.exists()
    assert "inside the repository" in out.getvalue()
