"""Write one validation report to a new external JSON file."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from validation import dataset, registries, runs, service
from validation.codes import RunStatus
from validation.exceptions import ValidationRefused

# Distinct from 1 (refused or failed) so that a script never mistakes "in progress" for success.
IN_PROGRESS_EXIT = 3


def _destination(name):
    requested = Path(name)
    parent = requested.parent.resolve(strict=True)
    target = parent / requested.name
    if (
        not parent.is_dir()
        or target.is_relative_to(Path(settings.BASE_DIR).resolve())
        or target.suffix.lower() != ".json"
        or target.is_symlink()
        or target.exists()
        or ":" in target.name
    ):
        raise CommandError("Choose a new JSON file outside the repository.")
    return target


def _write_report(path, report):
    # Publish only the complete file. A competing writer cannot be overwritten.
    with TemporaryDirectory(dir=path.parent) as folder:
        staged = Path(folder) / "report.json"
        text = json.dumps(report, sort_keys=True, allow_nan=False, indent=2)
        staged.write_text(text + "\n", encoding="utf-8")
        os.link(staged, path)


class Command(BaseCommand):
    help = "Validate a sealed ingestion and write a new JSON report outside the repository."

    def add_arguments(self, parser):
        parser.add_argument("ingestion_id", type=UUID)
        parser.add_argument("--report", required=True)
        parser.add_argument("--rules-version")
        parser.add_argument("--thresholds-version")
        parser.add_argument("--contract-version")
        parser.add_argument("--list-profile")
        parser.add_argument("--list-version", type=int)
        parser.add_argument("--return-convention", choices=registries.RETURN_CONVENTIONS)

    def handle(self, *args, **options):
        name, version = options["list_profile"], options["list_version"]
        if (name is None) != (version is None):
            raise CommandError("Specify the list profile and version together.")
        try:
            target = _destination(options["report"])
            unavailable = dataset.gx_unavailable()
            if unavailable:
                # Before any claim: a missing dependency must not cost a full row pass.
                raise CommandError(
                    f"{unavailable}: Great Expectations {dataset.GX_VERSION} is required "
                    "by this interpreter. No run was started."
                )
            report = service.validate_ingestion(
                options["ingestion_id"],
                non_product_list=None if name is None else (name, version),
                rules_version=options["rules_version"],
                thresholds_version=options["thresholds_version"],
                contract_version=options["contract_version"],
                return_convention=options["return_convention"],
            )
            if report["status"] == runs.IN_PROGRESS:
                raise CommandError(f"IN_PROGRESS {report['run_id']}", returncode=IN_PROGRESS_EXIT)
            _write_report(target, report)
        except ValidationRefused as exc:
            raise CommandError(exc.code.value) from None
        except CommandError:
            raise
        except Exception:
            raise CommandError("Validation or report export interrupted. Check the run.") from None
        if report["status"] == RunStatus.FAILED:
            raise CommandError(f"FAILED {report['run_id']} {report['failure_code']}")
        return f"COMPLETE {report['run_id']}"
