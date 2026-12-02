"""Volume 4.9 Gate 1: the JUnit skip-policy checker. Database-free; reports are synthetic."""

import io
import subprocess
import sys
from pathlib import Path

import pytest
from scripts import check_test_report as checker

REPO_ROOT = Path(__file__).resolve().parents[3]
LINUX_LIST = REPO_ROOT / "ci" / "allowed_skips_linux.txt"
WINDOWS_LIST = REPO_ROOT / "ci" / "allowed_skips_windows.txt"

MODULE = "apps.etl.tests.test_serialization"
GATE3_REASON = "Set DATAXAI_GATE3_BASELINE to the preserved Gate 3 checkout"
SKIPPED_GATE3 = (
    f'<skipped type="pytest.skip" message="{GATE3_REASON}">'
    f"apps/etl/tests/test_serialization.py:42: {GATE3_REASON}</skipped>"
)
ALLOWED_GATE3 = (
    "apps/etl/tests/test_serialization.py::test_frozen_token_acceptance_and_error_contract"
    f"[gate3_codec-reordered] | {GATE3_REASON}"
)
GATE3_NAME = "test_frozen_token_acceptance_and_error_contract[gate3_codec-reordered]"


def _case(name, child="", classname=MODULE):
    return f'<testcase classname="{classname}" name="{name}" time="0.010">{child}</testcase>'


def _report(tmp_path, *cases, root="testsuites"):
    body = "".join(cases)
    if root == "testsuites":
        body = f'<testsuite name="pytest">{body}</testsuite>'
    path = tmp_path / "junit.xml"
    path.write_text(
        f'<?xml version="1.0" encoding="utf-8"?><{root}>{body}</{root}>', encoding="utf-8"
    )
    return path


def _allowed(tmp_path, *lines):
    path = tmp_path / "allowed.txt"
    path.write_text("\n".join(["# approved skips", "", *lines]) + "\n", encoding="utf-8")
    return path


def _run(report, allowed):
    out = io.StringIO()
    code = checker.main([str(report), "--allowed-skips", str(allowed)], out=out)
    return code, out.getvalue()


@pytest.mark.parametrize(
    ("node_id", "expected"),
    [
        (
            "apps/etl/tests/test_serialization.py::test_frozen_token_acceptance_and_error_contract"
            "[gate3_codec-reordered]",
            (MODULE, GATE3_NAME),
        ),
        (
            "apps/etl/tests/test_serialization.py::TestGate3PersistedCompatibility"
            "::test_read_and_replay[old-write]",
            (f"{MODULE}.TestGate3PersistedCompatibility", "test_read_and_replay[old-write]"),
        ),
        ("pkg/test_x.py::test_y[a/b::c.py]", ("pkg.test_x", "test_y[a/b::c.py]")),
        ("test_top.py::test_plain", ("test_top", "test_plain")),
    ],
)
def test_junit_key_mirrors_pytest_name_mangling(node_id, expected):
    assert checker.junit_key(node_id) == expected


def test_clean_report_passes(tmp_path):
    code, output = _run(_report(tmp_path, _case("test_a"), _case("test_b")), _allowed(tmp_path))
    assert code == 0
    assert "2 tests; passed 2, failed 0, errors 0, skipped 0" in output
    assert "RESULT: PASS" in output


def test_allowed_skip_with_expected_reason_passes_and_is_listed(tmp_path):
    report = _report(tmp_path, _case("test_a"), _case(GATE3_NAME, SKIPPED_GATE3))
    code, output = _run(report, _allowed(tmp_path, ALLOWED_GATE3))
    assert code == 0
    assert "skipped 1 (1 on the allow list)" in output
    assert f"[allowed] {MODULE}::{GATE3_NAME}: {GATE3_REASON}" in output
    assert "RESULT: PASS" in output


def test_unexpected_skip_fails_and_shows_its_reason(tmp_path):
    skipped = '<skipped type="pytest.skip" message="PostgreSQL unavailable">x</skipped>'
    code, output = _run(_report(tmp_path, _case("test_db", skipped)), _allowed(tmp_path))
    assert code == 1
    assert f"UNEXPECTED SKIP: {MODULE}::test_db (reason: PostgreSQL unavailable)" in output
    assert "[NOT ALLOWED]" in output
    assert "RESULT: FAIL (1 problem(s))" in output


@pytest.mark.parametrize(
    "message",
    [
        "PostgreSQL unavailable",
        # Mentions the approved variable but gives a different cause.
        "DATAXAI_GATE3_BASELINE points to an incompatible checkout",
        f"{GATE3_REASON} (extra detail)",
    ],
)
def test_allowed_test_skipping_for_another_reason_fails(tmp_path, message):
    skipped = f'<skipped type="pytest.skip" message="{message}">x</skipped>'
    report = _report(tmp_path, _case(GATE3_NAME, skipped))
    code, output = _run(report, _allowed(tmp_path, ALLOWED_GATE3))
    assert code == 1
    assert "WRONG SKIP REASON" in output
    assert repr(message) in output


def test_skip_reason_comparison_ignores_whitespace_runs(tmp_path):
    message = GATE3_REASON.replace(" ", "  ")
    skipped = f'<skipped type="pytest.skip" message="{message}">x</skipped>'
    report = _report(tmp_path, _case(GATE3_NAME, skipped))
    assert _run(report, _allowed(tmp_path, ALLOWED_GATE3))[0] == 0


@pytest.mark.parametrize("listed_reason", [GATE3_REASON, f"xfail: {GATE3_REASON}"])
def test_listed_xfail_fails_whatever_its_reason(tmp_path, listed_reason):
    """An xfail is rejected by its type, not by its message text."""
    entry = ALLOWED_GATE3.replace(f"| {GATE3_REASON}", f"| {listed_reason}")
    xfail = f'<skipped type="pytest.xfail" message="{GATE3_REASON}" />'
    code, output = _run(_report(tmp_path, _case(GATE3_NAME, xfail)), _allowed(tmp_path, entry))
    assert code == 1
    assert "XFAIL NOT ALLOWED" in output
    assert f"xfail: {GATE3_REASON}" in output
    assert "(0 on the allow list)" in output


def test_allow_list_entry_missing_from_report_fails(tmp_path):
    code, output = _run(_report(tmp_path, _case("test_a")), _allowed(tmp_path, ALLOWED_GATE3))
    assert code == 1
    assert "STALE ALLOW-LIST ENTRY (line 3)" in output


def test_allowed_test_that_ran_is_reported_as_a_note(tmp_path):
    code, output = _run(_report(tmp_path, _case(GATE3_NAME)), _allowed(tmp_path, ALLOWED_GATE3))
    assert code == 0
    assert "Note: Allowed skip ran instead (passed)" in output


@pytest.mark.parametrize(
    ("child", "label"),
    [
        ('<failure message="assert 1 == 2">trace</failure>', "FAILED"),
        ('<error message="fixture setup failed">trace</error>', "ERROR"),
    ],
)
def test_failures_and_errors_fail_the_check(tmp_path, child, label):
    code, output = _run(_report(tmp_path, _case("test_bad", child)), _allowed(tmp_path))
    assert code == 1
    assert f"{label}: {MODULE}::test_bad" in output


def test_xfail_needs_the_allow_list_like_any_skip(tmp_path):
    xfail = '<skipped type="pytest.xfail" message="known defect" />'
    code, output = _run(_report(tmp_path, _case("test_x", xfail)), _allowed(tmp_path))
    assert code == 1
    assert "UNEXPECTED SKIP" in output
    assert "xfail: known defect" in output


def test_single_testsuite_root_is_accepted(tmp_path):
    report = _report(tmp_path, _case("test_a"), root="testsuite")
    assert _run(report, _allowed(tmp_path))[0] == 0


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("<testsuites><testsuite>", "not well-formed XML"),
        ('<?xml version="1.0"?><testsuites><testsuite/></testsuites>', "no test cases"),
        ('<?xml version="1.0"?><results/>', "unexpected root element <results>"),
        (
            '<?xml version="1.0"?><testsuites><testsuite><testcase/></testsuite></testsuites>',
            "without a name",
        ),
    ],
)
def test_unreadable_reports_exit_with_code_2(tmp_path, content, message):
    report = tmp_path / "junit.xml"
    report.write_text(content, encoding="utf-8")
    code, output = _run(report, _allowed(tmp_path))
    assert code == 2
    assert message in output


def test_missing_report_exits_with_code_2(tmp_path):
    code, output = _run(tmp_path / "absent.xml", _allowed(tmp_path))
    assert code == 2
    assert "cannot read JUnit report" in output


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("apps/x/test_a.py::test_b", "expected '<pytest node id> | <exact reason>'"),
        ("apps/x/test_a.py::test_b | ", "expected '<pytest node id> | <exact reason>'"),
        ("test_b | some reason", "is not a pytest node id"),
        ("apps/x/test_a::test_b | some reason", "is not a pytest node id"),
    ],
)
def test_malformed_allow_list_exits_with_code_2(tmp_path, line, message):
    code, output = _run(_report(tmp_path, _case("test_a")), _allowed(tmp_path, line))
    assert code == 2
    assert message in output


def test_duplicate_allow_list_entry_exits_with_code_2(tmp_path):
    allowed = _allowed(tmp_path, ALLOWED_GATE3, ALLOWED_GATE3)
    code, output = _run(_report(tmp_path, _case("test_a")), allowed)
    assert code == 2
    assert "duplicate entry" in output


def test_missing_allow_list_exits_with_code_2(tmp_path):
    code, output = _run(_report(tmp_path, _case("test_a")), tmp_path / "absent.txt")
    assert code == 2
    assert "cannot read allow list" in output


def test_reads_a_real_pytest_junit_report(tmp_path):
    """Run pytest on a synthetic module so node ids and JUnit names come from pytest itself."""
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / "test_sample.py").write_text(
        "import pytest\n\n\n"
        "def test_passes():\n    pass\n\n\n"
        '@pytest.mark.skip(reason="sample reason for an allowed skip")\n'
        "def test_allowed_skip():\n    pass\n\n\n"
        "class TestGroup:\n"
        '    @pytest.mark.parametrize("value", ["x", "y"])\n'
        "    def test_param(self, value):\n"
        '        pytest.skip(f"parameter {value} skipped")\n',
        encoding="utf-8",
    )
    report = tmp_path / "junit.xml"
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-c",
            str(tmp_path / "pytest.ini"),
            "-p",
            "no:django",
            "-p",
            "no:cacheprovider",
            "-q",
            f"--junitxml={report}",
            str(tmp_path / "test_sample.py"),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    entries = [
        "test_sample.py::test_allowed_skip | sample reason for an allowed skip",
        "test_sample.py::TestGroup::test_param[x] | parameter x skipped",
        "test_sample.py::TestGroup::test_param[y] | parameter y skipped",
    ]
    code, output = _run(report, _allowed(tmp_path, *entries))
    assert code == 0, output
    assert "4 tests; passed 1, failed 0, errors 0, skipped 3 (3 on the allow list)" in output

    code, output = _run(report, _allowed(tmp_path, *entries[:2]))
    assert code == 1
    assert "UNEXPECTED SKIP: test_sample.TestGroup::test_param[y]" in output


@pytest.mark.parametrize("path", [LINUX_LIST, WINDOWS_LIST], ids=["linux", "windows"])
def test_approved_allow_lists_name_existing_tests(path):
    entries = checker.read_allowed_skips(path)
    assert len(entries) == 43
    for entry in entries.values():
        file_part, *names = entry.node_id.split("[", 1)[0].split("::")
        source = (REPO_ROOT / file_part).read_text(encoding="utf-8")
        for class_name in names[:-1]:
            assert f"class {class_name}" in source, entry.node_id
        assert f"def {names[-1]}(" in source, entry.node_id


def test_platform_allow_lists_differ_only_by_platform_specific_tests():
    linux = {entry.node_id for entry in checker.read_allowed_skips(LINUX_LIST).values()}
    windows = {entry.node_id for entry in checker.read_allowed_skips(WINDOWS_LIST).values()}
    assert linux - windows == {
        "apps/etl/tests/test_snapshot_failures.py"
        "::test_windows_handle_conversion_failure_survives_unlink_failure"
    }
    assert windows - linux == {
        "apps/etl/tests/test_source_snapshots.py::test_directory_sync_failure_leaves_verified_retry"
    }
