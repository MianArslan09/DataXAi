"""Volume 4.9 Gate 4: row-level conversion outcomes, without a database.

Covers docs/etl-row-conversion-outcomes.md test plan 6.1 (tests 1-10): reason
codes, row mode versus legacy mode, positional accounting with repeated index
labels, tamper rejection, the version registry, the demo sample, lenient parses,
attributable versus combined array failures, and the activation rules.
"""

import csv
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from etl import transformation_attempts as attempts
from etl.exceptions import (
    AttemptIntegrityError,
    AttemptRegistrationError,
    ETLError,
    TypeConversionError,
)
from etl.sources import CsvSource
from etl.transforms import (
    CONVERSION_CODE_FIELDS,
    ROW_CONVERSION_VERSIONS,
    AliasMapper,
    ConversionIssue,
    ConversionIssueCode,
    DateNormalizer,
    SourceDateProfile,
    SourceRow,
    TransformedBatch,
    TypeConverter,
    date_contract,
)
from etl.transforms import type_converter as converter_module

FIXTURES = Path(__file__).parent / "fixtures"
COLUMNS = [
    "invoice_no",
    "stock_code",
    "description",
    "quantity",
    "invoice_date",
    "unit_price",
    "external_customer_id",
    "country",
]
PK = SourceDateProfile(
    name="pk-test",
    date_order="DMY",
    timezone="Asia/Karachi",
    provenance="Synthetic test specification",
)
CLEAN = ["PK-1", "APP-1", "Kurta", "2", "2025-03-04 21:30:00", "2500", "PKC-1", "Pakistan"]
C = ConversionIssueCode


def batch(rows, index=None):
    frame = pd.DataFrame(rows, columns=COLUMNS, dtype=object)
    if index is not None:
        frame.index = index
    return TransformedBatch(frame, "csv:test.csv", 3, datetime(2026, 12, 2, tzinfo=timezone.utc))


def row(**changes):
    values = dict(zip(COLUMNS, CLEAN, strict=True))
    values.update(changes)
    return [values[c] for c in COLUMNS]


def issues(result):
    return [(i.row.position, i.column, i.code) for i in result.conversion_issues]


# --- Test 1: every reason code, and legacy mode unchanged ----------------------------

CASES = [
    ("quantity", "two", C.QUANTITY_UNPARSEABLE),
    ("quantity", "5 pcs", C.QUANTITY_UNPARSEABLE),
    ("quantity", "2.5", C.QUANTITY_FRACTIONAL),
    ("quantity", "1e400", C.QUANTITY_OUT_OF_RANGE),
    ("quantity", "Infinity", C.QUANTITY_NON_FINITE),
    ("quantity", "NaN", C.QUANTITY_NON_FINITE),
    ("quantity", b"x", C.UNSUPPORTED_VALUE_TYPE),
    ("quantity", np.bool_(True), C.UNSUPPORTED_VALUE_TYPE),
    ("quantity", Decimal("sNaN"), C.SIGNALING_NAN),
    ("unit_price", "Rs. 1,250", C.PRICE_UNPARSEABLE),
    ("unit_price", "1.250,00", C.PRICE_UNPARSEABLE),
    ("unit_price", "Infinity", C.PRICE_NON_FINITE),
    ("unit_price", float("inf"), C.PRICE_NON_FINITE),
    ("unit_price", "1.23456", C.PRICE_TOO_MANY_DECIMALS),
    ("unit_price", "123456789", C.PRICE_TOO_LARGE),
    ("unit_price", b"x", C.UNSUPPORTED_VALUE_TYPE),
    ("unit_price", Decimal("sNaN"), C.SIGNALING_NAN),
    ("invoice_no", 1.5, C.IDENTIFIER_NON_INTEGRAL),
    ("stock_code", float("inf"), C.IDENTIFIER_NON_FINITE),
    ("external_customer_id", 2.5, C.IDENTIFIER_NON_INTEGRAL),
    ("description", Decimal("sNaN"), C.SIGNALING_NAN),
    ("country", Decimal("sNaN"), C.SIGNALING_NAN),
]


@pytest.mark.parametrize(("column", "value", "code"), CASES)
def test_each_reason_code_through_convert_rows(column, value, code):
    rows = [row(), row(**{column: value}), row()]
    typed, found = TypeConverter().convert_rows(batch(rows, index=[7, 7, 7]))
    assert [(i.row.position, i.row.index_label, i.column, i.code) for i in found] == [
        (1, 7, column, code)
    ]
    assert typed.data[column].iloc[1] is pd.NA
    assert column in CONVERSION_CODE_FIELDS[code]


@pytest.mark.parametrize(("column", "value", "code"), CASES)
def test_legacy_convert_raises_exactly_as_before(column, value, code):
    with pytest.raises(TypeConversionError) as caught:
        TypeConverter().convert(batch([row(**{column: value})]))
    error = caught.value
    assert error.code == "type_conversion_error"  # the classifier code keeps its meaning
    assert error.issue_code == code
    assert f"column {column!r}, row index 0: cannot convert" in str(error)


def test_every_code_is_reachable_or_declared_defensive():
    reached = {code for _, _, code in CASES}
    assert set(C) - reached == {C.QUANTITY_NOT_REPRESENTABLE}  # covered by test 9 below


# --- Tests 2-4: mixed batches, accounting and legacy behaviour -----------------------


def test_mixed_batch_splits_by_row():
    rows = [
        row(),
        row(unit_price="Rs. 1,250"),
        row(quantity="two"),
        row(invoice_date="2025-02-30 10:00:00"),
        row(invoice_date="2025-03-04", unit_price="1.250,00"),
        row(invoice_no="PK-6"),
    ]
    result = DateNormalizer(PK, row_conversion=True).apply(batch(rows))
    assert result.safe_positions == (0, 5)
    assert result.unresolved_positions == (1, 2, 3, 4)
    assert [(i.row.position, i.code.value) for i in result.issues] == [
        (3, "INVALID_CALENDAR_DATE"),
        (4, "DATE_ONLY"),
    ]
    assert issues(result) == [
        (1, "unit_price", C.PRICE_UNPARSEABLE),
        (2, "quantity", C.QUANTITY_UNPARSEABLE),
        (4, "unit_price", C.PRICE_UNPARSEABLE),
    ]
    # Unresolved rows keep their original alias-mapped values.
    assert result.unresolved_batch.data["unit_price"].tolist() == [
        "Rs. 1,250",
        "2500",
        "2500",
        "1.250,00",
    ]
    # A row with only a bad value keeps its true date status.
    assert result.date_evidence[1].timezone_status.value == "UTC_NORMALIZED"


def test_safe_rows_match_legacy_mode_exactly():
    clean = [row(), row(invoice_no="PK-2", quantity="-1", unit_price="99.5")]
    dirty = [clean[0], row(unit_price="Rs. 5"), clean[1]]
    legacy = DateNormalizer(PK).apply(batch(clean, index=[0, 2]))
    rowed = DateNormalizer(PK, row_conversion=True).apply(batch(dirty))
    pd.testing.assert_frame_equal(legacy.safe_batch.data, rowed.safe_batch.data)


@pytest.mark.parametrize(
    "index",
    [None, ["a", "a", "a", "a"], [10, 3, 10, 3], pd.Index([5, 5, 6, 6], name="n")],
    ids=["default", "all-same", "repeated", "named"],
)
def test_positions_not_labels_decide_the_row(index):
    rows = [row(), row(quantity="two"), row(), row(unit_price="x")]
    result = DateNormalizer(PK, row_conversion=True).apply(batch(rows, index=index))
    assert issues(result) == [
        (1, "quantity", C.QUANTITY_UNPARSEABLE),
        (3, "unit_price", C.PRICE_UNPARSEABLE),
    ]
    labels = list(batch(rows, index=index).data.index)
    assert [i.row.index_label for i in result.conversion_issues] == [labels[1], labels[3]]
    assert result.safe_positions == (0, 2)


def test_empty_and_all_bad_batches():
    empty = DateNormalizer(PK, row_conversion=True).apply(batch([]))
    assert (empty.safe_positions, empty.unresolved_positions, empty.conversion_issues) == (
        (),
        (),
        (),
    )
    bad = DateNormalizer(PK, row_conversion=True).apply(
        batch([row(quantity="x", unit_price="y"), row(quantity="z")])
    )
    assert bad.safe_positions == () and bad.unresolved_positions == (0, 1)
    assert issues(bad) == [
        (0, "quantity", C.QUANTITY_UNPARSEABLE),
        (0, "unit_price", C.PRICE_UNPARSEABLE),
        (1, "quantity", C.QUANTITY_UNPARSEABLE),
    ]


def test_legacy_mode_still_fails_the_whole_batch():
    with pytest.raises(TypeConversionError, match="cannot parse as numeric quantity"):
        DateNormalizer(PK).apply(batch([row(), row(quantity="two")]))


def test_row_conversion_must_be_boolean():
    with pytest.raises(ETLError):
        DateNormalizer(PK, row_conversion="yes")


# --- Test 5: tampered results are rejected -------------------------------------------


def _result():
    return DateNormalizer(PK, row_conversion=True).apply(
        batch([row(), row(quantity="two"), row(invoice_date="2025-03-04")])
    )


def test_tampered_accounting_is_rejected():
    result = _result()
    stray = ConversionIssue(SourceRow("csv:test.csv", 3, 0, 0), "quantity", C.QUANTITY_UNPARSEABLE)
    with pytest.raises(ETLError):  # an issue on a SAFE row
        replace(result, conversion_issues=(stray, *result.conversion_issues))
    with pytest.raises(ETLError):  # an unresolved row with no issue left
        replace(result, conversion_issues=())
    with pytest.raises(ETLError):  # the same (position, column) twice
        replace(result, conversion_issues=result.conversion_issues * 2)


@pytest.mark.parametrize(
    ("column", "code"),
    [
        ("invoice_date", C.SIGNALING_NAN),
        ("quantity", C.PRICE_UNPARSEABLE),
        ("country", C.IDENTIFIER_NON_FINITE),
    ],
)
def test_a_code_on_a_field_it_does_not_allow_is_rejected(column, code):
    with pytest.raises(ETLError):
        ConversionIssue(SourceRow("s", 0, 0, 0), column, code)


@pytest.mark.parametrize(
    "change",
    [
        {"schema": "date-outcome-v1"},
        {"conversion_issues": [{"field": "invoice_date", "code": "SIGNALING_NAN"}]},
        {"conversion_issues": [{"field": "quantity", "code": "PRICE_UNPARSEABLE"}]},
        {
            "conversion_issues": [
                {"field": "unit_price", "code": "PRICE_UNPARSEABLE"},
                {"field": "quantity", "code": "QUANTITY_UNPARSEABLE"},
            ]
        },
        {
            "conversion_issues": [
                {"field": "quantity", "code": "QUANTITY_UNPARSEABLE", "raw": "two"}
            ]
        },
        {"extra": 1},
    ],
)
def test_stored_v2_evidence_is_validated(change):
    evidence = {
        "schema": "interpretation-outcome-v2",
        "timezone_status": "UTC_NORMALIZED",
        "timezone_origin": "source_profile",
        "issue_code": None,
        "conversion_issues": [{"field": "quantity", "code": "QUANTITY_UNPARSEABLE"}],
    }
    attempts._verify_outcome_v2("UNRESOLVED", evidence)  # the untampered form passes
    with pytest.raises(AttemptIntegrityError):
        attempts._verify_outcome_v2("UNRESOLVED", {**evidence, **change})


def test_stored_v2_outcome_must_agree_with_its_evidence():
    clean = {
        "schema": "interpretation-outcome-v2",
        "timezone_status": "UTC_NORMALIZED",
        "timezone_origin": "source_profile",
        "issue_code": None,
        "conversion_issues": [],
    }
    attempts._verify_outcome_v2("SAFE", clean)
    with pytest.raises(AttemptIntegrityError):
        attempts._verify_outcome_v2("UNRESOLVED", clean)


# --- Tests 6-8: registry, demo sample and lenient parses -----------------------------


def test_activated_versions_stay_in_the_registry():
    # Removing or renaming an activated version breaks every stored ledger of it.
    assert {"interpretation-v2"} <= ROW_CONVERSION_VERSIONS
    assert date_contract.uses_row_conversion("interpretation-v2")
    assert not date_contract.uses_row_conversion("uci-dates-v1")


def test_demo_sample_row_mode_matches_its_answer_key():
    with (FIXTURES / "pk_presentation_sample_manifest.csv").open(encoding="utf-8") as handle:
        manifest = list(csv.DictReader(handle))
    expected = {int(m["data_row"]) for m in manifest if m["code"] == "PRICE_UNPARSEABLE"}
    with CsvSource(FIXTURES / "pk_presentation_sample.csv") as source:
        (raw,) = list(source.extract())
    result = DateNormalizer(PK, row_conversion=True).apply(AliasMapper().transform(raw))
    assert set(result.unresolved_positions) == expected
    assert issues(result) == [(p, "unit_price", C.PRICE_UNPARSEABLE) for p in sorted(expected)]
    assert len(result.safe_positions) == len(raw.data) - len(expected)


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("unit_price", " 1250 "),
        ("quantity", "1_000"),
        ("quantity", "1e3"),
        ("quantity", "۱۲"),
        ("quantity", True),
        ("unit_price", np.float32(2.5)),
    ],
)
def test_lenient_parses_are_identical_in_both_modes(column, value):
    rows = [row(**{column: value})]
    legacy = DateNormalizer(PK).apply(batch(rows))
    rowed = DateNormalizer(PK, row_conversion=True).apply(batch(rows))
    assert rowed.conversion_issues == ()
    pd.testing.assert_frame_equal(legacy.safe_batch.data, rowed.safe_batch.data)


# --- Test 9: an attributable cell versus a combined array failure --------------------


def _quantity_marker(monkeypatch):
    real = converter_module._convert_quantity

    def convert(value, **context):
        return "unrepresentable" if value == "BAD" else real(value, **context)

    monkeypatch.setattr(converter_module, "_convert_quantity", convert)


def test_a_single_unrepresentable_quantity_is_recorded_at_its_position(monkeypatch):
    _quantity_marker(monkeypatch)
    rows = [row(), row(quantity="BAD"), row(), row(quantity="BAD")]
    result = DateNormalizer(PK, row_conversion=True).apply(batch(rows, index=["x", "x", "x", "x"]))
    assert issues(result) == [
        (1, "quantity", C.QUANTITY_NOT_REPRESENTABLE),
        (3, "quantity", C.QUANTITY_NOT_REPRESENTABLE),
    ]
    assert result.safe_positions == (0, 2)
    with pytest.raises(TypeConversionError):  # legacy mode: unchanged batch failure
        DateNormalizer(PK).apply(batch(rows, index=["x", "x", "x", "x"]))


def test_a_combined_array_failure_still_fails_the_batch(monkeypatch):
    real = converter_module._int64_array

    def combined(values):
        if len(values) > 1:
            raise ValueError("only fails when values are combined")
        return real(values)

    monkeypatch.setattr(converter_module, "_int64_array", combined)
    with pytest.raises(TypeConversionError, match="no individual failing row") as caught:
        DateNormalizer(PK, row_conversion=True).apply(batch([row(), row()]))
    assert caught.value.issue_code is None


def test_a_date_bridge_failure_still_fails_the_batch(monkeypatch):
    real = converter_module._convert_invoice_date

    def broken(value, **context):
        return "not a timestamp" if context["row_index"] == 1 else real(value, **context)

    monkeypatch.setattr(converter_module, "_convert_invoice_date", broken)
    for mode in (True, False):
        with pytest.raises(TypeConversionError):
            DateNormalizer(PK, row_conversion=mode).apply(batch([row(), row()]))


# --- Test 10: first activation and the activation guard ------------------------------

IDENTITY = {"database": "dataxai_completion_test", "host": "127.0.0.1", "port": 5432}


@pytest.fixture
def activation(monkeypatch, settings, tmp_path):
    settings.ETL_ACTIVATION_DIR = str(tmp_path)
    state = {"identity": dict(IDENTITY), "usage": {"attempts": 0, "proofs": 0}, "writes": 0}
    monkeypatch.setattr(attempts, "_database", lambda: None)
    monkeypatch.setattr(attempts, "_database_identity", lambda: dict(state["identity"]))
    monkeypatch.setattr(attempts, "version_usage", lambda **kw: dict(state["usage"]))
    return state


@pytest.mark.parametrize("usage", [{"attempts": 1, "proofs": 0}, {"attempts": 0, "proofs": 1}])
def test_a_historical_use_of_the_name_blocks_first_activation(activation, tmp_path, usage):
    activation["usage"] = usage
    with pytest.raises(AttemptRegistrationError, match="already used in this database"):
        attempts.activate_version(transformation_version="interpretation-v2")
    assert list(tmp_path.iterdir()) == []


def test_an_unused_name_activates_once(activation, tmp_path):
    record = attempts.activate_version(transformation_version="interpretation-v2")
    assert record["already_activated"] is False and record["version"] == "interpretation-v2"
    (path,) = tmp_path.iterdir()
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert {k: stored[k] for k in IDENTITY} == IDENTITY
    # The version's own records must never look like a collision afterwards.
    activation["usage"] = {"attempts": 5, "proofs": 2}
    again = attempts.activate_version(transformation_version="interpretation-v2")
    assert again["already_activated"] is True and again["activated_at"] == record["activated_at"]
    assert attempts.activation_time("interpretation-v2") == datetime.fromisoformat(
        record["activated_at"]
    )


def test_only_registered_row_versions_can_be_activated(activation):
    with pytest.raises(AttemptRegistrationError):
        attempts.activate_version(transformation_version="uci-dates-v1")


def test_the_guard_refuses_without_a_matching_record(activation, settings):
    with pytest.raises(AttemptRegistrationError, match="not activated"):
        attempts.activation_time("interpretation-v2")
    attempts.activate_version(transformation_version="interpretation-v2")
    for key, other in (
        ("database", "dataxai_completion_other"),
        ("host", "10.0.0.2"),
        ("port", 5433),
    ):
        activation["identity"] = {**IDENTITY, key: other}
        with pytest.raises(AttemptRegistrationError):
            attempts.activation_time("interpretation-v2")
    activation["identity"] = dict(IDENTITY)
    settings.ETL_ACTIVATION_DIR = ""
    with pytest.raises(AttemptRegistrationError, match="not configured"):
        attempts.activation_time("interpretation-v2")


def test_a_forged_or_damaged_record_is_refused(activation, tmp_path):
    attempts.activate_version(transformation_version="interpretation-v2")
    (path,) = tmp_path.iterdir()
    record = json.loads(path.read_text(encoding="utf-8"))
    for damage in (
        {"attempt_matches": 1},
        {"version": "other"},
        {"activated_at": "yesterday"},
        {"schema": "x"},
    ):
        path.write_text(json.dumps({**record, **damage}), encoding="utf-8")
        with pytest.raises(AttemptRegistrationError):
            attempts.activation_time("interpretation-v2")
    path.write_text("not json", encoding="utf-8")
    with pytest.raises(AttemptRegistrationError):
        attempts.activation_time("interpretation-v2")


def test_legacy_versions_never_touch_activation(activation, settings):
    settings.ETL_ACTIVATION_DIR = ""
    assert attempts.activation_time("uci-dates-v1") is None
    assert attempts.activation_time(None) is None
    attempts.require_activated_attempt(SimpleNamespace(), None)


def test_records_older_than_activation_are_refused(monkeypatch):
    activated = datetime(2026, 12, 2, 12, tzinfo=timezone.utc)
    proofs = {"bound_at": None}

    class Proofs:
        @staticmethod
        def using(alias):
            return Proofs

        @staticmethod
        def filter(**kw):
            return Proofs

        @staticmethod
        def only(*fields):
            return Proofs

        @staticmethod
        def first():
            return (
                None if proofs["bound_at"] is None else SimpleNamespace(bound_at=proofs["bound_at"])
            )

    monkeypatch.setattr(attempts, "IngestionCompletionProof", SimpleNamespace(objects=Proofs))
    batch_ref = SimpleNamespace(ingestion_id="i")
    newer = SimpleNamespace(registered_at=activated + timedelta(seconds=1), batch=batch_ref)
    older = SimpleNamespace(registered_at=activated - timedelta(seconds=1), batch=batch_ref)
    attempts.require_activated_attempt(newer, activated)
    with pytest.raises(AttemptIntegrityError, match="registered before"):
        attempts.require_activated_attempt(older, activated)
    proofs["bound_at"] = activated - timedelta(days=1)
    with pytest.raises(AttemptIntegrityError, match="bound before"):
        attempts.require_activated_attempt(newer, activated)
    proofs["bound_at"] = activated
    attempts.require_activated_attempt(newer, activated)
