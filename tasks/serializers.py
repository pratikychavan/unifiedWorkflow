from django.contrib.auth import get_user_model
from rest_framework import serializers

from config.models import GovernanceFlowVersion, TaskTemplateVersion
from tasks.models import GovernanceHistory, TaskHistory, TaskInstance

User = get_user_model()


class TaskInstanceSerializer(serializers.ModelSerializer):
    template_name = serializers.CharField(
        source="template_version.template.name", read_only=True
    )
    flow_name = serializers.CharField(source="flow_version.flow.name", read_only=True)
    is_terminal = serializers.BooleanField(read_only=True)
    reporter = serializers.PrimaryKeyRelatedField(
        source="created_by", read_only=True
    )
    reporter_username = serializers.CharField(
        source="created_by.username", read_only=True, allow_null=True
    )
    assignee_username = serializers.CharField(
        source="assignee.username", read_only=True, allow_null=True
    )

    class Meta:
        model = TaskInstance
        fields = [
            "id",
            "display_id",
            "task_number",
            "title",
            "template_version",
            "flow_version",
            "template_name",
            "flow_name",
            "data",
            "current_state_key",
            "state_revision",
            "is_terminal",
            "created_by",
            "reporter",
            "reporter_username",
            "assignee",
            "assignee_username",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "display_id",
            "task_number",
            "current_state_key",
            "state_revision",
            "is_terminal",
            "created_by",
            "reporter",
            "reporter_username",
            "assignee_username",
            "created_at",
            "updated_at",
            "template_name",
            "flow_name",
        ]


class TaskCreateSerializer(serializers.Serializer):
    template_version_id = serializers.UUIDField()
    flow_version_id = serializers.UUIDField()
    title = serializers.CharField(required=False, allow_blank=True, max_length=255)
    assignee_id = serializers.IntegerField(required=False, allow_null=True)
    data = serializers.JSONField(required=False, default=dict)

    def validate(self, attrs):
        try:
            attrs["template_version"] = TaskTemplateVersion.objects.select_related(
                "template"
            ).get(pk=attrs["template_version_id"])
        except TaskTemplateVersion.DoesNotExist as exc:
            raise serializers.ValidationError(
                {"template_version_id": "Not found"}
            ) from exc
        try:
            attrs["flow_version"] = GovernanceFlowVersion.objects.select_related(
                "flow"
            ).get(pk=attrs["flow_version_id"])
        except GovernanceFlowVersion.DoesNotExist as exc:
            raise serializers.ValidationError({"flow_version_id": "Not found"}) from exc
        assignee_id = attrs.get("assignee_id")
        if assignee_id is not None:
            try:
                attrs["assignee"] = User.objects.get(pk=assignee_id, is_active=True)
            except User.DoesNotExist as exc:
                raise serializers.ValidationError({"assignee_id": "Not found"}) from exc
        else:
            attrs["assignee"] = None
        return attrs


class TaskDataPatchSerializer(serializers.Serializer):
    data = serializers.JSONField()


class ManualTransitionSerializer(serializers.Serializer):
    to_state = serializers.CharField()
    expected_revision = serializers.IntegerField(min_value=1)
    note = serializers.CharField(required=False, allow_blank=True, default="")


class TaskHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = TaskHistory
        fields = [
            "id",
            "change_type",
            "before",
            "after",
            "actor",
            "note",
            "created_at",
        ]


class GovernanceHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = GovernanceHistory
        fields = [
            "id",
            "from_state",
            "to_state",
            "expected_revision",
            "resulting_revision",
            "outcome",
            "origin",
            "details",
            "actor",
            "created_at",
        ]
