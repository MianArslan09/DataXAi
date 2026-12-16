"""Gate 5.4 aggregate bounds, GX isolation and controlled failures."""

import json
import subprocess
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
    with pytest.raises((RuntimeError, ValueError)) as caught:
        dataset.assess(Totals().summary(), EMPTY, LIMITS)
    assert "private-probe" not in str(caught.value)
