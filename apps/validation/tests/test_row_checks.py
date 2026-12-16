"""SRS T1, T2, T12–T14 and T17. Exercise the actual ETL inputs."""

import csv

import pytest
from pydantic import ValidationError

from etl.sources.contract import CANONICAL_COLUMNS
from etl.sources.csv_source import CsvSource
from etl.tests.test_row_conversion_postgres import CLEAN_EVIDENCE, source
from etl.tests.test_validation_handoff import CLEAN, E6, PRICE_ONLY, UCI, UNCONFIGURED
from validation import registries
from validation.codes import HoldCode
from validation.handoff import reconcile
from validation.row_checks import R01, R02, R03, R04, R05, R06, X01, X02, Sale, evaluate

from .row_cases import DEFINITIONS, aligned, assess, sale


def test_t12_e1_two_conversion_findings_on_one_held_sale():
    (row,), summary = assess(sale(quantity="two", unit_price="Rs. 1,250"))
    assert row.findings == (
        (R01, "quantity", "QUANTITY_UNPARSEABLE"),
        (R01, "unit_price", "PRICE_UNPARSEABLE"),
    )
    assert row.holds == (HoldCode.HELD_TYPE_UNRESOLVED,)
    assert dict(row.blocked) == {R05: ((R01, "unit_price"),), R06: ((R01, "quantity"),)}
    assert summary["affected_rows"] == summary["held_rows"] == 1
    assert summary["checks"][R01]["findings"] == summary["field_findings"] == 2


def test_t12_e2_three_missing_values_on_one_held_sale():
    (row,), summary = assess(sale(stock_code="  ", quantity=None, unit_price=None))
    assert row.findings == (
        (R04, "stock_code", None),
        (R04, "quantity", None),
        (R04, "unit_price", None),
    )
    assert row.holds == (HoldCode.HELD_VALUE_MISSING,)
    assert dict(row.blocked) == {R05: ((R04, "unit_price"),), R06: ((R04, "quantity"),)}
    assert dict(row.unassessed) == {X01: ((R04, "stock_code"),)}
    assert summary["affected_rows"] == summary["held_rows"] == 1
    assert summary["checks"][R04]["findings"] == summary["field_findings"] == 3


def test_t13_excel_ids_and_blank_customer_have_different_outcomes():
    (invoice, customer, blank, stock), _ = assess(
        sale(invoice_no=123.5, quantity=-1),
        sale(external_customer_id=123.5),
        sale(external_customer_id="  "),
        sale(stock_code=123.5),
    )
    assert invoice.findings == ((R01, "invoice_no", "IDENTIFIER_NON_INTEGRAL"),)
    assert dict(invoice.blocked) == {R06: ((R01, "invoice_no"),)}
    assert customer.findings == ((R01, "external_customer_id", "IDENTIFIER_NON_INTEGRAL"),)
    assert dict(customer.unassessed) == {X02: ((R01, "external_customer_id"),)}
    assert not customer.excluded
    assert blank.excluded == (X02,) and not blank.holds and not blank.findings
    assert stock.findings == ((R01, "stock_code", "IDENTIFIER_NON_INTEGRAL"),)
    assert dict(stock.unassessed) == {X01: ((R01, "stock_code"),)}


@pytest.mark.parametrize("invoice", [None, "", "  "])
def test_t2_missing_invoice_and_multiple_distinct_blockers(invoice):
    (blank, both, price), _ = assess(
        sale(invoice_no=invoice, quantity=-1), sale(invoice_no=invoice, quantity="two"), PRICE_ONLY
    )
    assert blank.findings == ((R03, "invoice_no", None),)
    assert dict(blank.blocked) == {R06: ((R03, "invoice_no"),)}
    assert set(dict(both.blocked)[R06]) == {(R03, "invoice_no"), (R01, "quantity")}
    assert len(price.findings) == 1
    assert dict(price.blocked) == {R05: ((R01, "unit_price"),)}


@pytest.mark.parametrize(
    "invoice, quantity, conflict",
    [
        ("C1", -2, False),
        ("C1", 1, True),
        ("C1", 0, False),
        ("A1", -2, True),
        ("A1", 1, False),
        ("A1", 0, False),
        (" C1", -1, True),
        ("c1", -1, True),
    ],
)
def test_sign_uses_the_exact_marker_and_never_holds(invoice, quantity, conflict):
    (row,), _ = assess(sale(invoice_no=invoice, quantity=quantity, unit_price=0))
    assert not row.holds and not row.blocked
    assert row.findings == (((R06, "quantity", None),) if conflict else ())


def test_t17_readable_negative_price_survives_an_impossible_date():
    (row,), summary = assess(E6)
    assert row.findings == (
        (R02, "invoice_date", "INVALID_CALENDAR_DATE"),
        (R05, "unit_price", None),
    )
    assert row.holds == (HoldCode.HELD_DATE_UNRESOLVED, HoldCode.HELD_PRICE_NEGATIVE)
    assert summary["affected_rows"] == summary["held_rows"] == 1


def test_safe_unknown_timezone_holds_without_a_finding():
    (row,), summary = assess(CLEAN, profile=UNCONFIGURED)
    assert summary["safe"] == 1 and not row.findings
    assert row.holds == (HoldCode.HELD_TIMEZONE_UNKNOWN,)


def test_t14_long_invoice_and_case_sensitive_product_exclusion():
    (long_id, mixed, fee), summary = assess(
        sale(invoice_no="P" * 33), sale(stock_code="delivery"), sale(stock_code=" COD-FEE ")
    )
    assert not long_id.holds and not long_id.findings and not long_id.excluded
    assert not mixed.excluded and fee.excluded == (X01,)
    assert summary["uses"]["customer_value"]["passes"] == 2


def _assess_stock_batch(batch):
    records = [(pos, pos + 1, "SAFE", CLEAN_EVIDENCE, True) for pos in range(len(batch))]
    read = reconcile(batch, records, profile=UCI, version="interpretation-v2")
    codes = registries.NON_PRODUCT_LISTS["uci-online-retail-ii", 2].codes
    return [evaluate(Sale.at(read, pos), DEFINITIONS, codes) for pos in range(len(batch))]


def test_x01_float_with_blank_and_text_have_the_same_classification():
    numeric = source([sale(stock_code=23444), sale(stock_code=None)])
    numeric.data["StockCode"] = numeric.data["StockCode"].astype("float64")
    number, blank = _assess_stock_batch(numeric)
    (text,) = _assess_stock_batch(source([sale(stock_code="23444")]))
    assert number.excluded == text.excluded == (X01,)
    assert not number.findings and not text.findings
    assert blank.findings == ((R04, "stock_code", None),)
    assert dict(blank.unassessed) == {X01: ((R04, "stock_code"),)}
    assert not blank.excluded


def test_x01_trims_text_without_rewriting_its_spelling():
    padded, literal = _assess_stock_batch(
        source([sale(stock_code=" 23444 "), sale(stock_code="23444.0")])
    )
    assert padded.excluded == (X01,)
    assert not literal.excluded and not literal.unassessed


def test_x01_case_sensitive_match_with_only_uppercase_listed():
    # Both spellings occur in the real UCI lists. Isolate one to test exact matching.
    (lower, upper), _ = assess(
        sale(stock_code="m"), sale(stock_code="M"), products=frozenset({"M"})
    )
    assert not lower.excluded and not lower.unassessed
    assert upper.excluded == (X01,)


def test_x01_real_csv_preserves_classification_across_inferred_types(tmp_path):
    path = tmp_path / "stock-codes.csv"
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(CANONICAL_COLUMNS)
        for code in ("23444", "", "23444", "85123A", " 23444 "):
            writer.writerow(sale(stock_code=code))

    with CsvSource(path, batch_size=2) as reader:
        numeric, mixed, last = reader.extract()
    assert numeric.data["StockCode"].dtype == "float64"
    assert isinstance(mixed.data["StockCode"].iloc[0], str)
    assert last.data["StockCode"].dtype.kind in "iu"
    number, blank = _assess_stock_batch(numeric)
    text, product = _assess_stock_batch(mixed)
    (final,) = _assess_stock_batch(last)
    assert number.excluded == text.excluded == final.excluded == (X01,)
    assert dict(blank.unassessed) == {X01: ((R04, "stock_code"),)}
    assert not blank.excluded and not product.excluded and not product.unassessed


def test_lenient_values_accepted_by_etl_do_not_gain_a_new_finding():
    (row,), _ = assess(sale(quantity=" 2 ", unit_price="1_250.00"))
    assert not row.findings and not row.blocked and not row.holds


def test_strict_boundary_does_not_reparse_or_print_inputs():
    data = Sale.at(aligned([CLEAN]), 0).model_dump()
    with pytest.raises(ValidationError) as caught:
        Sale(**{**data, "quantity": "private-synthetic-probe"})
    assert "private-synthetic-probe" not in str(caught.value)
