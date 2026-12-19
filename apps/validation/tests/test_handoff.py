"""D15(a), schema failures, positional lineage and lossless finding inputs."""

import json
from decimal import Decimal, Inexact, localcontext

import pandas as pd
import pytest

from etl.serialization import encode_source_batch
from etl.tests.test_row_conversion_postgres import CLEAN_EVIDENCE, TRIPLE_EVIDENCE, source
from etl.tests.test_validation_handoff import CLEAN, E6, PK, TRIPLE
from etl.transforms import TARGET_COLUMNS
from validation import handoff
from validation.codes import FailureCode
from validation.handoff import Batch, RowStageError, reconcile

V2 = "interpretation-v2"
IMPOSSIBLE = {**TRIPLE_EVIDENCE, "conversion_issues": []}


def test_t17_duplicate_labels_and_impossible_date_in_a_hostile_decimal_context():
    batch = source([CLEAN, E6, TRIPLE, CLEAN])
    batch.data.index = [8, 8, 5, 8]
    before = batch.data.copy(deep=True)
    records = [
        (0, 17, "SAFE", CLEAN_EVIDENCE, True),
        (1, 4, "UNRESOLVED", IMPOSSIBLE, True),
        (2, 22, "UNRESOLVED", TRIPLE_EVIDENCE, True),
        (3, 1, "SAFE", CLEAN_EVIDENCE, True),
    ]
    with localcontext() as context:
        context.prec = 2
        context.traps[Inexact] = True
        read = reconcile(batch, records, profile=PK, version=V2)
        assert context.prec == 2
    pd.testing.assert_frame_equal(batch.data, before)
    assert read.ids == [17, 4, 22, 1]
    assert read.safe_count == 2
    assert read.evidence[1].date_issue == "INVALID_CALENDAR_DATE"
    assert read.evidence[1].conversions == ()
    assert read.typed["unit_price"][1] == Decimal("-1250")
    assert read.raw["invoice_date"][1] == E6[4]
    assert len(read.evidence[2].conversions) == 2


@pytest.mark.parametrize(
    "change",
    [
        {"schema": "date-outcome-v1"},
        {"unexpected": True},
        {"timezone_origin": "guess"},
        {"timezone_status": None},
        {"issue_code": "UNKNOWN_DATE"},
        {"conversion_issues": None},
        {"conversion_issues": [{"field": "stock_code", "code": "PRICE_UNPARSEABLE"}]},
        {"conversion_issues": [{"field": "quantity", "code": "QUANTITY_FRACTIONAL", "x": 1}]},
    ],
)
def test_malformed_evidence_is_located_without_disclosing_it(change):
    row = (0, 1, "SAFE", {**CLEAN_EVIDENCE, **change}, True)
    with pytest.raises(RowStageError) as caught:
        reconcile(source([CLEAN], 7), [row], profile=PK, version=V2)
    assert caught.value.code == FailureCode.EVIDENCE_SCHEMA_UNEXPECTED
    assert (caught.value.batch, caught.value.position) == (7, 0)


@pytest.mark.parametrize(
    "records",
    [
        [],
        [(1, 5, "SAFE", CLEAN_EVIDENCE, True)],
        [(0, 1, "UNRESOLVED", CLEAN_EVIDENCE, True)],
        [(0, 1, "SAFE", CLEAN_EVIDENCE, False)],
        [(0, 1, "SAFE", {**CLEAN_EVIDENCE, "timezone_origin": "explicit_offset"}, True)],
        [(0, 1, "UNRESOLVED", IMPOSSIBLE, True)],
        [(0, 1, "SAFE", CLEAN_EVIDENCE, True)] * 2,
    ],
)
def test_valid_schema_with_wrong_ledger_fails_reconciliation(records):
    with pytest.raises(RowStageError) as caught:
        reconcile(source([CLEAN]), records, profile=PK, version=V2)
    assert caught.value.code == FailureCode.HANDOFF_RECONCILIATION_FAILED


def test_issue_order_is_irrelevant_but_multiplicity_matters():
    issues = TRIPLE_EVIDENCE["conversion_issues"][::-1]
    data = {**TRIPLE_EVIDENCE, "conversion_issues": issues}
    records = [(0, 1, "UNRESOLVED", data, True)]
    reconcile(source([TRIPLE]), records, profile=PK, version=V2)
    issues.append(issues[0])
    with pytest.raises(RowStageError) as caught:
        reconcile(source([TRIPLE]), records, profile=PK, version=V2)
    assert caught.value.code == FailureCode.HANDOFF_RECONCILIATION_FAILED


def test_t8_legacy_requires_its_own_exact_shape():
    batch = source([CLEAN])
    data = {**CLEAN_EVIDENCE, "schema": "date-outcome-v1"}
    records = [(0, 2, "SAFE", data, True)]
    with pytest.raises(RowStageError) as caught:
        reconcile(batch, records, profile=PK, version="pipeline-v1")
    assert caught.value.code == FailureCode.EVIDENCE_SCHEMA_UNEXPECTED
    del data["conversion_issues"]
    result = reconcile(batch, records, profile=PK, version="pipeline-v1")
    assert result.evidence[0].conversions == ()
    with pytest.raises(RowStageError):
        reconcile(batch, records, profile=PK, version=V2)


@pytest.mark.parametrize("name", [field for field in TARGET_COLUMNS if field != "invoice_date"])
def test_all_seven_safe_fields_and_decimal_scale_are_compared(monkeypatch, name):
    original = handoff._typed_and_replay

    def changed(*args):
        typed, issues, replay = original(*args)
        frame = replay.safe_batch.data
        if name == "unit_price":
            frame[name] = [frame[name].array[0].quantize(Decimal("0.0000000000"))]
        else:
            frame[name] = ["changed"]
        return typed, issues, replay

    monkeypatch.setattr(handoff, "_typed_and_replay", changed)
    with pytest.raises(RowStageError) as caught:
        reconcile(source([CLEAN]), [(0, 1, "SAFE", CLEAN_EVIDENCE, True)], profile=PK, version=V2)
    assert caught.value.position == 0


def test_scalar_encoding_once_in_physical_column_order(monkeypatch):
    row = [None, 42, "اردو\x00", Decimal("2.00"), r"\u0000", 1.5, "42", "  "]
    batch = source([row])
    batch.data.insert(0, "extra", [123])
    expected = encode_source_batch(batch)["records"][0]["values"][1:]
    calls = []

    def encode(value):
        calls.append(1)
        return encode_source_batch(value)

    monkeypatch.setattr(handoff, "encode_source_batch", encode)
    view = Batch(batch, {}, {}, [1], [], 0)
    cells = [view.input_value(0, field) for field in TARGET_COLUMNS]
    assert calls == [1]
    assert cells[4] == {"type": "str", "value": r"\u0000"}
    cells[2] = json.loads(cells[2]["ser_v1_json"])
    assert cells == expected
