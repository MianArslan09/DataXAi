"""Gate B3: Celery dispatch, the sweep task and the db_poll worker command."""

from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from accounts.models import User
from submissions import tasks
from submissions.management.commands import run_submission_worker as poller
from submissions.models import Execution
from submissions.tests.factories import make_execution, make_submission, make_user

pytestmark = pytest.mark.django_db


@pytest.fixture
def queued():
    manager = make_user("manager", User.Role.DATA_ENGINEER)
    execution = make_execution(make_submission(make_user("seller_a")), manager)
    Execution.objects.filter(pk=execution.pk).update(
        requested_at=timezone.now() - timedelta(minutes=5)
    )
    return execution


@pytest.fixture
def sent(monkeypatch):
    calls = []
    monkeypatch.setattr(
        tasks.process_execution, "apply_async", lambda **kwargs: calls.append(kwargs)
    )
    return calls


def test_dispatch_queues_the_task_in_celery_mode(settings, sent, queued):
    settings.SUBMISSIONS_DISPATCH = "celery"

    assert tasks.dispatch_execution(queued.pk) is True
    assert sent == [{"args": [str(queued.pk)], "retry": False}]


def test_dispatch_does_nothing_in_db_poll_mode(settings, sent, queued):
    settings.SUBMISSIONS_DISPATCH = "db_poll"

    assert tasks.dispatch_execution(queued.pk) is False
    assert sent == []


def test_a_broker_failure_is_not_raised(settings, monkeypatch, queued):
    settings.SUBMISSIONS_DISPATCH = "celery"

    def broker_down(**kwargs):
        raise ConnectionError("redis unavailable")

    monkeypatch.setattr(tasks.process_execution, "apply_async", broker_down)

    assert tasks.dispatch_execution(queued.pk) is False


def test_the_task_runs_the_execution(monkeypatch, queued):
    ran = []
    monkeypatch.setattr(tasks, "run_execution", ran.append)

    tasks.process_execution(str(queued.pk))

    assert ran == [queued.pk]


def test_the_sweep_task_dispatches_lost_queued_executions(settings, sent, queued):
    settings.SUBMISSIONS_DISPATCH = "celery"

    tasks.sweep_executions()

    assert sent == [{"args": [str(queued.pk)], "retry": False}]


def test_the_beat_schedule_runs_the_sweep(settings):
    entry = settings.CELERY_BEAT_SCHEDULE["submissions-sweep"]

    assert entry["task"] == tasks.sweep_executions.name == "submissions.sweep"
    assert entry["options"]["expires"] < entry["schedule"]


def test_the_poller_runs_the_oldest_queued_execution(settings, monkeypatch, queued):
    settings.SUBMISSIONS_DISPATCH = "db_poll"
    ran = []
    monkeypatch.setattr(poller, "run_execution", lambda pk: ran.append(pk) or "SUCCEEDED")
    out = StringIO()

    call_command("run_submission_worker", "--once", stdout=out)

    assert ran == [queued.pk]
    assert f"Execution {queued.pk}: SUCCEEDED." in out.getvalue()


def test_the_poller_does_nothing_when_idle(settings, monkeypatch):
    settings.SUBMISSIONS_DISPATCH = "db_poll"
    monkeypatch.setattr(poller, "run_execution", pytest.fail)

    call_command("run_submission_worker", "--once", stdout=StringIO())


def test_the_poller_refuses_to_run_in_celery_mode(settings):
    settings.SUBMISSIONS_DISPATCH = "celery"

    with pytest.raises(CommandError):
        call_command("run_submission_worker", "--once", stdout=StringIO())
