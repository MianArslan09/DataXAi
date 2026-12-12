from django.conf import settings
from rest_framework import serializers

from core.serializer_fields import UTCDateTimeField

from .models import User


class UserSerializer(serializers.ModelSerializer):
    """Read-only representation of the current user - used by MeView.
    User creation/editing is an Admin-panel concern (Volume 15), not
    exposed generally, since this is an internal tool with a fixed set
    of roles rather than public self-registration.

    api-10a-v1 §3 adds `full_name` and the single configured `business`
    (settings DATAXAI_BUSINESS_ID / DATAXAI_BUSINESS_NAME; no business table),
    and renders `date_joined` in UTC with a "Z" suffix."""

    date_joined = UTCDateTimeField()
    full_name = serializers.SerializerMethodField()
    business = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "username",
            "email",
            "role",
            "is_active",
            "date_joined",
            "full_name",
            "business",
        ]
        read_only_fields = fields

    def get_full_name(self, user):
        return user.get_full_name().strip() or user.username

    def get_business(self, user):
        return {"id": settings.DATAXAI_BUSINESS_ID, "name": settings.DATAXAI_BUSINESS_NAME}
