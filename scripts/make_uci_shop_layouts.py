"""Write the same UCI sales as three shop-style files and check they read the same.

The sales rows are real public data: the first rows of the UCI "Online Retail II"
workbook. The three layouts are SIMULATED. Column names, statuses, handles, notes
and phone numbers are invented, and no real Pakistani shop, WhatsApp chat or
Instagram account is involved. UCI prices are pounds, but the pk-retail profile
reads every price as PKR, so these files are for testing the import only. Never
use them for forecasting or mix them with the real UCI ingestion.

The check reads each file through its column mapping, as an import would, and
compares the interpreted sales with each other and with the workbook. It needs no
database and prints counts only, never cell values. Run from the repository root:

    python -m scripts.make_uci_shop_layouts --workbook data/online_retail_II.xlsx
        --out FOLDER_OUTSIDE_THE_REPOSITORY
"""

import argparse
import csv
import datetime as dt
import os
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
SOURCE_HEADER = (
    "Invoice",
    "StockCode",
    "Description",
    "Quantity",
    "InvoiceDate",
    "Price",
    "Customer ID",
    "Country",
)
PHONE = "0300-0000017"  # invented; it must not reach the imported rows
HANDLE = "@invented.buyer"

# File name -> (column, Standard Format field or None, invented value or None).
LAYOUTS = {
    "pos-export.xlsx": (
        ("Bill No", "order_id", None),
        ("Bill Date", "order_datetime", None),
        ("Item Code", "product_code", None),
        ("Item", "product_name", None),
        ("Qty", "quantity", None),
        ("Rate", "unit_price", None),
        ("Amount", None, "line total"),
        ("Customer Code", "customer_id", None),
        ("Mobile", None, PHONE),
    ),
    "whatsapp-orders.csv": (
        ("Order #", "order_id", None),
        ("Date & Time", "order_datetime", None),
        ("Customer", "customer_id", None),
        ("Product", "product_name", None),
        ("SKU", "product_code", None),
        ("Pieces", "quantity", None),
        ("Price per piece", "unit_price", None),
        ("Order Status", "order_status", None),
        ("Notes", None, f"call {PHONE}"),
    ),
    "instagram-orders.csv": (
        ("Order Status", "order_status", None),
        ("List Price", None, "7777.77"),
        ("Sale Price", "unit_price", None),
        ("Qty", "quantity", None),
        ("Handle", None, HANDLE),
        ("Item Name", "product_name", None),
        ("Style Code", "product_code", None),
        ("Placed At", "order_datetime", None),
        ("Order Ref", "order_id", None),
        ("Buyer Code", "customer_id", None),
    ),
}


def _text(value):
    return None if value is None else str(value)


def read_sales(workbook, minimum):
    """The first `minimum` workbook rows, extended to the end of the last order."""
    book = openpyxl.load_workbook(workbook, read_only=True, data_only=True)
    try:
        rows = book.worksheets[0].iter_rows(values_only=True)
        if tuple(next(rows)[: len(SOURCE_HEADER)]) != SOURCE_HEADER:
            raise SystemExit("This is not the UCI Online Retail II workbook.")
        sales = []
        for row in rows:
            invoice, code, name, quantity, when, price, customer = row[:7]
            if len(sales) >= minimum and str(invoice) != sales[-1]["order_id"]:
                break
            sales.append(
                {
                    "order_id": str(invoice),
                    "order_datetime": when,
                    "product_code": _text(code),
                    "product_name": name,
                    "quantity": quantity,
                    "unit_price": price,
                    "customer_id": None if customer is None else str(int(customer)),
                    "order_status": ("Returned" if str(invoice).startswith("C") else "Completed"),
                }
            )
        return sales
    finally:
        book.close()


def layout_rows(layout, sales, *, as_text):
    for sale in sales:
        row = []
        for _, field, filler in layout:
            if field is None:
                value = filler
                if filler == "line total":
                    value = float(Decimal(str(sale["unit_price"])) * sale["quantity"])
            else:
                value = sale[field]
            if as_text and isinstance(value, dt.datetime):
                value = value.strftime("%d/%m/%Y %H:%M")
            row.append(value)
        yield row


def write_files(folder, sales):
    for name, layout in LAYOUTS.items():
        header = [column for column, _, _ in layout]
        path = folder / name
        if path.suffix == ".xlsx":
            book = openpyxl.Workbook()
            sheet = book.active
            sheet.title = "Sales"
            sheet.append(header)
            for row in layout_rows(layout, sales, as_text=False):
                sheet.append(row)
            book.save(path)
        else:
            with path.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(header)
                writer.writerows(layout_rows(layout, sales, as_text=True))


def interpret(path, layout):
    """(rows, unresolved positions, interpreted sales, leaked) for one file."""
    import pandas

    from etl.column_mapping import ColumnMapping
    from etl.source_snapshots import capture_snapshot, open_snapshot_csv, open_snapshot_excel
    from etl.transforms import AliasMapper, DateNormalizer
    from submissions.processing import PROFILES

    mapping = ColumnMapping.create(
        header=[column for column, _, _ in layout],
        pairs=[(column, field) for column, field, _ in layout if field],
    )
    opener = open_snapshot_excel if path.suffix == ".xlsx" else open_snapshot_csv
    with opener(capture_snapshot(path), filename=path.name, mapping=mapping) as traversal:
        batches = list(traversal)
    if len(batches) != 1:
        raise SystemExit("Expected one batch.")
    leaked = any(word in batches[0].data.to_csv() for word in (PHONE, HANDLE, "7777.77"))
    result = DateNormalizer(PROFILES["pk-retail"], row_conversion=True).apply(
        AliasMapper().transform(batches[0])
    )

    def blank_as_none(value):
        return None if pandas.isna(value) else value

    dates = {evidence.row.position: evidence.iso_value() for evidence in result.date_evidence}
    typed = result.safe_batch.data
    sales = {}
    for offset, position in enumerate(result.safe_positions):
        row = typed.iloc[offset]
        sales[position] = (
            row["invoice_no"],
            dates[position],
            blank_as_none(row["stock_code"]),
            blank_as_none(row["description"]),
            int(row["quantity"]),
            Decimal(str(row["unit_price"])),
            blank_as_none(row["external_customer_id"]),
        )
    total = len(batches[0].data)
    return total, sorted(set(range(total)) - set(sales)), sales, leaked


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--workbook", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rows", type=int, default=300)
    args = parser.parse_args(argv)
    out = args.out.resolve()
    if out.is_relative_to(ROOT):
        parser.error("--out must be outside the repository.")
    if not 1 <= args.rows <= 5000:
        parser.error("--rows must be from 1 to 5000.")
    if any((out / name).exists() for name in LAYOUTS):
        parser.error("--out already holds these files; choose a new folder.")

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")
    sys.path[:0] = [str(ROOT), str(ROOT / "apps")]
    import django

    django.setup()
    from django.conf import settings

    sales = read_sales(args.workbook, args.rows)
    out.mkdir(parents=True, exist_ok=True)
    write_files(out, sales)

    units = sum(sale["quantity"] for sale in sales)
    spend = sum(Decimal(str(sale["unit_price"])) * sale["quantity"] for sale in sales)
    print(
        f"UCI rows {len(sales)} · orders {len({s['order_id'] for s in sales})} · "
        f"return rows {sum(s['order_id'].startswith('C') for s in sales)} · "
        f"rows without a customer {sum(s['customer_id'] is None for s in sales)}"
    )
    failed = False
    first = None
    with tempfile.TemporaryDirectory() as folder:
        store = Path(folder) / "snapshots"
        store.mkdir(mode=0o700)
        settings.ETL_SNAPSHOT_ROOT = store
        for name, layout in LAYOUTS.items():
            total, unresolved, read, leaked = interpret(out / name, layout)
            first = first if first is not None else read
            checks = {
                "every row read": total == len(sales),
                "same sales as the first file": read == first,
                "same units as UCI": sum(row[4] for row in read.values()) == units,
                "same value as UCI": sum(row[4] * row[5] for row in read.values()) == spend,
                "nothing unmapped imported": not leaked,
            }
            failed |= not all(checks.values())
            print(f"{name}: {total} rows, {len(read)} SAFE, {len(unresolved)} UNRESOLVED")
            for check, passed in checks.items():
                print(f"  {'PASS' if passed else 'FAIL'}  {check}")
    print("RESULT: " + ("FAIL" if failed else "PASS"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
