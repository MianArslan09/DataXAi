"""Celery tasks for validation requests, run by the Docker worker (validation-api-v1)."""

import logging
import uuid

from django.conf import settings

from celery import shared_task

from . import jobs

logger = logging.getLogger(__name__)


@shared_task(name="validation.process_request", ignore_result=True)
def process_request(request_id):
    jobs.run_request(uuid.UUID(str(request_id)))


@shared_task(name="validation.sweep", ignore_result=True)
def sweep_requests():
    waiting = jobs.sweep()
    if settings.SUBMISSIONS_DISPATCH == "celery":
        for request_id in waiting:
            dispatch_request(request_id)


def dispatch_request(request_id):
    """Queue one request. A broker failure is logged, not raised: the sweep retries."""
    if settings.SUBMISSIONS_DISPATCH != "celery":
        return False
    try:
        process_request.apply_async(args=[str(request_id)], retry=False)
    except Exception:
        logger.warning("Validation request %s: dispatch failed; the sweep will retry.", request_id)
        return False
    return True
