"""Gate 5.5: the owner-run UCI validation check, without a database."""

import sys
from types import SimpleNamespace
from uuid import uuid4

import pytest
from scripts import verify_validation_uci as check

from validation.policy import Totals


def recorded(list_version=2, **changes):
    summary = Totals().summary()
    summary["rows"] = check.ROWS
    summary["dataset_checks"] = [
        {"check_code": "DS01", "subject": "", "status": "PASSED", "measured_value": 1.0}
    ]
    summary["checks"]["SIGN_CONFLICT_UNEXPLAINED"]["flagged"] = check.SIGN_CONFLICTS
    classes = summary["classifications"]
    classes["EXCLUDED_UNIDENTIFIED_CUSTOMER"]["excluded"] = check.UNIDENTIFIED_CUSTOMERS
    classes["EXCLUDED_NON_PRODUCT"]["excluded"] = check.NON_PRODUCT[list_version]
    for path, value in changes.items():
        *parents, leaf = path.split(".")
        target = summary
        for name in parents:
            target = target[name]
        target[leaf] = value
    return summary


@pytest.mark.parametrize("version", [1, 2])
def test_the_recorded_uci_figures_are_what_is_compared(version):
    assert check.figures(recorded(version)) == check.expected_figures(version)
    assert check.expected_figures(1)["non_product"] == 6_000
    assert check.expected_figures(2)["non_product"] == 6_014


@pytest.mark.parametrize(
    "change",
    [
        {"checks.SIGN_CONFLICT_UNEXPLAINED.flagged": 3_457},
        {"checks.INVOICE_NUMBER_REQUIRED.flagged": 1},
        {"classifications.EXCLUDED_UNIDENTIFIED_CUSTOMER.excluded": 243_008},
        {"classifications.EXCLUDED_NON_PRODUCT.excluded": 6_000},
        {"holds.HELD_TIMEZONE_UNKNOWN": 1},
        {"rows": 1_067_370},
    ],
)
def test_any_differing_figure_is_a_mismatch(change):
    assert check.figures(recorded(2, **change)) != check.expected_figures(2)


def test_unaccepted_figures_are_reported_without_cell_values():
    shown = check.reported_only(recorded(2, **{"checks.UNIT_PRICE_NEGATIVE.flagged": 5}))
    assert shown["unit_price_negative"] == 5
    assert set(shown["duplicates"]) == {
        "passed",
        "candidates",
        "confirmed",
        "not_confirmed",
        "first_rows",
    }
    assert "reading_notices" not in shown["duplicates"]
    assert shown["dataset_checks"][0]["status"] == "PASSED"


ONE, TWO = str(uuid4()), str(uuid4())


@pytest.mark.parametrize(
    "before, after, run_id, version, expect, met, unchanged",
    [
        ({}, {ONE: (1, "a")}, ONE, 1, "new", True, True),
        ({ONE: (1, "a")}, {ONE: (1, "a"), TWO: (2, "b")}, TWO, 2, "new", True, True),
        (
            {ONE: (1, "a"), TWO: (2, "b")},
            {ONE: (1, "a"), TWO: (2, "b")},
            TWO,
            2,
            "reuse",
            True,
            True,
        ),
        # Expected a reuse, got a second list v2 run.
        ({TWO: (2, "b")}, {TWO: (2, "b"), ONE: (2, "c")}, ONE, 2, "reuse", False, True),
        # Expected a new run, but list v1 already had one.
        ({ONE: (1, "a")}, {ONE: (1, "a")}, ONE, 1, "new", False, True),
        # The first run's digest changed.
        ({ONE: (1, "a")}, {ONE: (1, "z"), TWO: (2, "b")}, TWO, 2, "new", True, False),
    ],
)
def test_t15a_outcomes(before, after, run_id, version, expect, met, unchanged):
    assert check.run_outcome(before, after, run_id, version, expect) == {
        "expectation_met": met,
        "earlier_runs_unchanged": unchanged,
    }


@pytest.mark.parametrize(
    "authorized, name", [(False, "dataxai_completion_v5"), (True, "dataxai"), (True, "x")]
)
def test_unsafe_requests_stop_before_the_database_guard(monkeypatch, authorized, name):
    def guard(args):
        pytest.fail("The database guard was reached.")

    monkeypatch.setattr(check, "_database_guard", guard)
    with pytest.raises(ValueError):
        check.run(SimpleNamespace(authorize_writes=authorized, expected_db=name), {})


def test_missing_great_expectations_stops_before_the_ingestion_is_read(monkeypatch):
    monkeypatch.setattr(check, "_database_guard", lambda args: None)
    monkeypatch.setattr(check.dataset, "gx_unavailable", lambda: "GX_UNAVAILABLE")

    def unexpected(ingestion_id):
        pytest.fail("The ingestion was read.")

    monkeypatch.setattr(check, "require_fresh_uci", unexpected)
    args = SimpleNamespace(authorize_writes=True, expected_db="dataxai_completion_v5")
    with pytest.raises(ValueError, match="^GX_UNAVAILABLE$"):
        check.run(args, {})


def test_reports_inside_the_repository_are_refused(settings):
    argv = [
        "--ingestion-id",
        str(uuid4()),
        "--list-version",
        "2",
        "--expect",
        "new",
        "--expected-db",
        "dataxai_completion_v5",
        "--expected-host",
        "127.0.0.1",
        "--expected-port",
        "5432",
        "--report",
        str(settings.BASE_DIR / "uci-check.json"),
    ]
    with pytest.raises(ValueError, match="REPORT_INSIDE_REPOSITORY"):
        check.main(argv)
    assert not (settings.BASE_DIR / "uci-check.json").exists()


def test_the_gx_child_is_measured_in_its_isolated_process():
    pytest.importorskip("great_expectations")
    measured = check.gx_child_peak()
    assert measured["decisions"] == 11
    if sys.platform == "win32":
        assert measured["status"] == "MEASURED" and measured["peak_working_set_bytes"] > 0
    else:
        assert measured["status"] == "UNSUPPORTED_PLATFORM"


@pytest.mark.parametrize("unsafe", ["authorize_writes", "trace", "measure_gx_child"])
def test_replay_refuses_mixed_modes_before_connecting(monkeypatch, unsafe):
    args = SimpleNamespace(authorize_writes=False, trace=False, measure_gx_child=False)
    setattr(args, unsafe, True)
    monkeypatch.setattr(check, "_database_guard", lambda args: pytest.fail("Unexpected query"))
    with pytest.raises(ValueError, match="^R07_MODE_INVALID$"):
        check.replay(args, {})
