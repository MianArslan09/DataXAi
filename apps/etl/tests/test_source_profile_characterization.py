"""Volume 4.9 Gate 2: how the existing ETL treats the documented source profiles.

Characterization only; no production code changes. Behaviour already pinned elsewhere is
not repeated: Asia/Karachi normalization, explicit offsets, unconfigured zones, the DMY
reading of 03/04/2026 and blank-invoice cancellation markers are pinned in
test_transforms_dates.py and test_transforms_business_rules.py. These tests pin what the
loading policies (docs/etl-loading-policies.md) add on top: the two profiles exactly as
written in docs/etl-source-profiles.md, Europe/London clock changes for UCI, the
presentation sample under its own profile, and the ETL inputs of worked example 8.2.
"""

import ast
import csv
import re
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from etl.exceptions import TypeConversionError
from etl.sources import CsvSource, ExcelSource
from etl.transforms import (
    AliasMapper,
    DateIssueCode,
    DateNormalizer,
    SourceDateProfile,
    TimezoneStatus,
    TransformedBatch,
)

FIXTURES = Path(__file__).parent / "fixtures"
REGISTER = Path(__file__).resolve().parents[3] / "docs" / "etl-source-profiles.md"
PK_SAMPLE = FIXTURES / "pk_presentation_sample.csv"
PK_MANIFEST = FIXTURES / "pk_presentation_sample_manifest.csv"
UTC = ZoneInfo("UTC")


def documented_profiles():
    """Build every SourceDateProfile written in the register's Python blocks, without eval."""
    text = REGISTER.read_text(encoding="utf-8")
    profiles = {}
    for block in re.findall(r"```python\n(.*?)```", text, flags=re.DOTALL):
        for node in ast.walk(ast.parse(block)):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "SourceDateProfile"
            ):
                kwargs = {kw.arg: ast.literal_eval(kw.value) for kw in node.keywords}
                profile = SourceDateProfile(**kwargs)
                assert profile.name not in profiles, f"profile {profile.name} written twice"
                profiles[profile.name] = profile
    return profiles


@pytest.fixture(scope="module")
def profiles():
    return documented_profiles()


def rows_batch(rows, number=0):
    """rows: (invoice, stock_code, quantity, invoice_date, unit_price, customer) tuples."""
    invoices, codes, quantities, dates, prices, customers = zip(*rows, strict=True)
    n = len(rows)
    frame = pd.DataFrame(
        {
            "invoice_no": pd.array(invoices, dtype="string"),
            "stock_code": pd.array(codes, dtype="string"),
            "description": pd.array(["Item"] * n, dtype="string"),
            "quantity": pd.array(quantities, dtype="Int64"),
            "invoice_date": pd.Series(dates, dtype=object),
            "unit_price": pd.Series([Decimal(p) for p in prices], dtype=object),
            "external_customer_id": pd.array(customers, dtype="string"),
            "country": pd.array(["Pakistan"] * n, dtype="string"),
        }
    )
    return TransformedBatch(
        frame, "synthetic:characterization", number, datetime(2026, 12, 2, tzinfo=timezone.utc)
    )


def uci_row(value):
    return [("489434", "85048", 12, value, "6.95", "13085")]


def utc(value):
    return pd.Timestamp(value, tz="UTC")


# --- The register itself --------------------------------------------------------------


def test_register_profiles_are_valid_and_as_documented(profiles):
    assert set(profiles) == {"uci-online-retail-ii", "pk-presentation"}
    uci, pk = profiles["uci-online-retail-ii"], profiles["pk-presentation"]
    assert (uci.timezone, uci.date_order) == ("Europe/London", None)
    assert (pk.timezone, pk.date_order) == ("Asia/Karachi", "DMY")
    # Both zones are assumptions, and each provenance says so (rules 3 and 4 of D2).
    assert "Owner-approved assumption (D2-UCI)" in uci.provenance
    assert "design assumption, not an observation" in pk.provenance


# --- UCI profile version 2: Europe/London ------------------------------------------------


@pytest.mark.parametrize(
    ("local", "expected_utc"),
    [
        ("2010-12-01 08:26:00", "2010-12-01 08:26:00"),  # GMT: UTC+00:00
        ("2010-06-15 10:30:00", "2010-06-15 09:30:00"),  # BST: UTC+01:00
        ("2011-03-27 00:59:00", "2011-03-27 00:59:00"),  # last GMT minute before the change
        ("2011-03-27 02:00:00", "2011-03-27 01:00:00"),  # first BST minute after it
        ("2011-10-30 02:00:00", "2011-10-30 02:00:00"),  # back on GMT
    ],
)
def test_uci_profile_normalizes_native_cells_by_season(profiles, local, expected_utc):
    # UCI dates arrive as native naive datetime cells, not text.
    result = DateNormalizer(profiles["uci-online-retail-ii"]).apply(
        rows_batch(uci_row(pd.Timestamp(local)))
    )
    evidence = result.date_evidence[0]
    assert result.safe_positions == (0,) and result.issues == ()
    assert evidence.timezone_status == TimezoneStatus.UTC_NORMALIZED
    assert evidence.timezone_origin == "source_profile"
    assert evidence.source_timezone == "Europe/London"
    assert evidence.local_datetime == pd.Timestamp(local)
    assert evidence.utc_datetime == utc(expected_utc)


@pytest.mark.parametrize(
    ("local", "code"),
    [
        ("2010-03-28 01:30:00", DateIssueCode.NONEXISTENT_LOCAL_TIME),
        ("2011-03-27 01:30:00", DateIssueCode.NONEXISTENT_LOCAL_TIME),
        ("2010-10-31 01:30:00", DateIssueCode.AMBIGUOUS_LOCAL_TIME),
        ("2011-10-30 01:30:00", DateIssueCode.AMBIGUOUS_LOCAL_TIME),
    ],
)
def test_uci_clock_change_hours_are_held_not_guessed(profiles, local, code):
    # D2: these become HELD_DATE_UNRESOLVED.
    result = DateNormalizer(profiles["uci-online-retail-ii"]).apply(
        rows_batch(uci_row(pd.Timestamp(local)))
    )
    evidence = result.date_evidence[0]
    assert result.unresolved_positions == (0,) and result.safe_positions == ()
    assert result.issues[0].code == code
    assert evidence.timezone_status == TimezoneStatus.UNRESOLVED
    assert evidence.utc_datetime is None


@pytest.mark.parametrize(
    ("source_type", "filename"),
    [(CsvSource, "online_retail_ii_sample.csv"), (ExcelSource, "online_retail_ii_sample.xlsx")],
)
def test_uci_sample_under_profile_v2_is_fully_normalized(profiles, source_type, filename):
    profile = profiles["uci-online-retail-ii"]
    london = ZoneInfo("Europe/London")
    evidence = []
    with source_type(FIXTURES / filename, batch_size=5) as source:
        for raw in source.extract():
            result = DateNormalizer(profile).apply(AliasMapper().transform(raw))
            assert result.issues == () and result.unresolved_positions == ()
            evidence.extend(result.date_evidence)
    assert len(evidence) == 18
    for item in evidence:
        assert item.timezone_status == TimezoneStatus.UTC_NORMALIZED
        assert item.timezone_origin == "source_profile"
        expected = item.local_datetime.to_pydatetime().replace(tzinfo=london).astimezone(UTC)
        assert item.utc_datetime == pd.Timestamp(expected)


# --- Presentation profile on the committed sample ----------------------------------------


def _sample_batch():
    with CsvSource(PK_SAMPLE) as source:
        batches = list(source.extract())
    assert len(batches) == 1
    return batches[0]


def _manifest():
    with PK_MANIFEST.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_one_unparseable_price_fails_the_whole_presentation_batch(profiles):
    # The sample's single PRICE_UNPARSEABLE line ("6,060") stops every row in its batch.
    assert [m["code"] for m in _manifest() if m["code"] == "PRICE_UNPARSEABLE"] == [
        "PRICE_UNPARSEABLE"
    ]
    mapped = AliasMapper().transform(_sample_batch())
    with pytest.raises(TypeConversionError, match="unit_price"):
        DateNormalizer(profiles["pk-presentation"]).apply(mapped)


def test_presentation_sample_under_its_profile(profiles):
    raw = _sample_batch()
    manifest = _manifest()
    fault = next(m for m in manifest if m["code"] == "PRICE_UNPARSEABLE")
    data = raw.data.copy(deep=True)
    position = int(fault["data_row"])
    assert data["Price"].iloc[position] == fault["injected_value"]
    data.iloc[position, data.columns.get_loc("Price")] = fault["clean_value"]
    restored = replace(raw, data=data)

    result = DateNormalizer(profiles["pk-presentation"]).apply(AliasMapper().transform(restored))

    rows = len(data)
    assert result.safe_positions == tuple(range(rows)) and result.issues == ()
    for item, text in zip(result.date_evidence, data["InvoiceDate"], strict=True):
        local = pd.Timestamp(text)
        assert item.timezone_status == TimezoneStatus.UTC_NORMALIZED
        assert item.timezone_origin == "source_profile"
        assert item.local_datetime == local
        assert item.utc_datetime == pd.Timestamp(f"{text}+05:00").tz_convert("UTC")

    blank = {int(m["data_row"]) for m in manifest if m["code"] == "INVOICE_BLANK"}
    assert len(blank) == 1
    markers = result.safe_batch.data["is_cancellation"]
    for position, invoice in enumerate(data["Invoice"]):
        if position in blank:
            assert invoice.isspace() and markers.iloc[position] is pd.NA  # D3: never False
        else:
            assert bool(markers.iloc[position]) is invoice.startswith("C")
    assert markers.sum() == sum(invoice.startswith("C-PK-") for invoice in data["Invoice"]) > 0


# --- Worked example 8.2: the ETL inputs behind each policy code --------------------------


def test_worked_example_inputs(profiles):
    rows = [
        ("PK-100001", "APP-0012", 2, "2025-03-04 21:30:00", "2500", "PKC-000123"),  # P1
        ("PK-100001", "DELIVERY", 1, "2025-03-04 21:30:00", "250", "PKC-000123"),  # P2
        ("PK-100002", "APP-0012", 1, "2025-03-10 02:00:00", "2500", pd.NA),  # P3 guest
        ("C-PK-100001", "APP-0012", -1, "2025-03-12 10:00:00", "2500", "PKC-000123"),  # P4
        ("   ", "APP-0012", 1, "2025-03-12 12:00:00", "2500", "PKC-000123"),  # P5
        ("PK-100003", "APP-0012", 1, "2025-03-13", "2500", "PKC-000123"),  # P6
    ]
    result = DateNormalizer(profiles["pk-presentation"]).apply(rows_batch(rows))

    assert result.safe_positions == (0, 1, 2, 3, 4)
    assert result.unresolved_positions == (5,)
    assert [(i.row.position, i.code) for i in result.issues] == [(5, DateIssueCode.DATE_ONLY)]

    expected_utc = [
        "2025-03-04 16:30:00",
        "2025-03-04 16:30:00",
        "2025-03-09 21:00:00",
        "2025-03-12 05:00:00",
        "2025-03-12 07:00:00",
    ]
    safe = result.date_evidence[:5]
    assert [e.utc_datetime for e in safe] == [utc(v) for v in expected_utc]
    assert all(e.timezone_status == TimezoneStatus.UTC_NORMALIZED for e in safe)

    # D14 uses the source-local date: P3 is Monday of ISO week 11 locally, Sunday of week 10 in UTC.
    assert [e.local_datetime.isocalendar().week for e in safe] == [10, 10, 11, 11, 11]
    assert safe[2].utc_datetime.isocalendar().week == 10

    markers = result.safe_batch.data["is_cancellation"]
    assert [m if m is pd.NA else bool(m) for m in markers] == [False, False, False, True, pd.NA]
    assert result.safe_batch.data["external_customer_id"].iloc[2] is pd.NA
    assert result.safe_batch.data["quantity"].tolist() == [2, 1, 1, -1, 1]
