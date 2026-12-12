"""Shared DRF serializer fields.

The project TIME_ZONE is Asia/Karachi, so DRF's default DateTimeField would
render "+05:00" offsets. API responses that follow the api-10a-v1 contract
(docs/backend-api-integration.md) always use UTC with a "Z" suffix and
millisecond precision instead, for example 2026-12-11T05:12:03.412Z.
"""

from datetime import timezone as dt_timezone

from django.utils import timezone
from rest_framework import serializers


def utc_timestamp(value):
    """Render an aware datetime as UTC ISO-8601 with milliseconds and "Z"."""
    if value is None:
        return None
    if timezone.is_naive(value):
        raise ValueError("Refusing to render a naive datetime as UTC.")
    text = value.astimezone(dt_timezone.utc).isoformat(timespec="milliseconds")
    return text.replace("+00:00", "Z")


class UTCDateTimeField(serializers.DateTimeField):
    """Read-only datetime field that always renders UTC with a "Z" suffix."""

    def __init__(self, **kwargs):
        kwargs.setdefault("read_only", True)
        super().__init__(**kwargs)

    def to_representation(self, value):
        return utc_timestamp(value)
