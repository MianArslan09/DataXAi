"""T3, T4, T18, T22. Count rows, findings and uses independently."""

import pytest

from etl.tests.test_validation_handoff import CLEAN, PRICE_ONLY
from validation import registries
from validation.codes import HoldCode
from validation.handoff import RowStageError
from validation.policy import POLICY_HEADING, Totals, describe_rate
from validation.row_checks import R05, X01, X02

from .row_cases import assess, sale


def test_t4_six_sales():
    _, summary = assess(
        CLEAN,
        sale(external_customer_id=None),
        sale(stock_code="DELIVERY"),
        PRICE_ONLY,
        sale(unit_price="-1250"),
        sale(invoice_no="   ", quantity=-1),
    )
    assert summary["field_findings"] == summary["affected_rows"] == summary["held_rows"] == 3
    assert summary["classifications"][X01]["excluded"] == 1
    assert summary["classifications"][X02]["excluded"] == 1
    assert summary["uses"] == {
        "publication": {"passes": 3, "held": 3, "excluded": 0},
        "product_demand": {"passes": 2, "held": 3, "excluded": 1},
        "customer_value": {"passes": 1, "held": 3, "excluded": 2},
    }
    assert describe_rate(summary["checks"][R05]) == "80% of 5 assessed, 1 not assessed"
    assert "warehouse compatibility not yet checked" in POLICY_HEADING
    for check in summary["checks"].values():
        assert check["passed"] + check["flagged"] + check["not_assessed"] == 6
    for counts in summary["classifications"].values():
        assert sum(counts.values()) == 6


def test_t22_held_non_product_counts_once_in_each_use():
    (row,), summary = assess(
        sale(stock_code="B", unit_price=-1),
        products=registries.NON_PRODUCT_LISTS["uci-online-retail-ii", 2].codes,
    )
    assert row.findings == ((R05, "unit_price", None),)
    assert row.excluded == (X01,) and row.holds == (HoldCode.HELD_PRICE_NEGATIVE,)
    assert summary["classifications"][X01]["excluded"] == 1
    for use in summary["uses"].values():
        assert use == {"passes": 0, "held": 1, "excluded": 0}


def test_t18_null_rate_and_overlapping_exclusions():
    _, summary = assess(PRICE_ONLY, PRICE_ONLY)
    check = summary["checks"][R05]
    assert check["not_assessed"] == 2 and check["pass_rate"] is None
    assert describe_rate(check) == "No rows assessed"
    _, overlap = assess(sale(stock_code="DELIVERY", external_customer_id=None))
    assert overlap["uses"]["customer_value"]["excluded"] == 1
    assert sum(c["excluded"] for c in overlap["classifications"].values()) == 2


def test_t3_broken_bucket_and_untyped_notices_are_rejected():
    totals = Totals()
    totals.counts["publication", "passes"] = 1
    with pytest.raises(RowStageError):
        totals.summary()
    totals.counts.clear()
    totals.readings = ({"field": "private-synthetic-probe"},)
    with pytest.raises(RowStageError):
        totals.summary()
