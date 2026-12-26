"""Write the DataXAi order sheet templates (Standard Sales Format, step S1.3).

    python scripts/make_order_sheet_template.py

Writes frontend/public/templates/dataxai-order-sheet.csv and .xlsx. Both hold only
the heading row, so no example sale can be imported by mistake. No cell below the
heading is formatted either, because the Excel reader would read formatted empty
rows as rows. Every column name is one that the mapping suggestions recognise
(apps/submissions/mapping.py), so a shop that uses the sheet gets every column
matched for it. A test checks this.
"""

import csv
import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

COLUMNS = (
    "Order No",
    "Date Time",
    "Item Code",
    "Item Name",
    "Qty",
    "Rate",
    "Customer ID",
    "Unit",
    "Status",
    "Discount",
    "City",
    "Payment Method",
)
OUTPUT = Path(__file__).resolve().parent.parent / "frontend" / "public" / "templates"
FIXED_TIME = datetime.datetime(2026, 12, 25)


def write_csv(path):
    with path.open("w", encoding="utf-8", newline="") as handle:
        csv.writer(handle, lineterminator="\r\n").writerow(COLUMNS)


def write_xlsx(path):
    book = Workbook()
    sheet = book.active
    sheet.title = "Orders"
    sheet.append(COLUMNS)
    for position, name in enumerate(COLUMNS, start=1):
        letter = get_column_letter(position)
        sheet[f"{letter}1"].font = Font(bold=True)
        sheet.column_dimensions[letter].width = max(12, len(name) + 4)
    sheet.freeze_panes = "A2"
    # Fixed document times. The zip entries still carry the write time, so the bytes
    # of the .xlsx differ between runs; its content does not.
    book.properties.created = FIXED_TIME
    book.properties.modified = FIXED_TIME
    book.properties.creator = "DataXAi"
    book.save(path)


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    write_csv(OUTPUT / "dataxai-order-sheet.csv")
    write_xlsx(OUTPUT / "dataxai-order-sheet.xlsx")
    print(f"Wrote the order sheet templates to {OUTPUT}.")


if __name__ == "__main__":
    main()
