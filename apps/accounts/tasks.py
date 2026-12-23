"""Celery tasks for accounts."""

from django.core.management import call_command

from celery import shared_task


@shared_task(name="accounts.flush_expired_tokens", ignore_result=True)
def flush_expired_tokens():
    """Delete records of login tokens that have expired and can no longer be used."""
    call_command("flushexpiredtokens")
