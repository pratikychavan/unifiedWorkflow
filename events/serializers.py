from rest_framework import serializers

from events.models import EventHistory, EventReceipt


class EventIngestSerializer(serializers.Serializer):
    idempotency_key = serializers.CharField(max_length=255)
    event_type = serializers.CharField(max_length=128)
    task_id = serializers.UUIDField()
    payload = serializers.JSONField(required=False, default=dict)


class EventReceiptSerializer(serializers.ModelSerializer):
    class Meta:
        model = EventReceipt
        fields = [
            "id",
            "idempotency_key",
            "event_type",
            "task",
            "payload",
            "status",
            "result",
            "error",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class EventHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = EventHistory
        fields = ["id", "task", "receipt", "event_type", "status", "details", "created_at"]
