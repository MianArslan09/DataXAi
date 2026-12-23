"""Upload safety for submissions (api-10a-v1 §5): file names, streaming, XLSX checks.

The web process only receives and stores the file. It never opens the data:
CSV content is read only by the ETL in the worker, and an XLSX workbook is
checked here through its ZIP directory alone. The worker repeats the XLSX
checks before binding (gate B3), using `inspect_xlsx` from this module.
"""

import hashlib
import os
import re
import secrets
import shutil
import uuid
import zipfile
from pathlib import Path

from django.conf import settings
from django.core.files.uploadhandler import FileUploadHandler

from .exceptions import (
    FileTooLarge,
    InvalidXlsx,
    NoFileUploaded,
    StorageFull,
    UnsupportedFileType,
    UploadsNotConfigured,
    XlsxLimitsExceeded,
)
from .models import SOURCE_REFERENCE_PATTERN

SOURCE_KINDS = {".csv": "CSV", ".xlsx": "EXCEL"}
INCOMING_DIRNAME = ".incoming"
FILE_FIELD = "file"

# Stored names stay short so "<root>\<36-character id>\<name>" fits the Windows
# 260-character path limit (the root itself is limited to 80 characters).
MAX_SOURCE_REFERENCE_LENGTH = 120
MAX_ORIGINAL_FILENAME_LENGTH = 255
# Room for the multipart boundaries, headers and the small profile field.
MULTIPART_ALLOWANCE_BYTES = 64 * 1024

_UNSAFE_CHARACTERS = re.compile(r"[^A-Za-z0-9_. -]")
_RESERVED_STEMS = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"COM{n}" for n in range(10)}
    | {f"LPT{n}" for n in range(10)}
)
_ZIP_LOCAL_HEADER = b"PK\x03\x04"


def _strip_name(name: str) -> str:
    """Base name only, without the trailing dots and spaces Windows ignores."""
    base = re.split(r"[\\/]", name or "")[-1]
    return base.strip().rstrip(" .")


def source_kind_for(name: str) -> str:
    """CSV or EXCEL from the file extension; anything else is refused."""
    kind = SOURCE_KINDS.get(os.path.splitext(_strip_name(name))[1].lower())
    if kind is None:
        raise UnsupportedFileType()
    return kind


def original_filename_for(name: str) -> str:
    """The name shown back to people: base name, printable characters, at most 255."""
    base = "".join(ch for ch in _strip_name(name) if ch.isprintable())
    return base[:MAX_ORIGINAL_FILENAME_LENGTH]


def safe_source_reference(name: str, submission_id: uuid.UUID) -> str:
    """The stored file name, also used as the ETL source label (contract §5 item 6).

    Characters outside [A-Za-z0-9_. -] become "_", leading non-alphanumerics and
    trailing dots or spaces are removed, the extension is lowercased, Windows
    reserved stems get the prefix "file_", and an empty result becomes
    "upload_<first 8 characters of the id>". At most 120 characters.
    """
    stem, extension = os.path.splitext(_strip_name(name))
    extension = extension.lower()
    if extension not in SOURCE_KINDS:
        raise UnsupportedFileType()
    stem = _UNSAFE_CHARACTERS.sub("_", stem)
    stem = re.sub(r"\A[^A-Za-z0-9]+", "", stem).rstrip(" .")
    if stem.partition(".")[0].rstrip(" ").upper() in _RESERVED_STEMS:
        stem = f"file_{stem}"
    stem = stem[: MAX_SOURCE_REFERENCE_LENGTH - len(extension)].rstrip(" .")
    if not stem:
        stem = f"upload_{submission_id.hex[:8]}"
    reference = f"{stem}{extension}"
    if not re.match(SOURCE_REFERENCE_PATTERN, reference):
        raise UnsupportedFileType()
    return reference


def upload_root() -> Path:
    """The configured upload folder; 503 when it is not set or does not exist."""
    root = str(settings.SUBMISSIONS_UPLOAD_ROOT or "")
    if not root or not Path(root).is_absolute() or not Path(root).is_dir():
        raise UploadsNotConfigured()
    return Path(root)


def require_free_space(root: Path) -> None:
    """Refuse an upload before reading it when the disk is nearly full (507)."""
    if shutil.disk_usage(root).free < settings.SUBMISSIONS_MIN_FREE_BYTES:
        raise StorageFull()


def stored_file_path(root: Path, storage_path: str) -> Path:
    """The absolute path of a stored submission file (storage_path is relative)."""
    return root.joinpath(*storage_path.split("/"))


def inspect_xlsx(path: Path) -> None:
    """Check an XLSX file through its ZIP directory only; the data is never opened.

    Refuses (invalid_xlsx): anything that is not a plain ZIP starting at byte 0,
    a workbook without [Content_Types].xml or xl/workbook.xml, duplicate entry
    names, encrypted entries and macro workbooks (xl/vbaProject.bin).
    Refuses (xlsx_limits_exceeded): more entries, more uncompressed bytes, or a
    higher per-entry compression ratio than the SUBMISSIONS_XLSX_* settings allow.
    """
    try:
        with open(path, "rb") as handle:
            if handle.read(4) != _ZIP_LOCAL_HEADER:
                raise InvalidXlsx()
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, ValueError, EOFError):
        raise InvalidXlsx() from None

    if len(entries) > settings.SUBMISSIONS_XLSX_MAX_ENTRIES:
        raise XlsxLimitsExceeded()
    names = [entry.filename.lower() for entry in entries]
    if len(set(names)) != len(names):
        raise InvalidXlsx()
    if "[content_types].xml" not in names or "xl/workbook.xml" not in names:
        raise InvalidXlsx()
    if "xl/vbaproject.bin" in names:
        raise InvalidXlsx()
    ratio = settings.SUBMISSIONS_XLSX_MAX_COMPRESSION_RATIO
    total = 0
    for entry in entries:
        if entry.flag_bits & 0x1:
            raise InvalidXlsx()
        if entry.file_size > ratio * max(entry.compress_size, 1):
            raise XlsxLimitsExceeded()
        total += entry.file_size
        if total > settings.SUBMISSIONS_XLSX_MAX_UNCOMPRESSED_BYTES:
            raise XlsxLimitsExceeded()


class IncomingFile:
    """What the upload handler hands to the view: a closed file on disk."""

    def __init__(self, path: Path, name: str, size: int, sha256: str):
        self.path = path
        self.name = name
        self.size = size
        self.sha256 = sha256

    def close(self):
        """Nothing is held open; present because Django may close uploaded files."""

    def discard(self):
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


class IncomingFileHandler(FileUploadHandler):
    """Streams the one uploaded file into <root>/.incoming while hashing it.

    - Refuses the request from Content-Length before reading the body (413).
    - Refuses a file field other than "file", a second file, and an unsupported
      extension before writing anything.
    - Counts bytes while streaming and stops above the size limit (413).
    Every partial file is removed by `discard_partial()`, which the view calls
    whenever parsing fails.
    """

    chunk_size = 64 * 1024

    def __init__(self, request, root: Path, max_bytes: int):
        super().__init__(request)
        self.incoming_dir = root / INCOMING_DIRNAME
        self.max_bytes = max_bytes
        self.files_seen = 0
        self._handle = None
        self._path = None
        self._hash = None
        self._size = 0
        self._name = ""

    def handle_raw_input(self, input_data, META, content_length, boundary, encoding=None):
        if content_length and content_length > self.max_bytes + MULTIPART_ALLOWANCE_BYTES:
            raise FileTooLarge()
        return None

    def new_file(self, field_name, file_name, *args, **kwargs):
        super().new_file(field_name, file_name, *args, **kwargs)
        self.files_seen += 1
        if field_name != FILE_FIELD or self.files_seen > 1:
            raise NoFileUploaded()
        source_kind_for(file_name)
        self.incoming_dir.mkdir(exist_ok=True)
        self._path = self.incoming_dir / f"{secrets.token_hex(16)}.part"
        self._handle = open(self._path, "xb")
        self._hash = hashlib.sha256()
        self._size = 0
        self._name = file_name

    def receive_data_chunk(self, raw_data, start):
        self._size += len(raw_data)
        if self._size > self.max_bytes:
            raise FileTooLarge()
        self._hash.update(raw_data)
        self._handle.write(raw_data)
        return None

    def file_complete(self, file_size):
        self._handle.flush()
        os.fsync(self._handle.fileno())
        self._handle.close()
        self._handle = None
        return IncomingFile(self._path, self._name, self._size, self._hash.hexdigest())

    def discard_partial(self):
        """Close and delete a file left behind by a failed parse."""
        if self._handle is not None:
            self._handle.close()
            self._handle = None
        if self._path is not None:
            try:
                self._path.unlink()
            except FileNotFoundError:
                pass
