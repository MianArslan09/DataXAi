"""Volume 4.9 Gate 4: the owner-run demo ingestion script, without a database.

Covers test 11 of docs/etl-row-conversion-outcomes.md (manifest-to-staged-row
mapping per layout and the row-by-row comparison) plus the script's safety
checks and its date profile matching the source-profile register.
"""

from types import SimpleNamespace

import pytest
from scripts import run_presentation_ingestion as runner

from etl.tests.test_source_profile_characterization import documented_profiles


def line(code, data_row=0, sheet="", sheet_row=""):
    return {"code": code, "data_row": str(data_row), "sheet": sheet, "sheet_row": str(sheet_row)}


def test_profile_matches_the_register():
    assert runner.PROFILE == documented_profiles()["pk-presentation"]


def test_csv_rows_map_to_batch_and_position():
    assert runner.staged_location(line("X", 0), "csv", {}, 50_000) == (0, 0)
    assert runner.staged_location(line("X", 49_999), "csv", {}, 50_000) == (0, 49_999)
    assert runner.staged_location(line("X", 50_000), "csv", {}, 50_000) == (1, 0)


def test_xlsx_rows_map_across_the_sheet_transition():
    sheets = {"Year 2024": 3, "Year 2025": 2}  # batch size 2: sheet 1 -> batches 0, 1
    first = runner.staged_location(line("X", sheet="Year 2024", sheet_row=2), "xlsx", sheets, 2)
    last = runner.staged_location(line("X", sheet="Year 2024", sheet_row=4), "xlsx", sheets, 2)
    second = runner.staged_location(line("X", sheet="Year 2025", sheet_row=2), "xlsx", sheets, 2)
    assert (first, last, second) == ((0, 0), (1, 0), (2, 0))
    with pytest.raises(ValueError):
        runner.staged_location(line("X", sheet="Year 2025", sheet_row=4), "xlsx", sheets, 2)
    with pytest.raises(ValueError):
        runner.staged_location(line("X", sheet="Other", sheet_row=2), "xlsx", sheets, 2)


def test_expected_outcomes_follow_the_answer_key():
    lines = [
        line("PRICE_UNPARSEABLE", 1),
        line("QTY_FRACTIONAL", 2),
        line("DATE_ONLY", 3),
        line("PRICE_OUTLIER", 4),  # accepted unchanged: not an interpretation problem
        line("NON_PRODUCT", 5),
    ]
    assert runner.expected_outcomes(lines, "csv", {}, 50_000) == {
        (0, 1): ("UNRESOLVED", None, (("unit_price", "PRICE_UNPARSEABLE"),)),
        (0, 2): ("UNRESOLVED", None, (("quantity", "QUANTITY_FRACTIONAL"),)),
        (0, 3): ("UNRESOLVED", "DATE_ONLY", ()),
    }


def _saved(outcomes):
    return [(key, value) for key, value in outcomes.items()]


def test_comparison_passes_only_on_an_exact_match():
    expected = {(0, 1): ("UNRESOLVED", None, (("unit_price", "PRICE_UNPARSEABLE"),))}
    saved = {(0, 0): runner.CLEAN, (0, 1): expected[(0, 1)], (0, 2): runner.CLEAN}
    result = runner.compare(expected, _saved(saved), {0: 3})
    assert result["passed"] and result["totals"] == {"rows": 3, "SAFE": 2, "UNRESOLVED": 1}


def test_missing_extra_and_misplaced_issues_fail_even_when_totals_match():
    bad = ("UNRESOLVED", None, (("unit_price", "PRICE_UNPARSEABLE"),))
    expected = {(0, 1): bad, (0, 3): bad, (0, 5): bad}
    saved = {key: runner.CLEAN for key in [(0, p) for p in range(6)]}
    saved[(0, 0)] = bad  # extra: on a row the answer key says is clean
    saved[(0, 3)] = ("UNRESOLVED", None, (("quantity", "QUANTITY_UNPARSEABLE"),))  # misplaced field
    saved[(0, 5)] = bad
    # (0, 1) is missing its issue. Totals still match: 3 unresolved, 3 safe.
    result = runner.compare(expected, _saved(saved), {0: 6})
    assert result["totals"] == {"rows": 6, "SAFE": 3, "UNRESOLVED": 3}
    assert not result["passed"]
    assert result["mismatch_counts"] == {
        "extra issue": 1,
        "missing issue": 1,
        "misplaced or wrong issue": 1,
    }


def test_rows_without_exactly_one_saved_outcome_fail():
    saved = [((0, 0), runner.CLEAN), ((0, 0), runner.CLEAN), ((0, 9), runner.CLEAN)]
    result = runner.compare({}, saved, {0: 2})
    assert result["mismatch_counts"] == {
        "more than one saved outcome": 1,
        "saved outcome for a row that was not staged": 1,
        "no saved outcome": 1,
    }


def test_saved_evidence_is_reduced_to_codes_only():
    evidence = {
        "schema": "interpretation-outcome-v2",
        "timezone_status": "UTC_NORMALIZED",
        "timezone_origin": "source_profile",
        "issue_code": None,
        "conversion_issues": [{"field": "unit_price", "code": "PRICE_UNPARSEABLE"}],
    }
    assert runner.saved_outcome("UNRESOLVED", evidence) == (
        "UNRESOLVED",
        None,
        (("unit_price", "PRICE_UNPARSEABLE"),),
    )


@pytest.mark.parametrize(
    "authorized,name", [(False, "dataxai_completion_review"), (True, "dataxai")]
)
def test_unsafe_requests_stop_before_the_database_guard(monkeypatch, authorized, name):
    def unexpected(*args):
        pytest.fail("Unsafe request reached the database guard")

    monkeypatch.setattr(runner, "_database_guard", unexpected)
    with pytest.raises(ValueError):
        runner.run(SimpleNamespace(authorize_writes=authorized, expected_db=name), {})


def test_reports_inside_the_repository_are_refused(tmp_path):
    inside = runner.settings.BASE_DIR / "never-written.json"
    argv = ["--file", "f.csv", "--manifest", "m.csv", "--summary", "s.json"]
    argv += ["--ingestion-id", "00000000-0000-0000-0000-000000000001"]
    argv += ["--execution-key", "00000000-0000-0000-0000-000000000002"]
    argv += ["--expected-db", "dataxai_completion_x", "--expected-host", "h"]
    argv += ["--expected-port", "1", "--report", str(inside), "--authorize-writes"]
    with pytest.raises(ValueError, match="REPORT_INSIDE_REPOSITORY"):
        runner.main(argv)
    assert not inside.exists()


def test_failure_reasons_never_carry_values():
    from etl.exceptions import AttemptRegistrationError, TypeConversionError

    assert runner._reason(ValueError("UNSAFE_TARGET")) == "UNSAFE_TARGET"
    assert runner._reason(ValueError("invalid literal for int(): 'PKC-000123'")) == ""
    assert runner._reason(AttemptRegistrationError("Not activated.")) == "Not activated."
    error = TypeConversionError(
        source_name="s", batch_number=0, column="c", row_index=0, bad_value="secret", reason="r"
    )
    assert runner._reason(error) == ""


# --- Codex Gate 4 review: N2 strict evidence, N1 staged layout, B2 inputs before writes --


VALID = {
    "schema": "interpretation-outcome-v2",
    "timezone_status": "UTC_NORMALIZED",
    "timezone_origin": "source_profile",
    "issue_code": None,
    "conversion_issues": [{"field": "unit_price", "code": "PRICE_UNPARSEABLE"}],
}


@pytest.mark.parametrize(
    "evidence",
    [
        None,
        "text",
        {k: v for k, v in VALID.items() if k != "issue_code"},
        {**VALID, "conversion_issues": ["unit_price"]},
        {
            **VALID,
            "conversion_issues": [
                {"field": "unit_price", "code": "PRICE_UNPARSEABLE", "raw": "Rs. 5"}
            ],
        },
        {**VALID, "conversion_issues": [{"field": "quantity", "code": "PRICE_UNPARSEABLE"}]},
        {**VALID, "schema": "date-outcome-v1"},
    ],
    ids=["none", "text", "missing-key", "non-dict-item", "raw-value", "wrong-field", "v1-schema"],
)
def test_malformed_saved_evidence_can_never_match(evidence):
    marked = runner.saved_outcome("UNRESOLVED", evidence)
    assert marked[1] == "<invalid evidence>"
    expected = {(0, 0): ("UNRESOLVED", None, (("unit_price", "PRICE_UNPARSEABLE"),))}
    result = runner.compare(expected, [((0, 0), marked)], {0: 1})
    assert not result["passed"]


def test_an_outcome_disagreeing_with_its_evidence_is_invalid():
    assert runner.saved_outcome("SAFE", VALID)[1] == "<invalid evidence>"


def test_expected_layout_per_file_type():
    assert runner.expected_layout("csv", "f.csv", 5, {}, 2) == [
        (0, "csv:f.csv", 2),
        (1, "csv:f.csv", 2),
        (2, "csv:f.csv", 1),
    ]
    sheets = {"Year 2024": 3, "Year 2025": 2}
    assert runner.expected_layout("xlsx", "f.xlsx", 5, sheets, 2) == [
        (0, "xlsx:f.xlsx:Year 2024", 2),
        (1, "xlsx:f.xlsx:Year 2024", 1),  # a sheet ends its last batch early
        (2, "xlsx:f.xlsx:Year 2025", 2),
    ]


def _inputs(tmp_path):
    data = tmp_path / "d.csv"
    data.write_text("a\n1\n", encoding="utf-8")
    manifest = tmp_path / "d_manifest.csv"
    manifest.write_text("code\n", encoding="utf-8")
    summary = {"files": {data.name: runner.sha256(data), manifest.name: runner.sha256(manifest)}}
    return data, manifest, summary


def test_inputs_are_checked_against_the_summary(tmp_path):
    data, manifest, summary = _inputs(tmp_path)
    runner.verify_inputs(data, manifest, summary)
    data.write_text("a\n2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="INPUT_DIGEST_MISMATCH"):
        runner.verify_inputs(data, manifest, summary)
    data, manifest, summary = _inputs(tmp_path)
    manifest.write_text("code\nX\n", encoding="utf-8")
    with pytest.raises(ValueError, match="MANIFEST_DIGEST_MISMATCH"):
        runner.verify_inputs(data, manifest, summary)


def test_an_altered_file_is_refused_before_any_write(monkeypatch, settings, tmp_path):
    import json
    from datetime import datetime, timezone

    data, manifest, summary = _inputs(tmp_path)
    summary.update(counts={"file_rows": 1}, sheets={})
    summary_path = tmp_path / "d_summary.json"
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    data.write_text("a\n9\n", encoding="utf-8")  # altered after the summary was sealed

    class NoWrites:
        @staticmethod
        def filter(**kw):
            pytest.fail("the database was queried before the input check")

        create = filter

    settings.ETL_SNAPSHOT_ROOT = str(tmp_path)
    monkeypatch.setattr(runner, "_database_guard", lambda args: None)
    monkeypatch.setattr(
        runner, "activation_time", lambda version: datetime(2026, 12, 2, tzinfo=timezone.utc)
    )
    monkeypatch.setattr(runner, "StagingIngestion", SimpleNamespace(objects=NoWrites))
    args = SimpleNamespace(
        authorize_writes=True,
        expected_db="dataxai_completion_test",
        file=data,
        manifest=manifest,
        summary=summary_path,
    )
    with pytest.raises(ValueError, match="INPUT_DIGEST_MISMATCH"):
        runner.run(args, {})
