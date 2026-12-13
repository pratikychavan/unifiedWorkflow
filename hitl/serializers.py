from django.contrib.auth import get_user_model
from rest_framework import serializers

from hitl.models import GovernanceAction

User = get_user_model()


class GovernanceActionSerializer(serializers.ModelSerializer):
    class Meta:
        model = GovernanceAction
        fields = [
            "id",
            "task",
            "state_key",
            "transition_key",
            "title",
            "description",
            "status",
            "assignee",
            "action_revision",
            "decision",
            "decided_by",
            "decided_at",
            "comments",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class SubmitDecisionSerializer(serializers.Serializer):
    decision = serializers.JSONField()
    expected_action_revision = serializers.IntegerField(min_value=1)
    expected_task_revision = serializers.IntegerField(min_value=1)
    comments = serializers.CharField(required=False, allow_blank=True, default="")


class ReassignSerializer(serializers.Serializer):
    assignee_id = serializers.IntegerField()

    def validate_assignee_id(self, value):
        if not User.objects.filter(pk=value).exists():
            raise serializers.ValidationError("User not found")
        return value
