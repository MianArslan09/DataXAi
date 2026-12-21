"""Gate 5.4. Only receipt totals and assessed counts cross the GX boundary."""

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

from .codes import ClassificationCode
from .codes import DatasetCheckCode as Code
from .codes import DatasetCheckStatus as Status
from .handoff import RowStageError
from .models import DatasetCheckResult
from .policy import CHECKS

_GX = Path(__file__).resolve().with_name("_gx.py")
_SCALE = Decimal("0.00000001")
GX_VERSION = "1.25.0"
_GX_TIMEOUT = 180
# Read the installed version only; importing GX here would defeat the isolation.
_GX_PROBE = (
    "import importlib.metadata as m, sys\n"
    "try:\n"
    "    v = m.version('great-expectations')\n"
    "except m.PackageNotFoundError:\n"
    "    sys.exit(2)\n"
    f"sys.exit(0 if v == {GX_VERSION!r} else 3)\n"
)


class GreatExpectationsFailed(RuntimeError):
    """GX gave no complete decision. Only this class name is stored, never GX output."""


class GreatExpectationsTimedOut(GreatExpectationsFailed):
    """The isolated GX process did not answer in time."""


def _private_env(directory):
    env = {
        name: os.environ[name]
        for name in ("SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "LANG")
        if name in os.environ
    }
    # Give libraries a private home, including on Windows without USERPROFILE.
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
        env[name] = directory
    return env


def gx_unavailable():
    """None when this interpreter provides the pinned GX, else a fixed reason code."""
    with TemporaryDirectory(prefix="dataxai-gx-") as directory:
        try:
            job = subprocess.run(
                [sys.executable, "-I", "-B", "-c", _GX_PROBE],
                cwd=directory,
                env=_private_env(directory),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=60,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            return "GX_UNAVAILABLE"
    return {0: None, 3: "GX_VERSION_MISMATCH"}.get(job.returncode, "GX_UNAVAILABLE")


def _run_gx(bounds):
    """Isolate GX globals, credentials and diagnostics from the application."""
    if not 4 <= len(bounds) <= 11 or any(
        type(n) is not int or n < 0 for triple in bounds for n in triple
    ):
        raise RowStageError()
    with TemporaryDirectory(prefix="dataxai-gx-") as directory:
        try:
            job = subprocess.run(
                [sys.executable, "-I", "-B", str(_GX)],
                cwd=directory,
                env=_private_env(directory),
                input=json.dumps(bounds).encode("ascii"),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=_GX_TIMEOUT,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise GreatExpectationsTimedOut() from None
    if job.returncode:
        raise GreatExpectationsFailed() from None
    try:
        decisions = json.loads(job.stdout)
    except ValueError:
        raise GreatExpectationsFailed() from None
    if (
        type(decisions) is not list
        or len(decisions) != len(bounds)
        or any(type(item) is not bool for item in decisions)
    ):
        raise GreatExpectationsFailed()
    return tuple(decisions)


@dataclass(frozen=True, slots=True)
class Rate:
    code: Code
    subject: str
    affected: int
    assessed: int
    threshold: Decimal

    def bounds(self):
        if not 0 <= self.affected <= self.assessed or not 0 <= self.threshold <= 1:
            raise RowStageError()
        # Largest passing count. Never compare rounded rates or binary floats.
        limit = Fraction(self.threshold)
        return self.affected, 0, self.assessed * limit.numerator // limit.denominator

    def result(self, passed):
        value = None
        status = Status.NOT_ASSESSED
        if self.assessed:
            status = Status.PASSED if passed else Status.WARNING
            with localcontext(Context(prec=48, rounding=ROUND_HALF_EVEN)):
                value = (Decimal(self.affected) / self.assessed).quantize(_SCALE)
        return Decision(
            self.code, self.subject, status, value, self.threshold, self.affected, self.assessed
        )


@dataclass(frozen=True, slots=True)
class Decision:
    code: Code
    subject: str
    status: Status
    value: Decimal | None
    threshold: Decimal
    numerator: int | None = None
    denominator: int | None = None

    def summary(self):
        item = {
            "check_code": self.code.value,
            "subject": self.subject,
            "status": self.status.value,
            "measured_value": None if self.value is None else float(self.value),
            "threshold": float(self.threshold),
        }
        if self.code != Code.RECONCILIATION:
            item.update(numerator=self.numerator, denominator=self.denominator)
        if self.status == Status.NOT_ASSESSED:
            item["message"] = "No rows assessed"
        return item

    def record(self, run_id):
        return DatasetCheckResult(
            run_id=run_id,
            check_code=self.code,
            subject=self.subject,
            status=self.status,
            measured_value=self.value,
            threshold=self.threshold,
        )


def rates(counts, thresholds):
    """The denominator for X02 includes held rows. Each R01–R06 rate excludes blockers."""
    blank = counts["classifications"][ClassificationCode.EXCLUDED_UNIDENTIFIED_CUSTOMER]
    yield Rate(
        Code.BLANK_CUSTOMER_SHARE,
        "",
        blank["excluded"],
        counts["rows"],
        Decimal(thresholds.blank_customer_share_max),
    )
    for code in CHECKS:
        check = counts["checks"][code]
        yield Rate(
            Code.FAULT_RATE,
            code.value,
            check["flagged"],
            check["assessed"],
            Decimal(thresholds.fault_rate_per_check_max),
        )


def _receipt_bounds(counts, proof):
    return (
        (counts["rows"], proof.staged_rows, proof.staged_rows),
        (counts["batches"], proof.staged_batches, proof.staged_batches),
        (counts["safe"], proof.safe_rows, proof.safe_rows),
        (counts["unresolved"], proof.unresolved_rows, proof.unresolved_rows),
    )


def assess(counts, proof, thresholds):
    """Run the real expectations once, before taking the final database lock."""
    checks = tuple(rates(counts, thresholds))
    receipt = _receipt_bounds(counts, proof)
    bounds = receipt + tuple(rate.bounds() for rate in checks if rate.assessed)
    answers = _run_gx(bounds)
    if not all(answers[: len(receipt)]):
        raise RowStageError()
    outcomes = iter(answers[len(receipt) :])
    return tuple(rate.result(next(outcomes) if rate.assessed else None) for rate in checks)


def publish(run, counts, thresholds, decisions):
    """Bind the private GX answers to the locked recount. Any mismatch aborts the commit."""
    expected = []
    for rate in rates(counts, thresholds):
        affected, _, limit = rate.bounds()
        expected.append(rate.result(affected <= limit))
    if decisions != tuple(expected) or DatasetCheckResult.objects.filter(run=run).exists():
        raise RowStageError()
    reconciled = Decision(Code.RECONCILIATION, "", Status.PASSED, Decimal(1), Decimal(1))
    results = (reconciled, *decisions)
    DatasetCheckResult.objects.bulk_create([item.record(run.pk) for item in results])
    counts["dataset_checks"] = [item.summary() for item in results]
