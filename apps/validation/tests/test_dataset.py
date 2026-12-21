"""Gate 5.4 aggregate bounds, GX isolation and controlled failures."""

import json
import subprocess
import sys
from decimal import Decimal, localcontext
from types import SimpleNamespace

import pytest

from validation import dataset, registries
from validation.codes import DatasetCheckCode as Code
from validation.handoff import RowStageError
from validation.policy import Totals

from .row_cases import assess, sale

LIMITS = registries.THRESHOLDS["thresholds-v1"]
EMPTY = SimpleNamespace(staged_rows=0, staged_batches=0, safe_rows=0, unresolved_rows=0)
RECEIPT_FIELDS = ("rows", "batches", "safe", "unresolved")


def test_real_gx_checks_equal_and_outside_limits_offline(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    bounds = ((0, 0, 0), (20, 20, 20), (1, 0, 1), (2, 0, 1), (19, 20, 20))
    assert dataset._run_gx(bounds) == (True, True, True, False, False)
    assert list(tmp_path.iterdir()) == []


def test_gx_receives_only_bounded_counts_and_no_application_secrets(monkeypatch):
    _, counts = assess(sale(external_customer_id="private-probe"), sale(unit_price="-17"))
    proof = SimpleNamespace(staged_rows=2, staged_batches=1, safe_rows=2, unresolved_rows=0)
    monkeypatch.setenv("PRIVATE_PROBE", "private-probe")
    calls = []

    def capture(command, **kwargs):
        calls.append(command)
        assert command[1:3] == ["-I", "-B"]
        assert "PRIVATE_PROBE" not in kwargs["env"]
        assert kwargs["stderr"] == subprocess.DEVNULL and kwargs["timeout"] < 600
        bounds = json.loads(kwargs["input"])
        assert len(bounds) == 11
        assert all(type(n) is int and n >= 0 for triple in bounds for n in triple)
        assert bounds[:4] == [[2, 2, 2], [1, 1, 1], [2, 2, 2], [0, 0, 0]]
        assert bounds[4] == [0, 0, 0]
        answers = [low <= n <= high for n, low, high in bounds]
        return SimpleNamespace(returncode=0, stdout=json.dumps(answers).encode())

    monkeypatch.setattr(dataset.subprocess, "run", capture)
    outcomes = dataset.assess(counts, proof, LIMITS)
    assert len(calls) == 1 and len(outcomes) == 7
    assert [item.subject for item in outcomes if item.status == "WARNING"] == [
        "UNIT_PRICE_NEGATIVE"
    ]


@pytest.mark.parametrize("key", RECEIPT_FIELDS)
def test_ds01_rejects_each_receipt_mismatch(monkeypatch, key):
    counts = Totals().summary()
    counts[key] = 1
    receipts = []

    def compare(bounds):
        # DS01 comes first. A nonzero row count also makes DS02 assessable.
        size = len(RECEIPT_FIELDS)
        receipts.append(bounds[:size])
        answers = tuple(low <= n <= high for n, low, high in bounds)
        assert all(answers[size:])
        return answers

    monkeypatch.setattr(dataset, "_run_gx", compare)
    with pytest.raises(RowStageError) as caught:
        dataset.assess(counts, EMPTY, LIMITS)
    expected = tuple((int(field == key), 0, 0) for field in RECEIPT_FIELDS)
    assert receipts == [expected]
    assert caught.value.code == "HANDOFF_RECONCILIATION_FAILED"


def test_ds03_compares_exact_counts_before_rounding_even_under_low_precision():
    rate = dataset.Rate(Code.FAULT_RATE, "UNIT_PRICE_NEGATIVE", 50_000_001, 10**9, Decimal("0.05"))
    with localcontext() as context:
        context.prec = 2
        assert rate.bounds() == (50_000_001, 0, 50_000_000)
        decision = rate.result(False)
    assert decision.value == Decimal("0.05000000")
    assert decision.status == "WARNING"
    assert decision.summary()["numerator"] == 50_000_001


def test_ds03_uses_only_assessed_rows_and_counts_a_row_once_per_check():
    rows = [sale(quantity="two", unit_price="bad"), sale(unit_price="-1"), sale()]
    _, counts = assess(*rows)
    assert counts["checks"]["VALUE_UNREADABLE"]["findings"] == 2
    rates = {item.subject: item for item in dataset.rates(counts, LIMITS)}
    unreadable, price = rates["VALUE_UNREADABLE"], rates["UNIT_PRICE_NEGATIVE"]
    assert (unreadable.affected, unreadable.assessed) == (1, 3)
    assert (price.affected, price.assessed) == (1, 2)


@pytest.mark.parametrize(
    "status, payload",
    [(1, b"private-probe"), (0, b"[]"), (0, b"[1,1,1,1]"), (0, b"{}"), (0, b"invalid")],
)
def test_gx_fails_closed_on_bad_output(monkeypatch, status, payload):
    def broken(*args, **kwargs):
        return SimpleNamespace(returncode=status, stdout=payload)

    monkeypatch.setattr(dataset.subprocess, "run", broken)
    with pytest.raises(dataset.GreatExpectationsFailed) as caught:
        dataset.assess(Totals().summary(), EMPTY, LIMITS)
    assert "private-probe" not in str(caught.value)


def test_ds01_pairs_each_count_with_its_own_receipt_field():
    # Four different values: any crossed pairing changes a triple (review m3).
    counts = {"rows": 5, "batches": 2, "safe": 4, "unresolved": 1}
    proof = SimpleNamespace(staged_rows=50, staged_batches=20, safe_rows=40, unresolved_rows=10)
    assert dataset._receipt_bounds(counts, proof) == (
        (5, 50, 50),
        (2, 20, 20),
        (4, 40, 40),
        (1, 10, 10),
    )


def test_gx_timeout_is_a_named_failure_without_output(monkeypatch):
    def slow(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"], output=b"private-probe")

    monkeypatch.setattr(dataset.subprocess, "run", slow)
    with pytest.raises(dataset.GreatExpectationsTimedOut) as caught:
        dataset.assess(Totals().summary(), EMPTY, LIMITS)
    assert isinstance(caught.value, dataset.GreatExpectationsFailed)
    assert "private-probe" not in str(caught.value) and caught.value.__cause__ is None


@pytest.mark.parametrize(
    "probe, expected",
    [
        (None, None),
        ("import sys; sys.exit(3)", "GX_VERSION_MISMATCH"),
        ("import sys; sys.exit(2)", "GX_UNAVAILABLE"),
        ("import sys; sys.exit(9)", "GX_UNAVAILABLE"),
    ],
)
def test_gx_probe_reports_only_fixed_reasons(monkeypatch, probe, expected):
    if probe is not None:
        monkeypatch.setattr(dataset, "_GX_PROBE", probe)
    assert dataset.gx_unavailable() == expected


# Loads the real child module in a fresh interpreter. Its audit hook cannot be removed,
# so it must never run inside the test process.
_OFFLINE_DRIVER = r"""
import importlib.util, os, socket, sys
spec = importlib.util.spec_from_file_location("gx_child", sys.argv[1])
child = importlib.util.module_from_spec(spec)
spec.loader.exec_module(child)

def fake(bounds):
    flags = (os.environ.get("GX_ANALYTICS_ENABLED"), os.environ.get("GE_USAGE_STATS"))
    if flags != ("False", "false"):
        sys.exit(7)
    if sys.argv[2] == "network":
        try:
            socket.getaddrinfo("example.invalid", 443)
        except Exception:
            pass  # A library that swallows the refusal must still fail the run.
    return [True for _ in bounds]

child._validate = fake
child.main()
"""


@pytest.mark.parametrize("mode, code, output", [("control", 0, b"[true]"), ("network", 1, b"")])
def test_gx_child_disables_analytics_and_refuses_network(tmp_path, mode, code, output):
    job = subprocess.run(
        [sys.executable, "-I", "-B", "-c", _OFFLINE_DRIVER, str(dataset._GX), mode],
        cwd=tmp_path,
        input=json.dumps([[0, 0, 0]]).encode("ascii"),
        capture_output=True,
        timeout=120,
        check=False,
    )
    assert (job.returncode, job.stdout.strip()) == (code, output)
