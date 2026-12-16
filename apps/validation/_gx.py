"""Run GX in a fresh interpreter. Only aggregate integers enter, only decisions leave."""

import json
import logging
import os
import sys
from contextlib import redirect_stdout


def _validate(bounds):
    import great_expectations as gx
    import pandas as pd

    context = gx.get_context(mode="ephemeral")
    if type(context).__name__ != "EphemeralDataContext":
        raise RuntimeError("GX requires an in-memory context.")
    data = {f"count_{i}": [value] for i, (value, _, _) in enumerate(bounds)}
    source = context.data_sources.add_pandas(name="validation")
    asset = source.add_dataframe_asset(name="aggregates")
    definition = asset.add_batch_definition_whole_dataframe("counts")
    batch = definition.get_batch(batch_parameters={"dataframe": pd.DataFrame(data)})
    decisions = []
    for column, (_, minimum, maximum) in zip(data, bounds, strict=True):
        check = gx.expectations.ExpectColumnValuesToBeBetween(
            column=column, min_value=minimum, max_value=maximum, catch_exceptions=False
        )
        outcome = batch.validate(check)
        result = outcome.result
        if (
            outcome.success is None
            or result.get("element_count") != 1
            or result.get("missing_count") != 0
            or result.get("unexpected_count") != int(not outcome.success)
        ):
            raise RuntimeError("Incomplete GX decision.")
        decisions.append(bool(outcome.success))
    return decisions


def main():
    # These settings and the audit hook apply only to this disposable process.
    os.environ["GX_ANALYTICS_ENABLED"] = "False"
    os.environ["GE_USAGE_STATS"] = "false"
    logging.disable(logging.CRITICAL)
    attempts = []

    def offline(event, args):
        if event in {
            "socket.connect",
            "socket.sendto",
            "socket.sendmsg",
            "socket.getaddrinfo",
            "socket.gethostbyname",
            "socket.gethostbyaddr",
            "socket.getnameinfo",
        }:
            attempts.append(event)
            raise RuntimeError("Network disabled during validation.")

    sys.addaudithook(offline)
    bounds = json.load(sys.stdin)
    with redirect_stdout(sys.stderr):
        decisions = _validate(bounds)
    if attempts:
        raise RuntimeError("Unexpected network access.")
    json.dump(decisions, sys.stdout)


if __name__ == "__main__":
    main()
