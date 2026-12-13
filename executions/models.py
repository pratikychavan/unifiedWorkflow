from django.conf import settings
from django.db import models

from common.models import UUIDModel
from tasks.models import TaskInstance


class PipelineExecution(UUIDModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RUNNING = "RUNNING", "Running"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"
        VALIDATION_FAILED = "VALIDATION_FAILED", "Validation Failed"

    class TriggerSource(models.TextChoices):
        STATE_ENTRY = "STATE_ENTRY", "State Entry"
        MANUAL = "MANUAL", "Manual"
        RETRY = "RETRY", "Retry"
        EVENT = "EVENT", "Event"

    task = models.ForeignKey(
        TaskInstance, on_delete=models.CASCADE, related_name="executions"
    )
    state_key = models.CharField(max_length=128)
    pipeline_ref = models.CharField(max_length=255, blank=True, default="")
    status = models.CharField(
        max_length=32, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    trigger_source = models.CharField(
        max_length=32, choices=TriggerSource.choices, default=TriggerSource.STATE_ENTRY
    )
    input_snapshot = models.JSONField(default=dict)
    outputs = models.JSONField(default=dict, blank=True)
    validation_result = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True, default="")
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    triggered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="triggered_executions",
    )

    class Meta:
        ordering = ["-created_at"]


class ExecutionHistory(UUIDModel):
    task = models.ForeignKey(
        TaskInstance, on_delete=models.CASCADE, related_name="execution_history"
    )
    execution = models.ForeignKey(
        PipelineExecution,
        on_delete=models.CASCADE,
        related_name="history_entries",
    )
    event = models.CharField(max_length=64)
    details = models.JSONField(default=dict)
