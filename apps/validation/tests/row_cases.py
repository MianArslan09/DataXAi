"""Small disposable examples using the public ETL interpreter."""

import pandas as pd

from etl.sources.contract import SourceBatch
from etl.tests.test_row_conversion_postgres import source
from etl.tests.test_validation_handoff import CLEAN, PK
from etl.transforms import TARGET_COLUMNS, AliasMapper, DateNormalizer
from validation import registries
from validation.handoff import reconcile
from validation.policy import Totals, buckets
from validation.row_checks import Sale, evaluate

RULES = registries.RULES[registries.DEFAULT_RULES_VERSION].definitions
DEFINITIONS = {item["code"]: item for item in RULES["row_checks"]}
PRODUCTS = registries.NON_PRODUCT_LISTS["pk-presentation", 1].codes


def sale(**values):
    row = CLEAN.copy()
    for name, value in values.items():
        row[TARGET_COLUMNS.index(name)] = value
    return row


def aligned(rows, profile=PK, statuses=None):
    batch = source(rows)
    if statuses is not None:
        # A mapped file stages its optional columns after the eight canonical ones.
        frame = batch.data.copy()
        frame["order_status"] = pd.Series(statuses, dtype=object)
        batch = SourceBatch(frame, batch.source_name, batch.batch_number, batch.extracted_at)
    replay = DateNormalizer(profile, row_conversion=True).apply(AliasMapper().transform(batch))
    dates = {issue.row.position: issue.code.value for issue in replay.issues}
    records = []
    for pos, date in enumerate(replay.date_evidence):
        data = {
            "schema": "interpretation-outcome-v2",
            "timezone_status": date.timezone_status.value,
            "timezone_origin": date.timezone_origin,
            "issue_code": dates.get(pos),
            "conversion_issues": [
                {"field": issue.column, "code": issue.code.value}
                for issue in replay.conversion_issues
                if issue.row.position == pos
            ],
        }
        status = "SAFE" if pos in replay.safe_positions else "UNRESOLVED"
        records.append((pos, pos + 1, status, data, True))
    return reconcile(batch, records, profile=profile, version="interpretation-v2")


def assess(*rows, profile=PK, products=PRODUCTS, convention="INVOICE_PREFIX_C", statuses=None):
    batch = aligned(rows, profile, statuses)
    totals = Totals()
    totals.counts.update(batches=1, safe=batch.safe_count, unresolved=len(rows) - batch.safe_count)
    result = []
    for pos in range(len(rows)):
        item = evaluate(Sale.at(batch, pos), DEFINITIONS, products, convention)
        totals.add(item, buckets(item, RULES["uses"]), None)
        result.append(item)
    return result, totals.summary()
