"""Process-local measurements for the owner-run Gate 5.5 UCI verifier."""

import tracemalloc
from contextlib import ExitStack, closing, contextmanager, nullcontext
from time import perf_counter
from unittest.mock import patch

from etl.row_keys import MAX_KEYS_PER_CHUNK
from validation import handoff, integrity, writer


def _stage():
    return {"calls": 0, "peak_bytes": 0, "peak_increment_bytes": 0, "seconds": 0.0}


@contextmanager
def observe(trace, *, writes):
    """Trace lazy key production and the indexed lookup without retaining call arguments.

    A write includes the lookup and sometimes a lazy batch encoding. Save each peak
    before resetting it so an inner measurement cannot erase an enclosing maximum.
    The caller runs this in a dedicated process with no other validation threads.
    """
    if tracemalloc.is_tracing():
        raise ValueError("R07_TRACING_ALREADY_ACTIVE")
    trace.update(
        scope="Validation service" if writes else "Read-only completed-index replay",
        traced_peak_bytes=0,
        largest_key_chunk=0,
        rows=0,
        released_chunks=0,
        key_production=_stage(),
        lookup=_stage(),
    )
    if writes:
        trace.update(write_chunk=_stage(), batch_encoding=_stage(), completion_recount=_stage())
    active = []

    def sample():
        current, peak = tracemalloc.get_traced_memory()
        trace["traced_peak_bytes"] = max(trace["traced_peak_bytes"], peak)
        for frame in active:
            frame["peak"] = max(frame["peak"], peak)
        return current

    def measure(stage, function, *args, **kwargs):
        baseline = sample()
        frame = {"peak": baseline}
        active.append(frame)
        tracemalloc.reset_peak()
        start = perf_counter()
        try:
            result = function(*args, **kwargs)
        finally:
            elapsed = perf_counter() - start
            sample()
            active.pop()
        if stage != "key_production" or result is not None:
            values = trace[stage]
            values["calls"] += 1
            values["seconds"] += elapsed
            values["peak_bytes"] = max(values["peak_bytes"], frame["peak"])
            growth = frame["peak"] - baseline
            values["peak_increment_bytes"] = max(values["peak_increment_bytes"], growth)
        return result

    @contextmanager
    def window():
        tracemalloc.start()
        try:
            yield
        finally:
            sample()
            tracemalloc.stop()

    original = writer.iter_row_keys

    def chunks(*args, **kwargs):
        # A replay starts a fresh window after loading each source batch. A fresh
        # service run keeps one continuous window, including loads and row writes.
        measurement = nullcontext() if writes else window()
        with measurement, closing(original(*args, **kwargs)) as stream:
            chunk = measure("key_production", next, stream, None)
            while chunk is not None:
                count = chunk.stop - chunk.start
                if not 0 < count <= MAX_KEYS_PER_CHUNK or len(chunk.keys) != count:
                    raise ValueError("R07_PROFILE_INCOMPLETE")
                trace["largest_key_chunk"] = max(trace["largest_key_chunk"], count)
                trace["rows"] += count
                yield chunk
                previous = chunk
                chunk = measure("key_production", next, stream, None)
                if not previous.released:
                    raise ValueError("R07_PROFILE_INCOMPLETE")
                trace["released_chunks"] += 1
                del previous

    def instrument(stack, module, name, stage):
        target = getattr(module, name)

        def observed(*args, **kwargs):
            return measure(stage, target, *args, **kwargs)

        stack.enter_context(patch.object(module, name, observed))

    with ExitStack() as stack:
        stack.enter_context(patch.object(writer, "iter_row_keys", chunks))
        instrument(stack, writer.duplicates, "prior_firsts", "lookup")
        if writes:
            instrument(stack, writer, "write_chunk", "write_chunk")
            instrument(stack, handoff, "encode_source_batch", "batch_encoding")
            instrument(stack, integrity, "reconcile_totals", "completion_recount")
            stack.enter_context(window())
        yield
    trace["key_chunk_within_cap"] = 0 < trace["largest_key_chunk"] <= MAX_KEYS_PER_CHUNK
    if writes:
        # Preserve the original broad write metric for readers of the first report.
        trace["chunk_peak_increment_bytes"] = trace["write_chunk"]["peak_increment_bytes"]


def complete(trace, rows):
    calls = trace["key_production"]["calls"]
    return (
        trace["key_chunk_within_cap"]
        and trace["rows"] == rows
        and 0 < calls == trace["lookup"]["calls"] == trace["released_chunks"]
        and ("write_chunk" not in trace or trace["write_chunk"]["calls"] == calls)
    )
