"""The database-polling worker, for SUBMISSIONS_DISPATCH = "db_poll" (api-10a-v1 §10).

Each pass runs the sweeps, then the oldest QUEUED submission job (a header check or a
preview, which are short) if there is one, otherwise the oldest QUEUED execution, or
the oldest QUEUED validation request when no execution waits. Same API either way.
Only one poller may run per database, and only in the runtime chosen at W0 (the
ETL activation record is keyed by the database host).

    python manage.py run_submission_worker          # runs until stopped
    python manage.py run_submission_worker --once   # one pass, then exits
"""

import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from submissions.jobs import run_job
from submissions.models import Execution, SubmissionJob
from submissions.sweep import sweep
from submissions.worker import run_execution
from validation import jobs as validation_jobs


class Command(BaseCommand):
    help = "Process QUEUED submission executions by polling the database."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Run one pass and exit.")
        parser.add_argument(
            "--interval", type=float, default=5.0, help="Seconds to wait when idle (default 5)."
        )

    def handle(self, *args, once=False, interval=5.0, **options):
        if settings.SUBMISSIONS_DISPATCH != "db_poll":
            raise CommandError("SUBMISSIONS_DISPATCH is not 'db_poll'; the Celery worker is used.")
        if interval <= 0:
            raise CommandError("--interval must be positive.")
        while True:
            close_old_connections()
            worked = self.run_pass()
            if once:
                return
            if not worked:
                time.sleep(interval)

    def run_pass(self):
        """One sweep, then at most one submission job, execution or validation request.
        Returns True if one was run."""
        result = sweep()
        for label, ids in (("interrupted", result.interrupted), ("succeeded", result.succeeded)):
            for execution_id in ids:
                self.stdout.write(f"Sweep: execution {execution_id} marked {label}.")
        for job_id in result.failed_jobs:
            self.stdout.write(f"Sweep: submission job {job_id} marked failed.")
        job_id = (
            SubmissionJob.objects.filter(state=SubmissionJob.State.QUEUED)
            .order_by("requested_at")
            .values_list("pk", flat=True)
            .first()
        )
        if job_id is not None:
            state = run_job(job_id)
            self.stdout.write(f"Submission job {job_id}: {state or 'not claimed'}.")
            return True
        execution_id = (
            Execution.objects.filter(state=Execution.State.QUEUED)
            .order_by("requested_at")
            .values_list("pk", flat=True)
            .first()
        )
        if execution_id is None:
            return self.run_validation()
        state = run_execution(execution_id)
        self.stdout.write(f"Execution {execution_id}: {state or 'not claimed'}.")
        return True

    def run_validation(self):
        validation_jobs.sweep()
        request_id = validation_jobs.next_queued()
        if request_id is None:
            return False
        state = validation_jobs.run_request(request_id)
        self.stdout.write(f"Validation request {request_id}: {state or 'not claimed'}.")
        # Back in the queue means another worker holds the run: wait before asking again.
        return state != validation_jobs.State.QUEUED
