"""Gate B2: the owner-run orphan cleanup command (api-10a-v1 §5 item 5)."""

import os
import time
import uuid
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from submissions.tests.factories import make_submission, make_user

pytestmark = pytest.mark.django_db

OLD = time.time() - 3 * 3600


def _file(path, old=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")
    if old:
        os.utime(path, (OLD, OLD))
        os.utime(path.parent, (OLD, OLD))
    return path


def _run(*args):
    out = StringIO()
    call_command("cleanup_submission_uploads", *args, stdout=out)
    return out.getvalue()


@pytest.fixture
def root(tmp_path, settings):
    folder = tmp_path / "uploads"
    folder.mkdir()
    settings.SUBMISSIONS_UPLOAD_ROOT = str(folder)
    return folder


@pytest.fixture
def layout(root):
    seller = make_user("seller_a")
    kept_id, gone_id = uuid.uuid4(), uuid.uuid4()
    make_submission(seller, id=kept_id, storage_path=f"{kept_id}/sales.csv")
    make_submission(seller, id=gone_id, storage_path=f"{gone_id}/gone.csv")
    return {
        "kept": _file(root / str(kept_id) / "sales.csv"),
        "extra_in_kept": _file(root / str(kept_id) / "stray.csv"),
        "old_incoming": _file(root / ".incoming" / "abc.part"),
        "new_incoming": _file(root / ".incoming" / "def.part", old=False),
        "orphan_dir": _file(root / "00000000-0000-0000-0000-000000000000" / "x.csv"),
        "top_file": _file(root / "notes.txt"),
        "kept_path": f"{kept_id}/sales.csv",
        "gone_path": f"{gone_id}/gone.csv",
    }


def test_the_default_run_only_lists(root, layout):
    output = _run()

    assert "ORPHAN   .incoming/abc.part" in output
    assert "ORPHAN   00000000-0000-0000-0000-000000000000" in output
    assert "ORPHAN   notes.txt" in output
    assert f"ORPHAN   {layout['kept'].parent.name}/stray.csv" in output
    assert "def.part" not in output
    assert layout["kept_path"] not in output
    assert f"MISSING  {layout['gone_path']}" in output
    assert "Dry run: 4 orphan(s) found." in output
    for key in ("kept", "extra_in_kept", "old_incoming", "new_incoming", "orphan_dir", "top_file"):
        assert layout[key].exists()


def test_delete_removes_only_the_orphans(root, layout):
    output = _run("--delete")

    assert "Deleted 4 orphan(s)." in output
    assert layout["kept"].exists()
    assert layout["new_incoming"].exists()
    for key in ("extra_in_kept", "old_incoming", "top_file"):
        assert not layout[key].exists()
    assert not layout["orphan_dir"].parent.exists()


def test_a_zero_minimum_age_includes_recent_items(root, layout):
    recent = time.time() - 5
    os.utime(layout["new_incoming"], (recent, recent))

    assert "ORPHAN   .incoming/def.part" in _run("--min-age-minutes", "0")


def test_the_command_needs_the_upload_folder(settings):
    settings.SUBMISSIONS_UPLOAD_ROOT = ""
    with pytest.raises(CommandError):
        _run()


def test_a_negative_age_is_refused(root):
    with pytest.raises(CommandError):
        _run("--min-age-minutes", "-1")
