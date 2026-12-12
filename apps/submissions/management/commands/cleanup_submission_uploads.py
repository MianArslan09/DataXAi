"""List, and only on request delete, upload files that no submission owns (contract §5 item 5).

Orphans appear only after a crash: a temporary file left in `.incoming`, or a
stored folder whose database transaction never committed. Run by the owner:

    python manage.py cleanup_submission_uploads            # dry run, lists only
    python manage.py cleanup_submission_uploads --delete   # deletes the listed orphans

Only items older than --min-age-minutes (default 60) are orphans, so a file
belonging to an upload in progress is never touched. Links are reported and
never followed or deleted. Files of existing submissions are never deleted;
a missing one is reported.
"""

import os
import shutil
import time
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from submissions.models import Submission
from submissions.uploads import INCOMING_DIRNAME


class Command(BaseCommand):
    help = "List (default) or delete upload files that no submission owns."

    def add_arguments(self, parser):
        parser.add_argument("--delete", action="store_true", help="Delete the listed orphans.")
        parser.add_argument(
            "--min-age-minutes",
            type=int,
            default=60,
            help="Only items older than this are orphans (default 60).",
        )

    def handle(self, *args, delete=False, min_age_minutes=60, **options):
        root_setting = str(settings.SUBMISSIONS_UPLOAD_ROOT or "")
        if not root_setting or not Path(root_setting).is_dir():
            raise CommandError("SUBMISSIONS_UPLOAD_ROOT is not set or is not a folder.")
        if min_age_minutes < 0:
            raise CommandError("--min-age-minutes must not be negative.")
        root = Path(root_setting)
        cutoff = time.time() - min_age_minutes * 60
        owned = {str(pk): path for pk, path in Submission.objects.values_list("id", "storage_path")}

        orphans, links = [], []
        for entry in os.scandir(root):
            if entry.is_symlink() or _is_junction(entry):
                links.append(entry.path)
            elif entry.name == INCOMING_DIRNAME and entry.is_dir(follow_symlinks=False):
                for inner in os.scandir(entry.path):
                    self._classify(inner, cutoff, orphans, links)
            elif entry.is_dir(follow_symlinks=False) and entry.name in owned:
                expected = owned[entry.name].split("/", 1)[1]
                for inner in os.scandir(entry.path):
                    if inner.name != expected:
                        self._classify(inner, cutoff, orphans, links)
            else:
                self._classify(entry, cutoff, orphans, links)

        missing = [path for path in owned.values() if not root.joinpath(*path.split("/")).is_file()]

        for path in orphans:
            self.stdout.write(f"ORPHAN   {Path(path).relative_to(root).as_posix()}")
        for path in links:
            self.stdout.write(f"LINK     {Path(path).relative_to(root).as_posix()} (left alone)")
        for path in missing:
            self.stdout.write(f"MISSING  {path} (a submission's file is gone; not changed)")

        if delete:
            for path in orphans:
                if os.path.isdir(path) and not os.path.islink(path):
                    shutil.rmtree(path)
                else:
                    os.unlink(path)
            self.stdout.write(f"Deleted {len(orphans)} orphan(s).")
        else:
            self.stdout.write(
                f"Dry run: {len(orphans)} orphan(s) found. Run with --delete to remove them."
            )
        self.stdout.write(f"{len(links)} link(s) left alone, {len(missing)} missing file(s).")

    @staticmethod
    def _classify(entry, cutoff, orphans, links):
        if entry.is_symlink() or _is_junction(entry):
            links.append(entry.path)
        elif _newest_mtime(entry) < cutoff:
            orphans.append(entry.path)


def _is_junction(entry):
    is_junction = getattr(entry, "is_junction", None)
    return bool(is_junction and is_junction())


def _newest_mtime(entry):
    """The latest modification time of an item, and of a folder's direct contents."""
    newest = entry.stat(follow_symlinks=False).st_mtime
    if entry.is_dir(follow_symlinks=False):
        for inner in os.scandir(entry.path):
            newest = max(newest, inner.stat(follow_symlinks=False).st_mtime)
    return newest
