"""Gate B1: settings checks for the submissions app."""

from pathlib import Path

import pytest
from django.conf import settings
from django.test import override_settings

from submissions.checks import MAX_UPLOAD_ROOT_LENGTH, check_submission_settings


def _short(tmp_path):
    return str(Path(tmp_path.anchor) / "dataxai-uploads")


def _ids(**overrides):
    with override_settings(**overrides):
        return sorted(error.id for error in check_submission_settings(None))


def test_the_default_settings_pass():
    assert _ids() == []


def test_an_outside_absolute_upload_root_passes(tmp_path):
    # A short folder at the drive root: pytest temporary paths can exceed 80 characters.
    assert _ids(SUBMISSIONS_UPLOAD_ROOT=_short(tmp_path)) == []


@pytest.mark.parametrize("mode", ["thread", "", "Celery"])
def test_an_unknown_dispatch_mode_is_refused(mode):
    assert _ids(SUBMISSIONS_DISPATCH=mode) == ["submissions.E001"]


@pytest.mark.parametrize(
    "name",
    [
        "SUBMISSIONS_MAX_UPLOAD_BYTES",
        "SUBMISSIONS_XLSX_MAX_ENTRIES",
        "SUBMISSIONS_XLSX_MAX_UNCOMPRESSED_BYTES",
        "SUBMISSIONS_XLSX_MAX_COMPRESSION_RATIO",
        "SUBMISSIONS_CLAIM_TTL_SECONDS",
        "SUBMISSIONS_QUEUED_RECOVERY_SECONDS",
    ],
)
@pytest.mark.parametrize("value", [0, -1, "10", 1.5])
def test_limits_must_be_positive_integers(name, value):
    assert _ids(**{name: value}) == ["submissions.E002"]


def test_a_stale_threshold_must_exceed_two_heartbeats():
    ids = _ids(SUBMISSIONS_HEARTBEAT_SECONDS=60, SUBMISSIONS_STALE_AFTER_SECONDS=120)
    assert ids == ["submissions.E003"]


@pytest.mark.parametrize("name", ["DATAXAI_BUSINESS_ID", "DATAXAI_BUSINESS_NAME"])
def test_the_business_identity_must_not_be_empty(name):
    assert _ids(**{name: "  "}) == ["submissions.E004"]


def test_a_relative_upload_root_is_refused():
    assert _ids(SUBMISSIONS_UPLOAD_ROOT="uploads") == ["submissions.E005"]


def test_an_upload_root_inside_the_repository_is_refused():
    inside = str(settings.BASE_DIR / "uploads")
    assert _ids(SUBMISSIONS_UPLOAD_ROOT=inside) == ["submissions.E006"]


def test_an_upload_root_shared_with_the_snapshot_root_is_refused(tmp_path):
    short = _short(tmp_path)
    ids = _ids(SUBMISSIONS_UPLOAD_ROOT=short, ETL_SNAPSHOT_ROOT=short)
    assert ids == ["submissions.E006"]


def test_a_long_upload_root_is_refused(tmp_path):
    root = str(Path(tmp_path.anchor) / ("u" * MAX_UPLOAD_ROOT_LENGTH))
    assert _ids(SUBMISSIONS_UPLOAD_ROOT=root) == ["submissions.E007"]


def test_an_upload_root_of_exactly_the_limit_passes(tmp_path):
    anchor = tmp_path.anchor
    root = str(Path(anchor) / ("u" * (MAX_UPLOAD_ROOT_LENGTH - len(anchor))))
    assert len(root) == MAX_UPLOAD_ROOT_LENGTH
    assert _ids(SUBMISSIONS_UPLOAD_ROOT=root) == []
