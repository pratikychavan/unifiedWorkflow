from rest_framework import serializers

from config.models import (
    GovernanceFlow,
    GovernanceFlowVersion,
    TaskTemplate,
    TaskTemplateVersion,
    TemplateFlowLink,
)
from config.services import validate_flow_draft, validate_template_draft


class TaskTemplateSerializer(serializers.ModelSerializer):
    latest_version = serializers.SerializerMethodField()

    class Meta:
        model = TaskTemplate
        fields = [
            "id",
            "name",
            "description",
            "draft",
            "latest_version",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "latest_version"]

    def get_latest_version(self, obj):
        v = obj.versions.order_by("-version").first()
        return v.version if v else None

    def validate_draft(self, value):
        return validate_template_draft(value or {})


class TaskTemplateVersionSerializer(serializers.ModelSerializer):
    template_name = serializers.CharField(source="template.name", read_only=True)

    class Meta:
        model = TaskTemplateVersion
        fields = [
            "id",
            "template",
            "template_name",
            "version",
            "snapshot",
            "published_at",
            "published_by",
        ]
        read_only_fields = fields


class GovernanceFlowSerializer(serializers.ModelSerializer):
    latest_version = serializers.SerializerMethodField()

    class Meta:
        model = GovernanceFlow
        fields = [
            "id",
            "name",
            "description",
            "draft",
            "latest_version",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "latest_version"]

    def get_latest_version(self, obj):
        v = obj.versions.order_by("-version").first()
        return v.version if v else None

    def validate_draft(self, value):
        return validate_flow_draft(value or {})


class GovernanceFlowVersionSerializer(serializers.ModelSerializer):
    flow_name = serializers.CharField(source="flow.name", read_only=True)

    class Meta:
        model = GovernanceFlowVersion
        fields = [
            "id",
            "flow",
            "flow_name",
            "version",
            "snapshot",
            "published_at",
            "published_by",
        ]
        read_only_fields = fields


class TemplateFlowLinkSerializer(serializers.ModelSerializer):
    template_name = serializers.CharField(source="template.name", read_only=True)
    flow_name = serializers.CharField(source="flow.name", read_only=True)

    class Meta:
        model = TemplateFlowLink
        fields = ["id", "template", "template_name", "flow", "flow_name", "created_at"]
        read_only_fields = ["id", "created_at", "template_name", "flow_name"]
