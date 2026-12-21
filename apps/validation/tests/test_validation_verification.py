"""Gate 5.5 receipt checks and safe CLI failure reports."""

import json
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from scripts import run_uci_ingestion as ingest
from scripts import validation_verification as verification
from scripts import verify_validation_demo as demo
from scripts import verify_validation_uci as uci

from etl.exceptions import ETLError, TypeConversionError
from validation import registries
from validation.codes import RefusalCode
from validation.exceptions import ValidationRefused

SENTINEL = "PRIVATE_SENTINEL"


@pytest.mark.parametrize("module", [ingest, demo, uci])
@pytest.mark.parametrize(
    "error, expected",
    [
        (
            TypeConversionError(
                source_name="test",
                batch_number=0,
                column="quantity",
                row_index=0,
                bad_value=SENTINEL,
                reason="incorrect type",
            ),
            "VERIFICATION_FAILED",
        ),
        (ETLError(SENTINEL), "VERIFICATION_FAILED"),
        (ValueError(SENTINEL), "VERIFICATION_FAILED"),
        (type(SENTINEL, (Exception,), {})(), "VERIFICATION_FAILED"),
        (ValidationRefused(RefusalCode.UNKNOWN_VERSION, SENTINEL), "UNKNOWN_VERSION"),
        (ValueError("INPUT_MISSING"), "INPUT_MISSING"),
    ],
)
def test_only_approved_codes_leave_the_cli(module, error, expected, tmp_path, monkeypatch, capsys):
    def fail(args, report):
        report["unfinished"] = SENTINEL
        raise error

    monkeypatch.setattr(module, "run", fail)
    output = tmp_path / "report.json"
    args = [
        "--ingestion-id",
        str(uuid4()),
        "--expected-db",
        "dataxai_completion_sample",
        "--expected-host",
        "localhost",
        "--expected-port",
        "5432",
        "--report",
        str(output),
        "--authorize-writes",
    ]
    if module is demo:
        args += ["--file", SENTINEL, "--manifest", "events", "--summary", "counts"]
    elif module is ingest:
        args += ["--execution-key", str(uuid4())]
    else:
        args += ["--list-version", "2", "--expect", "new"]
    assert module.main(args) == 1
    captured = capsys.readouterr()
    raw = output.read_text(encoding="utf-8")
    assert SENTINEL not in raw + captured.out + captured.err
    report = json.loads(raw)
    assert set(report) == {"schema", "status", "failure", "failure_type"}
    assert report["status"] == "FAILED" and report["failure"] == expected


def receipt(name, kind, profile, rows, batches, size, digest):
    return SimpleNamespace(
        ingestion=SimpleNamespace(
            source_kind=kind,
            source_reference=name,
            status="COMPLETE",
            final_row_count=rows,
            final_batch_count=batches,
        ),
        source_reference=name,
        source_kind=kind,
        configuration={
            "schema": "interpretation-config-v1",
            "date_profile": dict(registries.SOURCE_PROFILES[profile].date_profile),
        },
        snapshot_sha256=digest,
        transformation_version=verification.VERSION,
        parser_recipe={"sheets": None},
        batch_size=size,
        sealed_at=object(),
        receipt_digest="a" * 64,
        expected_rows=rows,
        staged_rows=rows,
        source_rows=rows,
        safe_rows=rows,
        unresolved_rows=0,
        expected_batches=batches,
        successful_batches=batches,
        staged_batches=batches,
        source_batches=batches,
    )


def supply_proof(monkeypatch, module, proof):
    model = Mock()
    model.objects.select_related.return_value.filter.return_value.first.return_value = proof
    monkeypatch.setattr(module, "IngestionCompletionProof", model)


@pytest.mark.parametrize("name", ["sales.csv", "sales.xlsx", "no_type_fault.csv"])
def test_demo_requires_the_right_receipt_and_staged_layout(name, tmp_path, monkeypatch):
    path = tmp_path / name
    layout = path.suffix[1:]
    kind = "CSV" if layout == "csv" else "EXCEL"
    sheets = {} if layout == "csv" else {"Year 1": 1, "Year 2": 2}
    expected = demo.expected_layout(layout, name, 3, sheets, demo.BATCH_SIZE)
    proof = receipt(name, kind, verification.DEMO_PROFILE, 3, len(expected), demo.BATCH_SIZE, "sha")
    supply_proof(monkeypatch, demo, proof)
    staged = Mock()
    monkeypatch.setattr(demo, "StagingBatch", staged)
    query = staged.objects.filter.return_value.order_by.return_value
    query.values_list.return_value = expected
    args = (uuid4(), path, layout, "sha", 3, sheets)
    demo.require_demo_binding(*args)
    changes = {
        "snapshot_sha256": "different",
        "source_kind": "OTHER",
        "source_reference": "other",
        "configuration": {},
        "transformation_version": "other",
        "batch_size": 1,
        "expected_rows": 2,
        "staged_batches": 0,
        "sealed_at": None,
        "receipt_digest": "",
    }
    if layout == "xlsx":
        changes["parser_recipe"] = {"sheets": ["Year 1"]}
    for field, value in changes.items():
        with monkeypatch.context() as change:
            change.setattr(proof, field, value)
            with pytest.raises(ValueError, match="^INGESTION_"):
                demo.require_demo_binding(*args)
    query.values_list.return_value = []
    with pytest.raises(ValueError, match="^BATCH_LAYOUT_MISMATCH$"):
        demo.require_demo_binding(*args)


def test_uci_rejects_another_profile_before_validation(monkeypatch):
    proof = receipt(
        ingest.WORKBOOK,
        "EXCEL",
        verification.UCI_PROFILE,
        ingest.ROWS,
        ingest.BATCHES,
        ingest.SIZE,
        ingest.SHA,
    )
    supply_proof(monkeypatch, uci, proof)
    args = SimpleNamespace(
        authorize_writes=True,
        expected_db="dataxai_completion_sample",
        ingestion_id=uuid4(),
        list_version=2,
    )
    assert uci.require_fresh_uci(args.ingestion_id) is proof
    proof.configuration["date_profile"]["timezone"] = "UTC"
    monkeypatch.setattr(uci, "_database_guard", lambda args: None)
    monkeypatch.setattr(uci.dataset, "gx_unavailable", lambda: None)
    validate = Mock(side_effect=AssertionError("Unexpected validation"))
    monkeypatch.setattr(uci.service, "validate_ingestion", validate)
    with pytest.raises(ValueError, match="^NOT_THE_FRESH_UCI_INGESTION$"):
        uci.run(args, {})
    validate.assert_not_called()
