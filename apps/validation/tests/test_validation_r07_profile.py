"""Instrumentation exercises the lazy iterator without collecting or retaining its keys."""

import tracemalloc
from types import SimpleNamespace

import pytest
from scripts import validation_r07_profile as profile
from scripts import verify_validation_uci as uci

from validation import writer


def synthetic_chunks(sizes):
    start = 0
    for size in sizes:
        chunk = SimpleNamespace(start=start, stop=start + size, released=False)
        chunk.keys = [SimpleNamespace(digest=b"test", padding=bytearray(65536))] * size
        try:
            yield chunk
        finally:
            chunk.keys = None
            chunk.released = True
        start += size


def test_first_allocation_partial_chunk_lookup_and_release(monkeypatch):
    def lookup(run_id, chunk):
        return bytearray(131072)

    monkeypatch.setattr(writer, "iter_row_keys", synthetic_chunks)
    monkeypatch.setattr(writer.duplicates, "prior_firsts", lookup)
    trace = {}
    with profile.observe(trace, writes=False):
        stream = writer.iter_row_keys([3, 1])
        first = next(stream)
        assert trace["key_production"]["peak_increment_bytes"] >= 65536
        assert trace["lookup"]["calls"] == 0
        assert len(writer.duplicates.prior_firsts(1, first)) == 131072
        last = next(stream)
        assert first.released and last.stop - last.start == 1
        assert len(writer.duplicates.prior_firsts(1, last)) == 131072
        assert next(stream, None) is None and last.released
    assert profile.complete(trace, 4)
    assert trace["largest_key_chunk"] == 3 and trace["released_chunks"] == 2
    assert trace["lookup"]["peak_increment_bytes"] >= 131072
    assert trace["traced_peak_bytes"] >= trace["lookup"]["peak_bytes"]
    assert writer.iter_row_keys is synthetic_chunks
    assert writer.duplicates.prior_firsts is lookup
    assert not tracemalloc.is_tracing()


def test_empty_stream_cannot_supply_measurement_evidence(monkeypatch):
    monkeypatch.setattr(writer, "iter_row_keys", synthetic_chunks)
    trace = {}
    with profile.observe(trace, writes=False):
        assert next(writer.iter_row_keys([]), None) is None
    assert trace["largest_key_chunk"] == trace["rows"] == trace["released_chunks"] == 0
    assert trace["key_production"]["calls"] == trace["lookup"]["calls"] == 0
    assert not profile.complete(trace, 0)


def test_close_releases_keys_and_incomplete_work_does_not_pass(monkeypatch):
    monkeypatch.setattr(writer, "iter_row_keys", synthetic_chunks)
    trace = {}
    with profile.observe(trace, writes=False):
        stream = writer.iter_row_keys([2, 1])
        first = next(stream)
        stream.close()
        assert first.released
    assert not profile.complete(trace, 2)


def test_incomplete_index_restores_the_observer_and_closes_the_stream(monkeypatch):
    def chunks(*args, **kwargs):
        yield from synthetic_chunks([1])

    monkeypatch.setattr(writer, "iter_row_keys", chunks)
    monkeypatch.setattr(writer.duplicates, "prior_firsts", lambda run, chunk: {})
    with pytest.raises(ValueError, match="^R07_REPLAY_MISMATCH$"):
        with profile.observe({}, writes=False):
            uci.replay_batch(1, [1], "CSV")
    assert not tracemalloc.is_tracing()
    assert writer.iter_row_keys is chunks


def test_observation_does_not_reset_an_existing_tracer(monkeypatch):
    monkeypatch.setattr(tracemalloc, "is_tracing", lambda: True)
    with pytest.raises(ValueError, match="^R07_TRACING_ALREADY_ACTIVE$"):
        with profile.observe({}, writes=False):
            pytest.fail("Existing tracing was disturbed.")
