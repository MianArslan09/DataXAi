"""Tiny in-memory XLSX-shaped ZIP files for the upload tests (only the ZIP directory matters)."""

import io
import warnings
import zipfile

BASE_PARTS = {
    "[Content_Types].xml": b"<Types/>",
    "_rels/.rels": b"<Relationships/>",
    "xl/workbook.xml": b"<workbook/>",
    "xl/worksheets/sheet1.xml": b"<worksheet/>",
}


def xlsx_bytes(extra=None, omit=(), encrypted=False, duplicate=None):
    parts = {name: data for name, data in BASE_PARTS.items() if name not in omit}
    parts.update(extra or {})
    buffer = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # zipfile warns when writing a duplicate name
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, data in parts.items():
                archive.writestr(name, data)
            if duplicate:
                archive.writestr(duplicate, b"<again/>")
    data = bytearray(buffer.getvalue())
    if encrypted:
        # Set the "encrypted" flag of the first central directory entry.
        index = data.find(b"PK\x01\x02")
        data[index + 8] |= 0x1
    return bytes(data)
