"""Response shapes for submissions (api-10a-v1 §5 and §6). Read-only: uploads are
validated by the view and uploads.py, never by a serializer."""

from rest_framework import serializers

from core.serializer_fields import UTCDateTimeField, utc_timestamp

from .models import Submission
from .state import NOT_REQUESTED, effective_state


class UserSummarySerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    username = serializers.CharField(read_only=True)
    role = serializers.CharField(read_only=True)


class SubmissionSerializer(serializers.ModelSerializer):
    """One submission. The instance must come from state.submission_queryset()."""

    submitted_by = UserSummarySerializer(read_only=True)
    created_at = UTCDateTimeField()
    processing_state = serializers.SerializerMethodField()
    execution = serializers.SerializerMethodField()

    class Meta:
        model = Submission
        fields = (
            "id",
            "original_filename",
            "source_reference",
            "source_kind",
            "profile",
            "size_bytes",
            "content_sha256",
            "submitted_by",
            "created_at",
            "processing_state",
            "execution",
        )
        read_only_fields = fields

    @staticmethod
    def _effective(submission):
        execution = getattr(submission, "execution", None)
        if execution is None:
            return None, None
        return execution, effective_state(execution, submission.proof_sealed_at)

    def get_processing_state(self, submission):
        _, state = self._effective(submission)
        return NOT_REQUESTED if state is None else state.state

    def get_execution(self, submission):
        execution, state = self._effective(submission)
        if execution is None:
            return None
        return {
            "id": str(execution.id),
            "state": state.state,
            "requested_at": utc_timestamp(execution.requested_at),
            "receipt_available": state.receipt_available,
        }
