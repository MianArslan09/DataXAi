"""Import mapping S1.5: R06 follows the return convention declared with the mapping.

All values are invented. rules-v1.2 changes only R06; the UCI convention keeps the
rules-v1.1 decisions, which test_row_checks still covers.
"""

import pytest

from validation import registries
from validation.handoff import RowStageError
from validation.row_checks import R01, R03, R06, Sale, evaluate

from .row_cases import DEFINITIONS, PRODUCTS, aligned, assess, sale


def test_rules_v1_2_changes_only_r06_and_retires_v1_1():
    assert registries.DEFAULT_RULES_VERSION == "rules-v1.2"
    assert registries.ACTIVE_RULES == {"rules-v1.2"}
    older = registries._plain(registries.RULES["rules-v1.1"].definitions)
    newer = registries._plain(registries.RULES["rules-v1.2"].definitions)
    old_r06 = next(item for item in older["row_checks"] if item["id"] == "R06")
    new_r06 = next(item for item in newer["row_checks"] if item["id"] == "R06")
    assert {key: new_r06[key] for key in old_r06 if key != "inputs"} == {
        key: value for key, value in old_r06.items() if key != "inputs"
    }
    assert new_r06["hold"] is None
    assert set(new_r06["return_marker"]) == set(registries.RETURN_CONVENTIONS)
    assert new_r06["return_status_words"] == [
        "canceled",
        "cancelled",
        "refund",
        "refunded",
        "return",
        "returned",
    ]
    older["row_checks"] = [item for item in older["row_checks"] if item["id"] != "R06"]
    newer["row_checks"] = [item for item in newer["row_checks"] if item["id"] != "R06"]
    assert older == newer


def test_negative_quantity_returns_are_never_flagged():
    (sold, returned, zero, no_invoice), summary = assess(
        sale(invoice_no="INV-1001", quantity=2),
        sale(invoice_no="INV-1006", quantity=-1),
        sale(invoice_no="INV-1007", quantity=0),
        sale(invoice_no="  ", quantity=-1),
        convention="NEGATIVE_QUANTITY",
    )
    for row in (sold, returned, zero):
        assert not row.findings and not row.blocked and not row.holds
    # Only the UCI convention reads the order number, so a blank one does not block R06.
    assert no_invoice.findings == ((R03, "invoice_no", None),)
    assert not no_invoice.blocked
    assert summary["checks"][R06]["findings"] == 0


def test_the_same_return_is_flagged_under_the_uci_convention():
    (row,), _ = assess(sale(invoice_no="INV-1006", quantity=-1))
    assert row.findings == ((R06, "quantity", None),)


def test_no_returns_flags_a_negative_quantity_without_a_hold():
    (sold, returned, zero), _ = assess(
        sale(quantity=2), sale(quantity=-1), sale(quantity=0), convention="NO_RETURNS"
    )
    assert not sold.findings and not zero.findings
    assert returned.findings == ((R06, "quantity", "NO_RETURNS_DECLARED"),)
    assert not returned.holds and not returned.blocked


@pytest.mark.parametrize(
    "status, quantity, flagged",
    [
        ("Returned", -1, False),
        ("  returned ", -1, False),
        ("REFUND", -2, False),
        ("Cancelled", -1, False),
        ("Canceled", -1, False),
        ("Completed", -1, True),
        (None, -1, True),
        ("", -1, True),
        ("Returned", 2, True),
        ("Returned", 0, False),
        ("Completed", 2, False),
        (None, 2, False),
        ("Return pending", -1, True),
        (5, 2, False),
    ],
)
def test_status_column_reads_the_listed_words(status, quantity, flagged):
    (row,), _ = assess(sale(quantity=quantity), convention="STATUS_COLUMN", statuses=[status])
    assert not row.holds and not row.blocked
    assert row.findings == (((R06, "quantity", "STATUS_DISAGREES"),) if flagged else ())


def test_an_unreadable_quantity_still_blocks_r06():
    (row,), _ = assess(sale(quantity="two"), convention="STATUS_COLUMN", statuses=["Returned"])
    assert row.findings == ((R01, "quantity", "QUANTITY_UNPARSEABLE"),)
    assert dict(row.blocked) == {R06: ((R01, "quantity"),)}


def test_a_status_convention_without_a_status_column_stops_the_run():
    batch = aligned([sale(quantity=-1)])
    with pytest.raises(RowStageError):
        evaluate(Sale.at(batch, 0), DEFINITIONS, PRODUCTS, "STATUS_COLUMN")


def test_an_unknown_convention_stops_the_run():
    batch = aligned([sale(quantity=-1)])
    with pytest.raises(RowStageError):
        evaluate(Sale.at(batch, 0), DEFINITIONS, PRODUCTS, "MINUS_SIGN")


def test_the_status_is_trimmed_and_case_folded_and_blank_is_none():
    batch = aligned([sale(quantity=-1), sale(quantity=-1)], statuses=["  Returned ", "   "])
    assert Sale.at(batch, 0).order_status == "returned"
    assert Sale.at(batch, 1).order_status is None
    assert Sale.at(aligned([sale()]), 0).status_column is False
