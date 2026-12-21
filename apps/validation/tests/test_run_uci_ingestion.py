"""Gate 5.5: the owner-run fresh UCI ingestion script, without a database."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from scripts import run_uci_ingestion as uci

from etl.tests.test_source_profile_characterization import documented_profiles
from etl.transforms import SourceDateProfile
from validation import registries


def test_profile_matches_the_register_and_the_validation_registry():
    entry = registries.SOURCE_PROFILES[("uci-online-retail-ii", 2)]
    assert uci.PROFILE == documented_profiles()["uci-online-retail-ii"]
    assert uci.PROFILE == SourceDateProfile(**entry.date_profile)
    assert uci.VERSION in registries.EVIDENCE_SCHEMAS
    # The point of the new ingestion: a known timezone, so rows are not held for it.
    assert uci.PROFILE.timezone == "Europe/London"


def configuration(**changes):
    fields = registries.SOURCE_PROFILES[("uci-online-retail-ii", 2)].date_profile
    return {"schema": "interpretation-config-v1", "date_profile": {**fields, **changes}}


def proof(key, **changes):
    stored = {
        "snapshot_sha256": uci.SHA,
        "execution_key": key,
        "source_reference": uci.WORKBOOK,
        "source_kind": "EXCEL",
        "expected_rows": uci.ROWS,
        "expected_batches": uci.BATCHES,
        "batch_size": uci.SIZE,
        "transformation_version": uci.VERSION,
        "parser_recipe": {"sheets": None},
        "configuration": configuration(),
    }
    return SimpleNamespace(**{**stored, **changes})


@pytest.mark.parametrize(
    "changes",
    [
        {"execution_key": uuid4()},
        {"transformation_version": "bound-uci-v1"},
        {"configuration": configuration(timezone=None)},
        {"configuration": configuration(date_order="DMY")},
        {"configuration": configuration(name="different")},
        {"configuration": configuration(provenance="different")},
        {"configuration": configuration(extra=True)},
        {"configuration": {**configuration(), "schema": "unknown"}},
        {"configuration": {**configuration(), "extra": True}},
        {"configuration": {"schema": "interpretation-config-v1"}},
        {"configuration": None},
        {"source_kind": "CSV"},
        {"source_reference": "other.xlsx"},
        {"expected_batches": 1},
        {"expected_rows": 1},
        {"parser_recipe": {}},
        {"parser_recipe": None},
        {"parser_recipe": {"sheets": ["Year 2009-2010"]}},
        {"batch_size": 10_000},
        {"snapshot_sha256": "0" * 64},
    ],
)
def test_only_the_same_binding_can_be_resumed(changes):
    key = uuid4()
    assert uci.binds_this_request(proof(key), key)
    assert not uci.binds_this_request(proof(key, **changes), key)


@pytest.mark.parametrize(
    "authorized, name", [(False, "dataxai_completion_v5"), (True, "dataxai"), (True, "x")]
)
def test_unsafe_requests_stop_before_the_database_guard(monkeypatch, authorized, name):
    def guard(args):
        pytest.fail("The database guard was reached.")

    monkeypatch.setattr(uci, "_database_guard", guard)
    with pytest.raises(ValueError):
        uci.run(SimpleNamespace(authorize_writes=authorized, expected_db=name), {})


def test_reports_inside_the_repository_are_refused(settings):
    argv = [
        "--ingestion-id",
        str(uuid4()),
        "--execution-key",
        str(uuid4()),
        "--expected-db",
        "dataxai_completion_v5",
        "--expected-host",
        "127.0.0.1",
        "--expected-port",
        "5432",
        "--report",
        str(settings.BASE_DIR / "uci-report.json"),
    ]
    with pytest.raises(ValueError, match="REPORT_INSIDE_REPOSITORY"):
        uci.main(argv)
    assert not (settings.BASE_DIR / "uci-report.json").exists()
