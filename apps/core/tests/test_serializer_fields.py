"""UTC timestamp rendering for API responses (api-10a-v1 §0)."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from core.serializer_fields import UTCDateTimeField, utc_timestamp


def test_a_karachi_time_is_rendered_in_utc_with_milliseconds():
    value = datetime(2026, 12, 11, 10, 12, 3, 412_987, tzinfo=ZoneInfo("Asia/Karachi"))
    assert utc_timestamp(value) == "2026-12-11T05:12:03.412Z"


def test_the_field_renders_utc_and_none():
    field = UTCDateTimeField()
    value = datetime(2026, 1, 1, 0, 0, 0, tzinfo=ZoneInfo("Asia/Karachi"))
    assert field.to_representation(value) == "2025-12-31T19:00:00.000Z"
    assert field.to_representation(None) is None
    assert field.read_only is True


def test_a_naive_datetime_is_refused():
    with pytest.raises(ValueError):
        utc_timestamp(datetime(2026, 12, 11, 5, 0, 0))
