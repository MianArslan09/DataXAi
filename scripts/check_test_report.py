"""Check a pytest JUnit XML report against the approved list of skipped tests.

Volume 4.9 Gate 1. CI runs this after pytest so that a required test cannot be
skipped silently. Every skipped test must appear on the allow list together with
the reason it is allowed to give, and every allow-list entry must still exist.

Usage (from the repository root)::

    python scripts/check_test_report.py REPORT.xml --allowed-skips ci/allowed_skips_linux.txt

Allow-list format: one entry per line, ``<pytest node id> | <exact skip reason>``.
Blank lines and lines starting with ``#`` are ignored. The skip message pytest
recorded must equal the listed reason; runs of whitespace are treated as one space.
An expected failure (xfail) never satisfies an entry.

Exit codes:
    0  the report satisfies the policy;
    1  policy violation: failures, errors, unexpected skips, wrong skip reasons
       or allow-list entries that are no longer in the report;
    2  the report or the allow list cannot be read.
"""

from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import TextIO

PASSED = "passed"
FAILED = "failed"
ERROR = "error"
SKIPPED = "skipped"


class ReportError(Exception):
    """The report or the allow list cannot be read or is malformed."""


@dataclass(frozen=True)
class AllowedSkip:
    node_id: str
    reason: str
    line: int


@dataclass(frozen=True)
class CaseResult:
    classname: str
    name: str
    outcome: str
    message: str = ""
    xfail: bool = False

    @property
    def shown_message(self) -> str:
        return f"xfail: {self.message}" if self.xfail else self.message

    @property
    def key(self) -> tuple[str, str]:
        return self.classname, self.name

    @property
    def label(self) -> str:
        return f"{self.classname}::{self.name}" if self.classname else self.name


@dataclass
class Evaluation:
    counts: Counter = field(default_factory=Counter)
    skips: list[tuple[CaseResult, AllowedSkip | None]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.problems


def junit_key(node_id: str) -> tuple[str, str]:
    """Return the JUnit (classname, name) pytest records for a node id.

    This mirrors ``mangle_test_address`` in ``_pytest/junitxml.py``: the file path
    becomes a dotted name without ``.py`` and parameters stay on the final name.
    """
    path, bracket, params = node_id.partition("[")
    names = path.split("::")
    names[0] = re.sub(r"\.py$", "", names[0].replace("/", "."))
    names[-1] += bracket + params
    return ".".join(names[:-1]), names[-1]


def normalize_reason(text: str) -> str:
    return " ".join(text.split())


def read_allowed_skips(path: Path) -> dict[tuple[str, str], AllowedSkip]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ReportError(f"cannot read allow list {path}: {exc.strerror or exc}") from None
    entries: dict[tuple[str, str], AllowedSkip] = {}
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        node_id, separator, reason = (part.strip() for part in line.partition(" | "))
        if not separator or not node_id or not reason:
            raise ReportError(f"{path}:{number}: expected '<pytest node id> | <exact reason>'")
        if "::" not in node_id or not node_id.split("::", 1)[0].endswith(".py"):
            raise ReportError(f"{path}:{number}: {node_id!r} is not a pytest node id")
        key = junit_key(node_id)
        if key in entries:
            raise ReportError(f"{path}:{number}: duplicate entry for {node_id}")
        entries[key] = AllowedSkip(node_id=node_id, reason=normalize_reason(reason), line=number)
    return entries


def read_report(path: Path) -> list[CaseResult]:
    try:
        root = ET.parse(path).getroot()
    except OSError as exc:
        raise ReportError(f"cannot read JUnit report {path}: {exc.strerror or exc}") from None
    except ET.ParseError as exc:
        raise ReportError(f"JUnit report {path} is not well-formed XML: {exc}") from None
    if root.tag not in {"testsuites", "testsuite"}:
        raise ReportError(f"JUnit report {path} has unexpected root element <{root.tag}>")
    cases = []
    for element in root.iter("testcase"):
        name = element.get("name", "")
        if not name:
            raise ReportError(f"JUnit report {path} contains a test case without a name")
        xfail = False
        error = element.find("error")
        failure = element.find("failure")
        skipped = element.find("skipped")
        if error is not None:
            outcome, message = ERROR, error.get("message", "")
        elif failure is not None:
            outcome, message = FAILED, failure.get("message", "")
        elif skipped is not None:
            outcome, message = SKIPPED, skipped.get("message", "")
            xfail = skipped.get("type") == "pytest.xfail"
        else:
            outcome, message = PASSED, ""
        cases.append(CaseResult(element.get("classname", ""), name, outcome, message, xfail))
    if not cases:
        raise ReportError(f"JUnit report {path} contains no test cases")
    return cases


def evaluate(cases: list[CaseResult], allowed: dict[tuple[str, str], AllowedSkip]) -> Evaluation:
    result = Evaluation(counts=Counter(case.outcome for case in cases))
    present = set()
    for case in cases:
        present.add(case.key)
        if case.outcome in {FAILED, ERROR}:
            result.problems.append(f"{case.outcome.upper()}: {case.label}")
            continue
        entry = allowed.get(case.key)
        if case.outcome == SKIPPED:
            result.skips.append((case, entry))
            if entry is None:
                result.problems.append(
                    f"UNEXPECTED SKIP: {case.label} (reason: {case.shown_message or 'none'})"
                )
            elif case.xfail:
                result.problems.append(
                    f"XFAIL NOT ALLOWED: {entry.node_id} (allow-list line {entry.line}) "
                    f"recorded an expected failure, not a skip: {case.shown_message!r}"
                )
            elif normalize_reason(case.message) != entry.reason:
                result.problems.append(
                    f"WRONG SKIP REASON: {entry.node_id} (allow-list line {entry.line}) "
                    f"expected {entry.reason!r}, recorded {case.message!r}"
                )
        elif entry is not None:
            result.notes.append(f"Allowed skip ran instead ({case.outcome}): {entry.node_id}")
    for key, entry in allowed.items():
        if key not in present:
            result.problems.append(
                f"STALE ALLOW-LIST ENTRY (line {entry.line}): {entry.node_id} is not in the report"
            )
    return result


def render(result: Evaluation, out: TextIO) -> None:
    counts = result.counts
    total = sum(counts.values())
    allowed = sum(1 for case, entry in result.skips if entry is not None and not case.xfail)
    print(
        f"JUnit report: {total} tests; passed {counts[PASSED]}, failed {counts[FAILED]}, "
        f"errors {counts[ERROR]}, skipped {counts[SKIPPED]} ({allowed} on the allow list)",
        file=out,
    )
    if result.skips:
        print("Skipped tests and recorded reasons:", file=out)
        for case, entry in result.skips:
            status = "allowed" if entry is not None and not case.xfail else "NOT ALLOWED"
            reason = case.shown_message or "no reason recorded"
            print(f"  [{status}] {case.label}: {reason}", file=out)
    for note in result.notes:
        print(f"Note: {note}", file=out)
    for problem in result.problems:
        print(f"PROBLEM: {problem}", file=out)
    if result.passed:
        print("RESULT: PASS", file=out)
    else:
        print(f"RESULT: FAIL ({len(result.problems)} problem(s))", file=out)


def main(argv: list[str] | None = None, *, out: TextIO | None = None) -> int:
    out = sys.stdout if out is None else out
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("report", type=Path, help="pytest JUnit XML report")
    parser.add_argument(
        "--allowed-skips", type=Path, required=True, help="approved skipped-test list"
    )
    arguments = parser.parse_args(argv)
    try:
        allowed = read_allowed_skips(arguments.allowed_skips)
        cases = read_report(arguments.report)
    except ReportError as exc:
        print(f"ERROR: {exc}", file=out)
        return 2
    result = evaluate(cases, allowed)
    render(result, out)
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
