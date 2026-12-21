"""Refusal, observation, export safety and retry through the management command."""

import json
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from validation import row_stage, runs, service
from validation.management.commands import validate_ingestion as command
from validation.models import ValidationRun
from validation.tests import factories

from .test_row_stage import synthetic

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def gx_present(monkeypatch):
    """These cases test the command, not the installed GX; the probe has its own tests."""
    monkeypatch.setattr(command.dataset, "gx_unavailable", lambda: None)


def test_retired_version_refuses_without_run_or_report(tmp_path):
    target = factories.sealed_import()
    out = tmp_path / "report.json"
    with pytest.raises(CommandError, match="UNKNOWN_VERSION"):
        call_command(
            "validate_ingestion", str(target.pk), report=str(out), rules_version="rules-v1"
        )
    assert not out.exists() and not ValidationRun.objects.exists()


def test_no_run_for_unsafe_export_or_incomplete_list_request(tmp_path, settings):
    pk = str(factories.sealed_import().pk)
    old = tmp_path / "old.json"
    old.write_text("preserve", encoding="utf-8")
    for path in (old, settings.BASE_DIR / "invalid-target.json", tmp_path / "report.txt"):
        with pytest.raises(CommandError, match="new JSON"):
            call_command("validate_ingestion", pk, report=str(path))
    assert old.read_text(encoding="utf-8") == "preserve"
    with pytest.raises(CommandError, match="together"):
        call_command("validate_ingestion", pk, report=str(tmp_path / "new.json"), list_version=1)
    assert not ValidationRun.objects.exists()


def test_observer_receives_only_progress_without_a_file(tmp_path):
    pk = factories.sealed_import().pk
    claim = runs.start_run(pk)
    out = tmp_path / "report.json"
    result = service.validate_ingestion(pk)
    assert result == {"run_id": str(claim.run.pk), "status": runs.IN_PROGRESS}
    stdout = StringIO()
    with pytest.raises(CommandError, match=f"^IN_PROGRESS {claim.run.pk}$") as caught:
        call_command("validate_ingestion", str(pk), report=str(out), stdout=stdout)
    # A script must not read "in progress" as success (review m1).
    assert caught.value.returncode == command.IN_PROGRESS_EXIT == 3
    assert stdout.getvalue() == ""
    assert not out.exists() and service.completed_report(claim.run.pk) is None


@pytest.mark.parametrize("reason", ["GX_UNAVAILABLE", "GX_VERSION_MISMATCH"])
def test_missing_great_expectations_refuses_before_any_run(tmp_path, monkeypatch, reason):
    pk = synthetic(monkeypatch)
    out = tmp_path / "report.json"
    monkeypatch.setattr(command.dataset, "gx_unavailable", lambda: reason)
    with pytest.raises(CommandError, match=f"^{reason}: .*No run was started"):
        call_command("validate_ingestion", str(pk), report=str(out))
    assert not out.exists() and not ValidationRun.objects.exists()


def test_failed_command_keeps_only_the_restricted_report(tmp_path, monkeypatch):
    pk = synthetic(monkeypatch)
    out = tmp_path / "failed.json"

    def fail(*args):
        raise ValueError("private-probe")

    monkeypatch.setattr(row_stage, "read_batch", fail)
    with pytest.raises(CommandError, match="INTERNAL_ERROR") as caught:
        call_command("validate_ingestion", str(pk), report=str(out))
    text = out.read_text(encoding="utf-8")
    run = ValidationRun.objects.get()
    assert json.loads(text) == row_stage.failure_report(run.pk)
    assert "summary" not in text and "private-probe" not in text + str(caught.value)
    assert str(run.claim_token) not in text


def test_export_race_preserves_the_other_file_and_allows_reuse(tmp_path, monkeypatch):
    pk = synthetic(monkeypatch)
    out = tmp_path / "race.json"
    original = command._write_report

    def compete(path, report):
        path.write_text("preserve", encoding="utf-8")
        original(path, report)

    monkeypatch.setattr(command, "_write_report", compete)
    with pytest.raises(CommandError, match="export interrupted"):
        call_command("validate_ingestion", str(pk), report=str(out))
    assert out.read_text(encoding="utf-8") == "preserve"
    done = runs.completed_runs(pk).get()
    assert service.validate_ingestion(pk)["run_id"] == str(done.pk)
    assert ValidationRun.objects.count() == 1
