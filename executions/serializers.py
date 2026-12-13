from rest_framework import serializers

from executions.models import ExecutionHistory, PipelineExecution


class PipelineExecutionSerializer(serializers.ModelSerializer):
    class Meta:
        model = PipelineExecution
        fields = [
            "id",
            "task",
            "state_key",
            "pipeline_ref",
            "status",
            "trigger_source",
            "input_snapshot",
            "outputs",
            "validation_result",
            "error",
            "started_at",
            "completed_at",
            "triggered_by",
            "created_at",
        ]
        read_only_fields = fields


class ExecutionHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ExecutionHistory
        fields = ["id", "execution", "event", "details", "created_at"]
