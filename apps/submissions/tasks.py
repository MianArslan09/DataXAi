"""Celery tasks for SUBMISSIONS_DISPATCH = "celery" (the Docker worker, gate W0).

The sweep runs every 30 seconds from the beat embedded in the worker (docker-compose
`worker -B`); a sweep message that waited behind a long job expires unused.
"""

import logging
import uuid

from django.conf import settings

from celery import shared_task

from .jobs import run_job
from .sweep import sweep
from .worker import run_execution

logger = logging.getLogger(__name__)


@shared_task(name="submissions.process_execution", ignore_result=True)
def process_execution(execution_id):
    run_execution(uuid.UUID(str(execution_id)))


@shared_task(name="submissions.process_job", ignore_result=True)
def process_job(job_id):
    run_job(uuid.UUID(str(job_id)))


@shared_task(name="submissions.sweep", ignore_result=True)
def sweep_executions():
    result = sweep()
    if result.interrupted or result.succeeded:
        logger.info(
            "Sweep: %d interrupted, %d marked succeeded.",
            len(result.interrupted),
            len(result.succeeded),
        )
    if result.failed_jobs:
        logger.info("Sweep: %d submission jobs marked failed.", len(result.failed_jobs))
    if settings.SUBMISSIONS_DISPATCH == "celery":
        for execution_id in result.queued:
            dispatch_execution(execution_id)
        for job_id in result.queued_jobs:
            dispatch_job(job_id)


def dispatch_execution(execution_id):
    """Queue one execution. A broker failure is logged, not raised: the sweep retries."""
    if settings.SUBMISSIONS_DISPATCH != "celery":
        return False
    try:
        process_execution.apply_async(args=[str(execution_id)], retry=False)
    except Exception:
        logger.warning("Execution %s: dispatch failed; the sweep will retry.", execution_id)
        return False
    return True


def dispatch_job(job_id):
    """Queue one submission job. A broker failure is logged, not raised: the sweep retries."""
    if settings.SUBMISSIONS_DISPATCH != "celery":
        return False
    try:
        process_job.apply_async(args=[str(job_id)], retry=False)
    except Exception:
        logger.warning("Submission job %s: dispatch failed; the sweep will retry.", job_id)
        return False
    return True
