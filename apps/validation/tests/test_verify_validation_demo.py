"""Gate 5.5: the owner-run demo comparison (SRS §12, T9), without a database."""

from collections import Counter
from types import SimpleNamespace

import openpyxl
import pytest
from scripts import verify_validation_demo as demo

COLUMNS = ["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price"]
HEADER = [*COLUMNS, "Customer ID", "Country"]


def event(code, data_row, *, sheet="", sheet_row="", reference=""):
    return {
        "data_row": str(data_row),
        "csv_line": str(data_row + 2),
        "sheet": sheet,
        "sheet_row": str(sheet_row),
        "code": code,
        "reference_row": str(reference),
    }


def compare(expected, actual, kind="field_findings"):
    return demo.compare_multisets(Counter(expected), Counter(actual), demo.KINDS[kind])


FOUND = ((0, 1), "quantity", "VALUE_UNREADABLE", "QUANTITY_UNPARSEABLE")
NEGATIVE = ((0, 2), "unit_price", "UNIT_PRICE_NEGATIVE", None)


def test_an_exact_match_passes():
    result = compare([FOUND, NEGATIVE], [FOUND, NEGATIVE])
    assert result["passed"] and (result["expected"], result["saved"]) == (2, 2)


def test_matching_totals_still_fail_on_a_missed_fault_and_a_false_alarm():
    alarm = ((0, 3), "invoice_date", "DATE_UNRESOLVED", "DATE_ONLY")
    result = compare([FOUND, NEGATIVE], [FOUND, alarm])
    assert result["expected"] == result["saved"] == 2
    assert (result["missing"], result["extra"], result["misplaced"]) == (1, 1, 0)
    assert result["first_missing"] == [[[0, 2], "unit_price", "UNIT_PRICE_NEGATIVE", None]]
    assert not result["passed"]


def test_the_right_finding_on_the_wrong_row_or_field_is_misplaced():
    wrong_row = ((1, 1), *FOUND[1:])
    wrong_field = (FOUND[0], "unit_price", *FOUND[2:])
    for saved in (wrong_row, wrong_field):
        result = compare([FOUND], [saved])
        assert (result["missing"], result["extra"], result["misplaced"]) == (0, 0, 1)
        assert result["first_misplaced"][0]["saved"][0] == list(saved[0])


def test_a_finding_saved_twice_fails_although_the_distinct_entries_match():
    result = demo.compare_multisets(
        Counter([FOUND, NEGATIVE]), Counter({FOUND: 2, NEGATIVE: 1}), demo.KINDS["field_findings"]
    )
    assert (result["duplicated"], result["missing"], result["extra"]) == (1, 0, 0)
    unexpected = compare([], [FOUND, FOUND])
    assert (unexpected["extra"], unexpected["duplicated"]) == (1, 1)


def test_the_planted_copy_self_test_needs_the_comparison_to_see_it(monkeypatch):
    expected = Counter([FOUND, NEGATIVE])
    same = demo.KINDS["field_findings"]
    assert demo.planted_copy_detected(expected, Counter([FOUND, NEGATIVE]), same)
    assert not demo.planted_copy_detected(expected, Counter(), same)

    def blind(expected, actual, same):  # a set comparison cannot see repeats
        passed = set(expected) == set(actual)
        return {"passed": passed, "duplicated": 0}

    monkeypatch.setattr(demo, "compare_multisets", blind)
    assert not demo.planted_copy_detected(expected, Counter([FOUND, NEGATIVE]), same)


def test_a_wrong_duplicate_link_is_misplaced_on_its_copy():
    right = ((0, 5), (0, 4), "CONFIRMED", ())
    wrong = ((0, 5), (0, 3), "CONFIRMED", ())
    result = compare([right], [wrong], "duplicate_results")
    assert result["misplaced"] == 1 and not result["passed"]
    marked = ((0, 5), (0, 4), "NOT_CONFIRMED", (("quantity", "precision"),))
    assert compare([right], [marked], "duplicate_results")["misplaced"] == 1


def rows_of(*blanks):
    return [("", index, blank) for index, blank in enumerate(blanks)]


def test_the_answer_key_becomes_the_expected_multisets():
    lines = [
        event("QTY_UNPARSEABLE", 0),
        event("PRICE_UNPARSEABLE", 1),
        event("INVOICE_BLANK", 2),
        event("PRICE_NEGATIVE", 3),
        event("SIGN_CONFLICT_RETURN", 4),
        event("DATE_ORDER_CONFLICT", 5),
        event("NON_PRODUCT", 6),
        event("DUPLICATE_ROW", 8, reference=7),
        event("PRICE_OUTLIER", 9),
        event("URDU_DIGITS", 10),
    ]
    rows = rows_of(*[False] * 7, True, True, False, False)
    places = demo.locator(rows, "csv", {}, 4)
    expected = demo.expected_entries(lines, rows, places)
    assert expected["field_findings"] == Counter(
        {
            ((0, 0), "quantity", "VALUE_UNREADABLE", "QUANTITY_UNPARSEABLE"): 1,
            ((0, 1), "unit_price", "VALUE_UNREADABLE", "PRICE_UNPARSEABLE"): 1,
            ((0, 2), "invoice_no", "INVOICE_NUMBER_REQUIRED", None): 1,
            ((0, 3), "unit_price", "UNIT_PRICE_NEGATIVE", None): 1,
            ((1, 0), "quantity", "SIGN_CONFLICT_UNEXPLAINED", None): 1,
            ((1, 1), "invoice_date", "DATE_UNRESOLVED", "DATE_ORDER_CONFLICT"): 1,
        }
    )
    assert expected["not_assessed_results"] == Counter(
        {
            ((0, 0), "SIGN_CONFLICT_UNEXPLAINED", (("VALUE_UNREADABLE", "quantity"),)): 1,
            ((0, 1), "UNIT_PRICE_NEGATIVE", (("VALUE_UNREADABLE", "unit_price"),)): 1,
            ((0, 2), "SIGN_CONFLICT_UNEXPLAINED", (("INVOICE_NUMBER_REQUIRED", "invoice_no"),)): 1,
        }
    )
    assert expected["holds"] == Counter(
        {
            ((0, 0), "HELD_TYPE_UNRESOLVED"): 1,
            ((0, 1), "HELD_TYPE_UNRESOLVED"): 1,
            ((0, 2), "HELD_INVOICE_MISSING"): 1,
            ((0, 3), "HELD_PRICE_NEGATIVE"): 1,
            ((1, 1), "HELD_DATE_UNRESOLVED"): 1,
        }
    )
    # Guest rows come from the file itself, the duplicate copy included.
    assert expected["classifications"] == Counter(
        {
            ((1, 2), "EXCLUDED_NON_PRODUCT"): 1,
            ((1, 3), "EXCLUDED_UNIDENTIFIED_CUSTOMER"): 1,
            ((2, 0), "EXCLUDED_UNIDENTIFIED_CUSTOMER"): 1,
        }
    )
    assert expected["duplicate_results"] == Counter({((2, 0), (1, 3), "CONFIRMED", ()): 1})
    assert expected["duplicate_links"] == Counter({((2, 0), (1, 3)): 1})
    assert expected["classifications_not_assessed"] == Counter()
    assert sum(expected["policy_rows"].values()) == len(set(expected["policy_rows"])) == 11


def test_the_no_type_fault_variant_expects_no_r01():
    lines = [event("PRICE_NEGATIVE", 0), event("DATE_ONLY", 1)]
    expected = demo.expected_entries(lines, rows_of(False, False), [(0, 0), (0, 1)])
    assert not any(entry[2] == "VALUE_UNREADABLE" for entry in expected["field_findings"])


def test_two_events_on_one_row_are_refused():
    lines = [event("QTY_FRACTIONAL", 0), event("DATE_ONLY", 0)]
    with pytest.raises(ValueError, match="MANIFEST_TWO_EVENTS_ON_ONE_ROW"):
        demo.expected_entries(lines, rows_of(False), [(0, 0)])


@pytest.mark.parametrize(
    "line, failure",
    [
        (event("NEW_CODE", 0), "MANIFEST_CODE_UNKNOWN"),
        (event("DATE_ONLY", 5), "MANIFEST_ROW_OUTSIDE_FILE"),
        ({**event("DATE_ONLY", 0), "csv_line": "3"}, "MANIFEST_CSV_LINE_MISMATCH"),
        (event("DUPLICATE_ROW", 1, reference=0) | {"reference_row": "1"}, "REFERENCE_MISMATCH"),
        (event("DATE_ONLY", 1, reference=0), "MANIFEST_REFERENCE_UNEXPECTED"),
    ],
)
def test_manifest_lines_must_point_at_real_rows(line, failure):
    with pytest.raises(ValueError, match=failure):
        demo.check_manifest_coordinates([line], rows_of(False, False), "csv")


def test_csv_rows_report_blank_customers(tmp_path):
    path = tmp_path / "sales.csv"
    lines = [",".join(HEADER), "A,B,C,1,D,2,C001,PK", "A,B,C,1,D,2,,PK", "A,B,C,1,D,2,  ,PK"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert demo.read_rows(path, "csv") == [("", 0, False), ("", 1, True), ("", 2, True)]


def workbook(tmp_path, sheets):
    book = openpyxl.Workbook()
    book.remove(book.active)
    for name, customers in sheets.items():
        sheet = book.create_sheet(name)
        sheet.append(HEADER)
        for customer in customers:
            sheet.append(["A", "B", "C", "1", "D", "2", customer, "PK"])
    path = tmp_path / "sales.xlsx"
    book.save(path)
    return path


def test_xlsx_rows_follow_the_workbook_and_its_coordinates(tmp_path):
    path = workbook(tmp_path, {"Year 2024": ["C1", None, "C2"], "Year 2025": [None, "C3"]})
    rows = demo.read_rows(path, "xlsx")
    assert rows == [
        ("Year 2024", 0, False),
        ("Year 2024", 1, True),
        ("Year 2024", 2, False),
        ("Year 2025", 0, True),
        ("Year 2025", 1, False),
    ]
    sheets = {"Year 2024": 3, "Year 2025": 2}
    assert demo.locator(rows, "xlsx", sheets, 2) == [(0, 0), (0, 1), (1, 0), (2, 0), (2, 1)]
    good = event("DATE_ONLY", 3, sheet="Year 2025", sheet_row=2)
    demo.check_manifest_coordinates([good], rows, "xlsx")
    with pytest.raises(ValueError, match="SHEET_COORDINATES"):
        demo.check_manifest_coordinates([good | {"sheet_row": "3"}], rows, "xlsx")
    for wrong in ({"Year 2024": 3, "Year 2025": 3}, {"Year 2025": 2, "Year 2024": 3}):
        with pytest.raises(ValueError, match="SHEETS_DIFFER"):
            demo.locator(rows, "xlsx", wrong, 2)


@pytest.mark.parametrize(
    "authorized, name", [(False, "dataxai_completion_v5"), (True, "dataxai"), (True, "x")]
)
def test_unsafe_requests_stop_before_the_database_guard(monkeypatch, authorized, name):
    def guard(args):
        pytest.fail("The database guard was reached.")

    monkeypatch.setattr(demo, "_database_guard", guard)
    args = SimpleNamespace(authorize_writes=authorized, expected_db=name)
    with pytest.raises(ValueError):
        demo.run(args, {})


def test_missing_great_expectations_stops_before_any_input_is_read(monkeypatch, tmp_path):
    monkeypatch.setattr(demo, "_database_guard", lambda args: None)
    monkeypatch.setattr(demo.dataset, "gx_unavailable", lambda: "GX_VERSION_MISMATCH")
    args = SimpleNamespace(
        authorize_writes=True, expected_db="dataxai_completion_v5", file=tmp_path / "absent"
    )
    with pytest.raises(ValueError, match="^GX_VERSION_MISMATCH$"):
        demo.run(args, {})


def test_reports_inside_the_repository_are_refused(settings):
    argv = [
        "--file",
        "f.csv",
        "--manifest",
        "m.csv",
        "--summary",
        "s.json",
        "--ingestion-id",
        "00000000-0000-0000-0000-000000000001",
        "--expected-db",
        "dataxai_completion_v5",
        "--expected-host",
        "127.0.0.1",
        "--expected-port",
        "5432",
        "--report",
        str(settings.BASE_DIR / "report.json"),
    ]
    with pytest.raises(ValueError, match="REPORT_INSIDE_REPOSITORY"):
        demo.main(argv)
    assert not (settings.BASE_DIR / "report.json").exists()


def test_failure_reasons_never_carry_values():
    assert demo.verification.failure_reason(ValueError("SHEETS_DIFFER")) == "SHEETS_DIFFER"
    assert demo.verification.failure_reason(ValueError("value private-probe")) == ""
    assert demo.verification.failure_reason(KeyError("private-probe")) == ""
