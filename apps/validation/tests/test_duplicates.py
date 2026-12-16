"""R07 pair semantics and the lifetime of the public chunk."""

from contextlib import closing

import pytest

from etl.row_keys import ReadingTracker, RowKey, RowKeyError, iter_row_keys
from etl.tests.test_row_conversion_postgres import source
from etl.tests.test_validation_handoff import CLEAN
from validation.codes import DuplicateBasis
from validation.duplicates import link
from validation.policy import Totals

from .row_cases import sale


@pytest.mark.parametrize("marked_first", [True, False])
def test_one_sided_marks_and_third_match(marked_first):
    firsts = {}
    marks = (("invoice_no", "spelling"), ("invoice_no", "precision"))
    original, later = (marks, ()) if marked_first else ((), marks)
    digest = bytes(32)
    assert link(firsts, RowKey(0, digest, original), 7) is None
    second = link(firsts, RowKey(1, digest, later), 3)
    third = link(firsts, RowKey(2, digest, marks), 4)
    assert second.first_id == third.first_id == 7
    assert second.marks == third.marks == tuple(sorted(marks))
    assert second.basis == DuplicateBasis.NOT_CONFIRMED


def test_released_after_advance_exhaustion_and_close():
    batch = source([CLEAN, CLEAN])
    stream = iter_row_keys(batch, source_kind="CSV", chunk_size=1)
    first = next(stream)
    readings = first.readings
    last = next(stream)
    with pytest.raises(RowKeyError):
        _ = first.keys
    assert first.readings == readings
    assert next(stream, None) is None
    with pytest.raises(RowKeyError):
        _ = last.keys
    with closing(iter_row_keys(batch, source_kind="CSV")) as stream:
        closed = next(stream)
        readings = closed.readings
    with pytest.raises(RowKeyError):
        _ = closed.keys
    assert closed.readings == readings


def test_different_digests_keep_both_notices_without_an_alleged_match():
    tracker, firsts = ReadingTracker(), {}
    for number, value in enumerate(("0017", 17.0)):
        batch = source([sale(invoice_no=value, unit_price=1.5)], number)
        for chunk in iter_row_keys(batch, source_kind="CSV"):
            tracker.add(number, chunk)
            assert link(firsts, chunk.keys[0], number + 1) is None
    totals = Totals(readings=tracker.notices(), precision=tracker.precision_notices())
    totals.counts["batches"] = 2
    duplicates = totals.summary()["duplicates"]
    assert duplicates["candidates"] == 0
    assert duplicates["reading_notices"][0]["field"] == "invoice_no"
    assert duplicates["precision_notices"] == [{"field": "unit_price", "batches": [0, 1]}]
