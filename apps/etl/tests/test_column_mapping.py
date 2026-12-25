"""Volume S1.1: reading CSV and XLSX sales files through a confirmed column mapping.

No database. All shop layouts, names, codes and phone numbers here are invented.
Database binding, sealing and recovery are in test_column_mapping_postgres.py.
"""

import csv
import hashlib
import io
import json
import logging
import platform
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import numpy
import openpyxl
import pandas as pd
import pytest

from etl import ingestion_completion as service
from etl import source_snapshots as snapshots
from etl.attempt_config import _configuration, _hash
from etl.column_mapping import MAX_MAPPING_CHARS, ColumnMapping, ColumnMappingError, recipe_length
from etl.exceptions import StagingIntegrityError
from etl.row_keys import iter_row_keys
from etl.serialization import decode_source_batch, encode_source_batch, fingerprint_source_batch
from etl.sources.contract import CANONICAL_COLUMNS
from etl.sources.csv_source import CsvSource
from etl.tests.test_source_snapshots import FIXTURES
from etl.tests.test_source_snapshots import store as store
from etl.tests.test_source_snapshots import workbook
from etl.transforms.date_contract import SourceDateProfile
from etl.transforms.type_converter import _convert_quantity, _convert_unit_price

PHONE = "0300-0000017"  # invented; must never be staged, logged or shown in an error

# Invented order lines in Standard Format fields. Order 000451 has a legitimate
# repeated line, 000452 is a guest sale and 000453 is a return.
ORDERS = [
    dict(
        order_id="000451",
        order_datetime="2025-03-04 14:05:00",
        product_code="00123",
        product_name="Lawn 3-Piece",
        quantity="2",
        unit_price="1250",
        customer_id="CUST-001",
        city="Lahore",
        order_status="completed",
    ),
    dict(
        order_id="000451",
        order_datetime="2025-03-04 14:05:00",
        product_code="00123",
        product_name="Lawn 3-Piece",
        quantity="2",
        unit_price="1250",
        customer_id="CUST-001",
        city="Lahore",
        order_status="completed",
    ),
    dict(
        order_id="000452",
        order_datetime="2025-03-05 10:30:00",
        product_code="00456",
        product_name="Khaddar Shawl",
        quantity="1",
        unit_price="2400.50",
        customer_id="",
        city="Karachi",
        order_status="completed",
    ),
    dict(
        order_id="000453",
        order_datetime="2025-03-06 18:45:00",
        product_code="00123",
        product_name="Lawn 3-Piece",
        quantity="-1",
        unit_price="1250",
        customer_id="CUST-002",
        city="Multan",
        order_status="returned",
    ),
]
UNITS = 4
SPEND = Decimal("6150.50")

# Each layout: (shop column, Standard Format field or None, value for unmapped columns).
# The Instagram-style layout has an unmapped column named "Price" (a list price).
LAYOUTS = {
    "pos": [
        ("Bill No", "order_id", None),
        ("Bill Date", "order_datetime", None),
        ("Item Code", "product_code", None),
        ("Item", "product_name", None),
        ("Qty", "quantity", None),
        ("Rate", "unit_price", None),
        ("Amount", None, "9,999.99"),
        ("Mobile", None, PHONE),
        ("Customer Code", "customer_id", None),
        ("City", "city", None),
        ("Status", "order_status", None),
    ],
    "whatsapp": [
        ("Order #", "order_id", None),
        ("Date & Time", "order_datetime", None),
        ("Customer", "customer_id", None),
        ("Area", "city", None),
        ("Product", "product_name", None),
        ("SKU", "product_code", None),
        ("Pieces", "quantity", None),
        ("Price per piece", "unit_price", None),
        ("Order Status", "order_status", None),
        ("Notes", None, f"call {PHONE}"),
    ],
    "instagram": [
        ("Order Status", "order_status", None),
        ("Price", None, "7777.77"),
        ("Sale Price", "unit_price", None),
        ("Qty", "quantity", None),
        ("Handle", None, "@invented.buyer"),
        ("Item Name", "product_name", None),
        ("Item Code", "product_code", None),
        ("Order Date", "order_datetime", None),
        ("Order ID", "order_id", None),
        ("Client ID", "customer_id", None),
        ("Town", "city", None),
    ],
}
SHOP_NAMES = {column for layout in LAYOUTS.values() for column, _, _ in layout}


def mapping_for(layout, **options):
    columns = LAYOUTS[layout]
    return ColumnMapping.create(
        header=[column for column, _, _ in columns],
        pairs=[(column, field) for column, field, _ in columns if field],
        **options,
    )


def csv_bytes(header, rows):
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return text.getvalue().encode("utf-8")


def layout_rows(layout, native=False):
    rows = []
    for order in ORDERS:
        row = []
        for _, field, filler in LAYOUTS[layout]:
            value = order[field] if field else filler
            if native and field:
                value = native_value(field, value)
            row.append(value)
        rows.append(row)
    return rows


def native_value(field, value):
    """The same order values as typed XLSX cells; codes stay text."""
    if value == "":
        return None
    if field == "quantity":
        return int(value)
    if field == "unit_price":
        return float(value)
    if field == "order_datetime":
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    return value


def write_csv(tmp_path, name, header, rows):
    path = tmp_path / name
    path.write_bytes(csv_bytes(header, rows))
    return path


def read_csv(path, mapping, batch_size=3):
    identity = snapshots.capture_snapshot(path)
    with snapshots.open_snapshot_csv(
        identity, filename=path.name, batch_size=batch_size, mapping=mapping
    ) as traversal:
        batches = list(traversal)
    assert traversal.verified_exhausted
    return batches


def read_xlsx(path, mapping, batch_size=3, sheet_names=None):
    identity = snapshots.capture_snapshot(path)
    with snapshots.open_snapshot_excel(
        identity,
        filename=path.name,
        batch_size=batch_size,
        sheet_names=sheet_names,
        mapping=mapping,
    ) as traversal:
        batches = list(traversal)
    assert traversal.verified_exhausted
    return batches


def key_digest(batch, kind):
    digest = hashlib.sha256()
    for chunk in iter_row_keys(batch, source_kind=kind):
        for key in chunk.keys:
            digest.update(key.position.to_bytes(8, "big"))
            digest.update(key.digest)
            digest.update(json.dumps(key.unconfirmed).encode())
    return digest.hexdigest()


def keys(batch, kind):
    return [
        (key.position, key.digest, key.unconfirmed)
        for chunk in iter_row_keys(batch, source_kind=kind)
        for key in chunk.keys
    ]


def totals(batches):
    units = Decimal(0)
    spend = Decimal(0)
    for batch in batches:
        for quantity, price in zip(batch.data["Quantity"], batch.data["Price"], strict=True):
            quantity = _convert_quantity(quantity, source_name="t", batch_number=0, row_index=0)
            price = _convert_unit_price(price, source_name="t", batch_number=0, row_index=0)
            units += quantity
            spend += quantity * price
    return units, spend


def staged_text(batches):
    """Everything a staged batch carries, as SER-v1 JSON text."""
    return "".join(json.dumps(encode_source_batch(batch), ensure_ascii=False) for batch in batches)


# -- The mapping object ---------------------------------------------------------------


def test_create_orders_fields_and_digest_is_stable():
    first = mapping_for("instagram")
    shuffled = ColumnMapping.create(
        header=first.header, pairs=list(reversed([(c, f) for f, c in first.fields]))
    )
    assert first == shuffled and first.digest == shuffled.digest
    assert [field for field, _ in first.fields] == [
        "order_id",
        "order_datetime",
        "product_code",
        "product_name",
        "quantity",
        "unit_price",
        "customer_id",
        "order_status",
        "city",
    ]
    assert first.unmapped_positions == (2, 5)
    assert first.staged_columns == CANONICAL_COLUMNS + ("order_status", "city")
    # The digest covers content only; the version is stored next to it in the recipe.
    later = mapping_for("instagram", version=7)
    assert later.digest == first.digest and later != first
    assert ColumnMapping.from_content(first.content(), version=7) == later
    # Pin the canonical JSON form: a change here invalidates stored recipes.
    text = json.dumps(first.content(), sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    assert first.digest == hashlib.sha256(text.encode()).hexdigest()
    assert first.digest == "5717e12cc48e8662b6bd57119cfbd429596f11832143baed90a537463896759b"


def test_repr_hides_shop_column_names():
    mapping = mapping_for("pos")
    scope = service.CsvScope("orders.csv", 2, mapping=mapping)
    for text in (repr(mapping), repr(scope), str(scope)):
        assert not any(name in text for name in SHOP_NAMES)
        assert mapping.digest[:12] in text


HEADER = ("Bill No", "Bill Date", "Item Code", "Item", "Qty", "Rate", "Customer Code")
PAIRS = [
    ("Bill No", "order_id"),
    ("Bill Date", "order_datetime"),
    ("Item Code", "product_code"),
    ("Item", "product_name"),
    ("Qty", "quantity"),
    ("Rate", "unit_price"),
    ("Customer Code", "customer_id"),
]


def without(field):
    return [pair for pair in PAIRS if pair[1] != field]


REFUSALS = {
    "missing order_id": (dict(pairs=without("order_id")), "field_required", "order_id"),
    "missing order_datetime": (
        dict(pairs=without("order_datetime")),
        "field_required",
        "order_datetime",
    ),
    "missing quantity": (dict(pairs=without("quantity")), "field_required", "quantity"),
    "missing unit_price": (dict(pairs=without("unit_price")), "field_required", "unit_price"),
    "no product at all": (
        dict(pairs=[p for p in PAIRS if p[1] not in ("product_code", "product_name")]),
        "field_required",
        "product_code",
    ),
    "two columns, one field": (
        dict(header=HEADER + ("Bill Ref",), pairs=PAIRS + [("Bill Ref", "order_id")]),
        "field_repeated",
        "order_id",
    ),
    "one column, two fields": (
        dict(
            pairs=without("customer_id") + [("Item Code", "city")],
            not_supplied=["customer_id"],
        ),
        "column_reused",
        "city",
    ),
    "column not in header": (
        dict(pairs=without("unit_price") + [("Unit Price", "unit_price")]),
        "column_not_in_header",
        "unit_price",
    ),
    "unknown field": (dict(pairs=PAIRS + [("Item", "colour")]), "field_unknown", None),
    "unknown declaration": (dict(not_supplied=["colour"]), "field_unknown", None),
    "blank name": (dict(header=HEADER + ("",)), "header_invalid", None),
    "whitespace name": (dict(header=HEADER + ("   ",)), "header_invalid", None),
    "nul in name": (dict(header=HEADER + ("Note\0",)), "header_invalid", None),
    "non-text name": (dict(header=HEADER + (17,)), "header_invalid", None),
    "long name": (dict(header=HEADER + ("x" * 256,)), "header_invalid", None),
    "repeated name": (dict(header=HEADER + ("Qty",)), "header_repeated", None),
    "too many columns": (
        dict(header=HEADER + tuple(f"C{i}" for i in range(506))),
        "header_invalid",
        None,
    ),
    "header is text": (dict(header="Bill No,Qty"), "mapping_invalid", None),
    "pairs as dict": (dict(pairs=dict(PAIRS)), "mapping_invalid", None),
    "required declared": (
        dict(pairs=without("quantity"), not_supplied=["quantity"]),
        "declaration_invalid",
        "quantity",
    ),
    "optional declared": (dict(not_supplied=["city"]), "declaration_invalid", "city"),
    "mapped and declared": (
        dict(not_supplied=["customer_id"]),
        "declaration_invalid",
        "customer_id",
    ),
    "customer undecided": (
        dict(pairs=without("customer_id")),
        "declaration_missing",
        "customer_id",
    ),
    "name undecided": (
        dict(pairs=without("product_name")),
        "declaration_missing",
        "product_name",
    ),
    "code undecided": (
        dict(pairs=without("product_code")),
        "declaration_missing",
        "product_code",
    ),
    "name as code and code declared": (
        dict(
            pairs=without("product_code"),
            not_supplied=["product_code"],
            product_code_from_name=True,
        ),
        "declaration_invalid",
        "product_code",
    ),
    "name as code and code mapped": (
        dict(product_code_from_name=True),
        "declaration_invalid",
        "product_code",
    ),
    "declared twice": (
        dict(pairs=without("customer_id"), not_supplied=["customer_id", "customer_id"]),
        "mapping_invalid",
        None,
    ),
    "version zero": (dict(version=0), "version_invalid", None),
    "version bool": (dict(version=True), "version_invalid", None),
    "version text": (dict(version="1"), "version_invalid", None),
    "flag not bool": (dict(product_code_from_name=1), "mapping_invalid", None),
    "too large": (
        dict(header=HEADER + tuple(f"Extra column number {i:03d}" for i in range(450))),
        "too_large",
        None,
    ),
}


@pytest.mark.parametrize("case", list(REFUSALS))
def test_create_refuses_with_safe_messages(case):
    changes, reason, field = REFUSALS[case]
    arguments = dict(header=HEADER, pairs=PAIRS) | changes
    with pytest.raises(ColumnMappingError) as caught:
        ColumnMapping.create(**arguments)
    assert caught.value.reason == reason
    assert caught.value.field == field
    message = str(caught.value)
    assert message and not any(name in message for name in HEADER + ("Unit Price", "Note"))


def largest_mapping():
    """The widest mapping, with 23-character extra names, that the size budget accepts."""
    accepted = None
    for count in range(300, 506):
        header = HEADER + tuple(f"Extra column number {i:03d}" for i in range(count))
        try:
            accepted = ColumnMapping.create(header=header, pairs=PAIRS)
        except ColumnMappingError as error:
            assert error.reason == "too_large" and accepted is not None
            return accepted
    raise AssertionError("the size budget was never reached")


def test_largest_accepted_mapping_fits_the_stored_recipe():
    mapping = largest_mapping()
    assert MAX_MAPPING_CHARS - 40 < recipe_length(mapping.content()) <= MAX_MAPPING_CHARS
    for scope in (
        service.CsvScope("pos.csv", 2, mapping=mapping),
        service.ExcelScope("pos.xlsx", 2, None, mapping),
    ):
        assert recipe_length(service._recipe(scope)) <= 16_384


def test_declarations_build_blank_and_copied_columns():
    header = ("Bill No", "Bill Date", "Item", "Qty", "Rate")
    mapping = ColumnMapping.create(
        header=header,
        pairs=[
            ("Bill No", "order_id"),
            ("Bill Date", "order_datetime"),
            ("Item", "product_name"),
            ("Qty", "quantity"),
            ("Rate", "unit_price"),
        ],
        not_supplied=["customer_id"],
        product_code_from_name=True,
    )
    frame = pd.DataFrame(
        [["000451", "2025-03-04 14:05:00", "Lawn 3-Piece", "2", "1250"]],
        columns=list(header),
        index=pd.RangeIndex(5, 6),
    )
    staged = mapping.apply(frame, missing=None)
    assert list(staged.columns) == list(CANONICAL_COLUMNS)
    assert staged.index.equals(pd.RangeIndex(5, 6))
    row = staged.iloc[0].to_dict()
    assert row["StockCode"] == row["Description"] == "Lawn 3-Piece"
    assert row["Customer ID"] is None and row["Country"] is None
    assert frame.columns.tolist() == list(header)  # the input frame is not changed

    code_only = ColumnMapping.create(
        header=header,
        pairs=[
            ("Bill No", "order_id"),
            ("Bill Date", "order_datetime"),
            ("Item", "product_code"),
            ("Qty", "quantity"),
            ("Rate", "unit_price"),
        ],
        not_supplied=["customer_id", "product_name"],
    )
    staged = code_only.apply(frame, missing=numpy.nan)
    assert staged.at[5, "StockCode"] == "Lawn 3-Piece"
    assert pd.isna(staged.at[5, "Description"]) and staged["Description"].dtype == object


# -- Same orders, three layouts ---------------------------------------------------------


def test_three_csv_layouts_stage_the_same_rows(store, tmp_path):
    results = {}
    for layout in LAYOUTS:
        header = [column for column, _, _ in LAYOUTS[layout]]
        path = write_csv(tmp_path, f"{layout}.csv", header, layout_rows(layout))
        results[layout] = read_csv(path, mapping_for(layout))
    reference = results["pos"]
    assert [len(batch) for batch in reference] == [3, 1]
    for batches in results.values():
        assert [b.batch_number for b in batches] == [0, 1]
        for left, right in zip(reference, batches, strict=True):
            pd.testing.assert_frame_equal(left.data, right.data)
            assert keys(left, "CSV") == keys(right, "CSV")
        assert totals(batches) == (UNITS, SPEND)
        text = staged_text(batches)
        assert not any(token in text for token in (PHONE, "7777.77", "9,999.99", "@invented"))
    first = reference[0].data
    assert list(first.columns) == list(CANONICAL_COLUMNS) + ["order_status", "city"]
    assert first.iloc[0].tolist()[:7] == [
        "000451",
        "00123",
        "Lawn 3-Piece",
        "2",
        "2025-03-04 14:05:00",
        "1250",
        "CUST-001",
    ]
    assert pd.isna(first.at[0, "Country"]) and pd.isna(first.at[2, "Customer ID"])
    assert reference[1].data.index.equals(pd.RangeIndex(3, 4))


def test_three_xlsx_layouts_stage_the_same_rows(store, tmp_path):
    results = {}
    for layout in LAYOUTS:
        header = [column for column, _, _ in LAYOUTS[layout]]
        book = workbook(tmp_path, {"Sales": [header, *layout_rows(layout, native=True)]})
        path = book.rename(tmp_path / f"{layout}.xlsx")
        results[layout] = read_xlsx(path, mapping_for(layout))
    reference = results["pos"]
    for batches in results.values():
        for left, right in zip(reference, batches, strict=True):
            pd.testing.assert_frame_equal(left.data, right.data)
            assert keys(left, "EXCEL") == keys(right, "EXCEL")
        assert totals(batches) == (UNITS, SPEND)
        assert PHONE not in staged_text(batches)
    first = reference[0].data
    assert first.at[0, "StockCode"] == "00123" and first.at[0, "Quantity"] == 2
    assert first.at[0, "Country"] is None and pd.isna(first.at[2, "Customer ID"])


# -- Old files unchanged ----------------------------------------------------------------

# Recorded with the code at main a7413cc, before the S1.1 change, by running the same
# reads. Runtime versions are replaced by placeholders, so every other byte is pinned.
RECORDED_RECIPES = [
    (
        service.CsvScope("orders.csv", 2),
        '{"contract":"file-parser-v1","delimiter":",","encoding":"utf-8",'
        '"engine":"pandas-c-defaults","header":"infer","numpy":"<numpy>",'
        '"pandas":"<pandas>","python":"<python>"}',
    ),
    (
        service.CsvScope("orders.csv", 50_000, "latin-1"),
        '{"contract":"file-parser-v1","delimiter":",","encoding":"iso8859-1",'
        '"engine":"pandas-c-defaults","header":"infer","numpy":"<numpy>",'
        '"pandas":"<pandas>","python":"<python>"}',
    ),
    (
        service.ExcelScope("orders.xlsx", 2),
        '{"contract":"file-parser-v1","data_only":true,"header":"first-row",'
        '"numpy":"<numpy>","openpyxl":"<openpyxl>","pandas":"<pandas>",'
        '"python":"<python>","read_only":true,"sheets":null}',
    ),
    (
        service.ExcelScope("orders.xlsx", 2, ("Sales", "Returns")),
        '{"contract":"file-parser-v1","data_only":true,"header":"first-row",'
        '"numpy":"<numpy>","openpyxl":"<openpyxl>","pandas":"<pandas>",'
        '"python":"<python>","read_only":true,"sheets":["Sales","Returns"]}',
    ),
]

# (file, batch size, [(batch number, source name, rows, fingerprint, row-key digest)])
RECORDED_BATCHES = [
    (
        "online_retail_ii_sample.csv",
        7,
        [
            (
                0,
                "csv:online_retail_ii_sample.csv",
                7,
                "d9bd6551f8d6cf66a6c97a817074849c96d806afd38805a86a4e53aa90c578a0",
                "404bd3b489bb135f50e92afaae1c1618cf292f1d51586347743bb025eb8099dc",
            ),
            (
                1,
                "csv:online_retail_ii_sample.csv",
                7,
                "1ab0a2f679fa022ddd0958658415b87b5f35741864e2b449986bf0f935e2bc34",
                "bef8d7ff8c72c11787e7bbf5acd2f95e1bd0e95bf3bba001ccd90578f6377a0a",
            ),
            (
                2,
                "csv:online_retail_ii_sample.csv",
                4,
                "9adcd94f3ccdda8deb183502c078ea45c75578f63d0b74abeebcb7789330e2e5",
                "b546aea6f0d899f9f1b006045fd61d1a9112841b9303e3aa7fe100aabc2761ee",
            ),
        ],
    ),
    (
        "pk_presentation_sample.csv",
        64,
        [
            (
                0,
                "csv:pk_presentation_sample.csv",
                64,
                "76607012e830e19c5b04acba861fb1b8beb412ccdf90fc37626052d62611d5fb",
                "83dd4a572e0331e0e8d93171d9155b12529a3f0b76e36c2a8dda275568298eb2",
            ),
            (
                1,
                "csv:pk_presentation_sample.csv",
                64,
                "a6b8f3200a5a507479ac66c4bbf25741bb3343739238e1541bb1beef8f31467e",
                "8af7e47ff2e0d35083cdea6a435dbd3e3dacb797f5407ed56e701f61e4d5aa86",
            ),
            (
                2,
                "csv:pk_presentation_sample.csv",
                64,
                "535a94eda0766618d5879f6f296815c8d32024aaddc5f9185a9c2e7bacb80ff4",
                "a98f2d3bb3f081dda92fc1473dbd01b02a8c6b83405a039d02983c9356ce9fcf",
            ),
            (
                3,
                "csv:pk_presentation_sample.csv",
                6,
                "05a050c69ded7272d3125a5de42889191815cf5cea05fa636537c7a360c6460e",
                "1700de5f2ebba5b9eddd011bb0256e63ecb190e1131e9111f19eff9c7e3c6ed0",
            ),
        ],
    ),
    (
        "online_retail_ii_sample.xlsx",
        7,
        [
            (
                0,
                "xlsx:online_retail_ii_sample.xlsx:Year 2009-2010",
                7,
                "cc839e61295e98c4546e9fb7ee66dc87ee161a70ee6f407dd2988dc1ab5d9330",
                "b18012da473c9626ee86e1b2e9510ba6ce13ac28a2317846a1d8d913ce630de6",
            ),
            (
                1,
                "xlsx:online_retail_ii_sample.xlsx:Year 2009-2010",
                2,
                "99d94242d165b8f9d689b421d4ae170e5cba502ab74e47bf92b516788bb584fc",
                "4e6359453c256351a09286e36401e0dfcbc51bae8f0008f608d0625968a62703",
            ),
            (
                2,
                "xlsx:online_retail_ii_sample.xlsx:Year 2010-2011",
                7,
                "35f8f818fe1b0127976e2bb954c91e15c25cc1eb69f5583445ccc8d1ab2fd597",
                "8793881246433443c317f4e7f2aae931ccff5ddad94d24d04640dbf47a48ba3a",
            ),
            (
                3,
                "xlsx:online_retail_ii_sample.xlsx:Year 2010-2011",
                2,
                "974325c03cfe113665467c8c8853410da4614ef68c7565265480d408c3006ec8",
                "22d243ac6361e5d4f89266c98ac9be828780d8bc53f225285cb97e41e7fdfc10",
            ),
        ],
    ),
]


@pytest.mark.parametrize("scope,recorded", RECORDED_RECIPES)
def test_unmapped_recipe_bytes_are_unchanged(scope, recorded):
    runtime = {
        "python": platform.python_version(),
        "pandas": pd.__version__,
        "numpy": numpy.__version__,
        "openpyxl": openpyxl.__version__,
    }
    expected = recorded
    for name, value in runtime.items():
        expected = expected.replace(f'"<{name}>"', json.dumps(value))
    assert scope.mapping is None
    assert service._bytes(service._recipe(scope)) == expected.encode("ascii")


@pytest.mark.parametrize("name,size,recorded", RECORDED_BATCHES)
def test_unmapped_files_stage_the_recorded_batches(store, name, size, recorded):
    identity = snapshots.capture_snapshot(FIXTURES / name)
    csv_file = name.endswith(".csv")
    opener = snapshots.open_snapshot_csv if csv_file else snapshots.open_snapshot_excel
    kind = "CSV" if csv_file else "EXCEL"
    with opener(identity, filename=name, batch_size=size) as traversal:
        observed = [
            (
                batch.batch_number,
                batch.source_name,
                len(batch),
                fingerprint_source_batch(batch),
                key_digest(batch, kind),
            )
            for batch in traversal
        ]
    assert traversal.verified_exhausted
    assert observed == recorded


# -- Values, leaks, extras and sheets ------------------------------------------------


def test_csv_values_are_staged_exactly_as_written(store, tmp_path):
    header = ["Bill No", "Bill Date", "Item Code", "Item", "Qty", "Rate", "Customer"]
    rows = [
        ["000451", "04/03/2025 14:05", "00123", "Lawn 3-Piece", "2", "Rs. 1,250", "CUST-1"],
        ["NA", "  2025-03-04  ", " 00456 ", "  spaced  ", "2.5", "1,250", "N/A"],
        ["", "not a date", "", "", "", "", ""],
    ]
    fields = [
        "order_id",
        "order_datetime",
        "product_code",
        "product_name",
        "quantity",
        "unit_price",
        "customer_id",
    ]
    mapping = ColumnMapping.create(header=header, pairs=list(zip(header, fields, strict=True)))
    path = write_csv(tmp_path, "values.csv", header, rows)
    (batch,) = read_csv(path, mapping, batch_size=10)
    order = [0, 2, 3, 4, 1, 5, 6]  # the shop column behind each internal column, in order
    for position, row in enumerate(rows):
        staged = batch.data.iloc[position].tolist()[:7]
        for column, source_index in enumerate(order):
            value = row[source_index]
            if value == "":
                assert pd.isna(staged[column])
            else:
                assert staged[column] == value and type(staged[column]) is str
    assert all(batch.data[c].dtype == object for c in batch.data.columns)
    restored = decode_source_batch(encode_source_batch(batch))
    pd.testing.assert_frame_equal(restored.data, batch.data)


def test_unmapped_columns_never_reach_staged_columns(store, tmp_path):
    # The shop's file has unmapped columns that use DataXAi's own internal names.
    header = ["Invoice", "Price", "Country", "Bill No", "Bill Date", "Item", "Qty", "Rate"]
    rows = [["X-1", "7777.77", "Nowhere", "000451", "2025-03-04 14:05:00", "Lawn", "2", "1250"]]
    mapping = ColumnMapping.create(
        header=header,
        pairs=[
            ("Bill No", "order_id"),
            ("Bill Date", "order_datetime"),
            ("Item", "product_name"),
            ("Qty", "quantity"),
            ("Rate", "unit_price"),
        ],
        not_supplied=["product_code", "customer_id"],
    )
    path = write_csv(tmp_path, "leak.csv", header, rows)
    (batch,) = read_csv(path, mapping)
    assert list(batch.data.columns) == list(CANONICAL_COLUMNS)
    row = batch.data.iloc[0]
    assert (row["Invoice"], row["Price"]) == ("000451", "1250")
    assert pd.isna(row["Country"]) and pd.isna(row["StockCode"])
    text = staged_text([batch])
    assert not any(token in text for token in ("X-1", "7777.77", "Nowhere"))


def test_extra_fields_are_staged_without_changing_row_keys(store, tmp_path):
    header = [column for column, _, _ in LAYOUTS["pos"]]
    rows = layout_rows("pos")
    path = write_csv(tmp_path, "pos.csv", header, rows)
    core = ColumnMapping.create(
        header=header,
        pairs=[(c, f) for c, f, _ in LAYOUTS["pos"] if f and f not in ("city", "order_status")],
    )
    full = mapping_for("pos")
    plain = read_csv(path, core)
    extra = read_csv(path, full)
    for left, right in zip(plain, extra, strict=True):
        assert keys(left, "CSV") == keys(right, "CSV")
        pd.testing.assert_frame_equal(left.data, right.data[list(CANONICAL_COLUMNS)])
        assert list(right.data.columns[8:]) == ["order_status", "city"]
    assert extra[0].data["city"].tolist() == ["Lahore", "Lahore", "Karachi"]
    assert extra[1].data["order_status"].tolist() == ["returned"]


def test_selected_sheets_must_share_the_confirmed_header(store, tmp_path):
    header = [column for column, _, _ in LAYOUTS["pos"]]
    rows = layout_rows("pos", native=True)
    other = [column for column, _, _ in LAYOUTS["whatsapp"]]
    path = workbook(
        tmp_path,
        {"March": [header, *rows[:2]], "April": [header, *rows[2:]], "Notes": [other]},
    )
    mapping = mapping_for("pos")
    batches = read_xlsx(path, mapping, sheet_names=["March", "April"])
    assert [b.source_name for b in batches] == ["xlsx:orders.xlsx:March", "xlsx:orders.xlsx:April"]
    assert totals(batches) == (UNITS, SPEND)
    identity = snapshots.capture_snapshot(path)
    for sheets in (None, ["March", "Notes"]):
        with pytest.raises(ColumnMappingError) as caught:
            with snapshots.open_snapshot_excel(
                identity, filename=path.name, sheet_names=sheets, mapping=mapping
            ) as traversal:
                list(traversal)
        assert caught.value.reason == "header_changed"
        assert not traversal.verified_exhausted
        assert not any(name in str(caught.value) for name in SHOP_NAMES)


def changed_headers():
    header = [column for column, _, _ in LAYOUTS["pos"]]
    yield "renamed", [*header[:4], "Quantity", *header[5:]], 5
    yield "added", [*header, "Extra"], None
    yield "removed", header[:-1], None
    yield "reordered", [header[1], header[0], *header[2:]], 1
    yield "space added", [*header[:5], "Rate ", *header[6:]], 6


@pytest.mark.parametrize("case,header,position", list(changed_headers()))
@pytest.mark.parametrize("kind", ["csv", "xlsx"])
def test_changed_header_is_refused(store, tmp_path, kind, case, header, position):
    mapping = mapping_for("pos")
    width = len(header)
    rows = [row[:width] + [""] * (width - len(row[:width])) for row in layout_rows("pos")]
    if kind == "csv":
        path = write_csv(tmp_path, "pos.csv", header, rows)
        reader = read_csv
    else:
        path = workbook(tmp_path, {"Sales": [header, *rows]})
        reader = read_xlsx
    with pytest.raises(ColumnMappingError) as caught:
        reader(path, mapping)
    assert caught.value.reason == "header_changed"
    assert caught.value.position == position
    assert not any(name in str(caught.value) for name in SHOP_NAMES | {"Quantity", "Extra"})


def test_mapped_csv_requires_the_snapshot_path(tmp_path):
    path = write_csv(tmp_path, "pos.csv", [c for c, _, _ in LAYOUTS["pos"]], layout_rows("pos"))
    with pytest.raises(RuntimeError, match="open_snapshot_csv"):
        with CsvSource(path, mapping=mapping_for("pos")):
            pass


def test_csv_header_screen_sees_repeated_raw_names(store, tmp_path):
    # pandas would rename the second "Qty" to "Qty.1"; the raw-header screen refuses it.
    header = ["Bill No", "Bill Date", "Item", "Qty", "Qty.1", "Rate"]
    mapping = ColumnMapping.create(
        header=header,
        pairs=[
            ("Bill No", "order_id"),
            ("Bill Date", "order_datetime"),
            ("Item", "product_name"),
            ("Qty.1", "quantity"),
            ("Rate", "unit_price"),
        ],
        not_supplied=["product_code", "customer_id"],
    )
    data = "Bill No,Bill Date,Item,Qty,Qty,Rate\n1,2025-03-04 14:05:00,Lawn,9,2,1250\n"
    path = tmp_path / "repeat.csv"
    path.write_bytes(data.encode())
    with pytest.raises(ColumnMappingError) as caught:
        read_csv(path, mapping)
    assert (caught.value.reason, caught.value.position) == ("header_changed", 5)


# -- Privacy ----------------------------------------------------------------------------


def test_unmapped_personal_data_reaches_no_row_log_or_error(store, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    header = [column for column, _, _ in LAYOUTS["pos"]]
    csv_path = write_csv(tmp_path, "pos.csv", header, layout_rows("pos"))
    book = workbook(tmp_path, {"Sales": [header, *layout_rows("pos", native=True)]})
    batches = read_csv(csv_path, mapping_for("pos")) + read_xlsx(book, mapping_for("pos"))
    assert PHONE not in staged_text(batches)
    for batch in batches:
        assert PHONE not in batch.data.to_string()

    # A file without a heading row: its first sale is read as the "header".
    headless = write_csv(tmp_path, "headless.csv", layout_rows("pos")[0], layout_rows("pos"))
    with pytest.raises(ColumnMappingError) as caught:
        read_csv(headless, mapping_for("pos"))
    error = str(caught.value)
    assert PHONE not in error and "000451" not in error and "Lahore" not in error
    logged = "\n".join(f"{record.getMessage()} {record.__dict__}" for record in caplog.records)
    assert any(record.getMessage() == "csv_source.batch" for record in caplog.records)
    assert any(record.getMessage() == "excel_source.batch" for record in caplog.records)
    assert PHONE not in logged
    assert not any(name in logged for name in SHOP_NAMES)


# -- The recipe and its locked mapping ------------------------------------------------


def jsonb_round_trip(value):
    """What PostgreSQL returns for a stored recipe: same content, other key order."""
    if isinstance(value, dict):
        return {key: jsonb_round_trip(value[key]) for key in reversed(list(value))}
    if isinstance(value, list):
        return [jsonb_round_trip(item) for item in value]
    return value


def test_mapped_recipe_is_v2_and_rebuilds_the_same_mapping():
    mapping = mapping_for("pos", version=3)
    csv_recipe = service._recipe(service.CsvScope("pos.csv", 2, mapping=mapping))
    xlsx_recipe = service._recipe(service.ExcelScope("pos.xlsx", 2, ("Sales",), mapping))
    assert csv_recipe["contract"] == xlsx_recipe["contract"] == "file-parser-v2"
    assert (csv_recipe["engine"], csv_recipe["dtype"]) == ("pandas-c-text", "str")
    assert (csv_recipe["keep_default_na"], csv_recipe["na_values"]) == (False, [""])
    assert "dtype" not in xlsx_recipe and xlsx_recipe["sheets"] == ["Sales"]
    for recipe in (csv_recipe, xlsx_recipe):
        assert recipe["mapping"] == mapping.content()
        assert (recipe["mapping_digest"], recipe["mapping_version"]) == (mapping.digest, 3)
        stored = jsonb_round_trip(recipe)
        assert service._stored_mapping(stored) == mapping
    assert service._stored_mapping(service._recipe(service.CsvScope("old.csv", 2))) is None


def tampered_recipes():
    mapping = mapping_for("pos")
    recipe = service._recipe(service.CsvScope("pos.csv", 2, mapping=mapping))

    def changed(**members):
        return json.loads(json.dumps(recipe)) | members

    content = mapping.content()
    yield "header", changed(mapping=content | {"header": [*content["header"][:-1], "Other"]})
    yield "field", changed(
        mapping=content | {"fields": content["fields"] | {"unit_price": "Amount"}}
    )
    yield "digest", changed(mapping_digest="0" * 64)
    yield "version", changed(mapping_version=0)
    yield "missing", changed(mapping=None)
    yield "extra member", changed(mapping=content | {"note": "x"})
    yield "contract", changed(mapping=content | {"contract": "column-mapping-v0"})


@pytest.mark.parametrize("case,recipe", list(tampered_recipes()))
def test_stored_recipe_with_a_changed_mapping_is_refused(case, recipe):
    with pytest.raises(StagingIntegrityError):
        service._stored_mapping(recipe)


def fake_proof(scope, recipe):
    """An unsaved proof, so _verify_binding runs without a database."""
    configuration = _configuration(SourceDateProfile())
    ingestion = SimpleNamespace(pk=uuid4(), source_kind="CSV", source_reference=scope.filename)
    proof = SimpleNamespace(
        proof_version=1,
        ingestion_id=ingestion.pk,
        source_kind="CSV",
        source_reference=scope.filename,
        snapshot_sha256="a" * 64,
        snapshot_size=10,
        parser_recipe=recipe,
        batch_size=scope.batch_size,
        transformation_version="proof-v1",
        configuration=configuration,
        configuration_hash=_hash(configuration),
        expected_batches=None,
        expected_rows=None,
        execution_key=uuid4(),
        bound_at=datetime(2025, 3, 4, tzinfo=UTC),
    )
    proof.binding_digest = service._binding_digest(proof)
    return ingestion, proof


def test_verify_binding_restores_v2_and_refuses_mixed_recipes():
    mapping = mapping_for("pos")
    scope = service.CsvScope("pos.csv", 2, mapping=mapping)
    ingestion, proof = fake_proof(scope, jsonb_round_trip(service._recipe(scope)))
    _, restored, _ = service._verify_binding(ingestion, proof)
    assert restored == scope and restored.mapping.digest == mapping.digest

    plain = service.CsvScope("pos.csv", 2)
    v1_with_mapping = service._recipe(plain) | {"mapping": mapping.content()}
    v2_without_text = service._recipe(scope) | {"engine": "pandas-c-defaults"}
    for recipe in (v1_with_mapping, v2_without_text):
        ingestion, proof = fake_proof(scope, recipe)
        with pytest.raises(StagingIntegrityError):
            service._verify_binding(ingestion, proof)


def test_recipe_size_is_checked_with_the_sheet_list():
    mapping = largest_mapping()
    sheets = tuple(f"Sheet {i:03d}".ljust(31, "x") for i in range(128))
    assert service._recipe(service.ExcelScope("big.xlsx", 2, sheets[:2], mapping))
    with pytest.raises(StagingIntegrityError, match="too large"):
        service._recipe(service.ExcelScope("big.xlsx", 2, sheets, mapping))
    with pytest.raises(StagingIntegrityError, match="Invalid column mapping"):
        service._recipe(service.CsvScope("pos.csv", 2, mapping=mapping.content()))
    with pytest.raises(snapshots.SnapshotError):
        snapshots.open_snapshot_csv(
            snapshots.SourceSnapshot("a" * 64, 1), filename="pos.csv", mapping="mapping"
        )
