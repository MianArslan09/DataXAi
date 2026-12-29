"""
CSV Source - reads local CSV files in chunks via pandas.read_csv so a
large file never needs to be fully materialized in memory at once.

With a confirmed column mapping (etl.column_mapping), every cell is read as
text exactly as written (only an empty cell is blank), and each chunk is mapped
to the staged columns. A mapped file must be read through open_snapshot_csv,
whose screen compares the file's raw header with the confirmed one; pandas
renames repeated header names, so its column names alone cannot prove that.
"""

import logging
from pathlib import Path
from typing import Iterator, Union

import numpy as np
import pandas as pd

from etl._coordinator_diagnostics import safe_log
from etl.exceptions import MalformedSourceError, MissingColumnsError, SourceNotFoundError
from etl.sources._cleanup import close_resources
from etl.sources.contract import CANONICAL_COLUMNS, SourceBatch

logger = logging.getLogger(__name__)

# Mapped files only: every cell stays the text it was written as. Only an empty
# cell is blank, so "NA", "0" and "  " stay text.
TEXT_CELLS = {"dtype": str, "keep_default_na": False, "na_values": [""]}


class CsvSource:
    """Usage: `with CsvSource(path) as source: for batch in source.extract(): ...`"""

    def __init__(
        self,
        path: Union[str, Path],
        batch_size: int = 50_000,
        encoding: str = "utf-8",
        mapping=None,
    ):
        self.path = Path(path)
        self.batch_size = batch_size
        self.encoding = encoding
        self.mapping = mapping
        self._reader = None

    def __enter__(self) -> "CsvSource":
        if self.mapping is not None:
            raise RuntimeError(
                "A mapped CSV file must be read through open_snapshot_csv, "
                "which checks its raw header."
            )
        return self._open(self.path)

    def _open(self, stream_or_path) -> "CsvSource":
        # Unmapped files keep pandas' default reading exactly (recipe file-parser-v1).
        text = {} if self.mapping is None else TEXT_CELLS
        try:
            self._reader = pd.read_csv(
                stream_or_path, chunksize=self.batch_size, encoding=self.encoding, **text
            )
        except FileNotFoundError as exc:
            raise SourceNotFoundError() from exc
        except (pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
            raise MalformedSourceError("Could not parse CSV source.") from exc
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        reader, self._reader = self._reader, None
        if reader is not None:
            close_resources(reader.close, primary_error=exc_val)

    def extract(self) -> Iterator[SourceBatch]:
        if self._reader is None:
            raise RuntimeError(
                "CsvSource must be used as a context manager: `with CsvSource(...) as s:`"
            )
        batch_number = 0
        try:
            for chunk in self._reader:
                if self.mapping is not None:
                    chunk = self.mapping.apply(chunk, missing=np.nan)
                missing = set(CANONICAL_COLUMNS) - set(chunk.columns)
                if missing:
                    raise MissingColumnsError(f"CSV source is missing columns: {sorted(missing)}")
                safe_log(
                    logger,
                    logging.INFO,
                    "csv_source.batch",
                    extra={"batch": batch_number, "rows": len(chunk)},
                )
                yield SourceBatch(
                    data=chunk, source_name=f"csv:{self.path.name}", batch_number=batch_number
                )
                batch_number += 1
        except (pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
            raise MalformedSourceError("Could not parse CSV source.") from exc
