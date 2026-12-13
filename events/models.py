from django.db import models

from common.models import UUIDModel
from tasks.models import TaskInstance


class EventReceipt(UUIDModel):
    class Status(models.TextChoices):
        RECEIVED = "RECEIVED", "Received"
        PROCESSING = "PROCESSING", "Processing"
        PROCESSED = "PROCESSED", "Processed"
        INAPPLICABLE = "INAPPLICABLE", "Inapplicable"
        REJECTED = "REJECTED", "Rejected"
        FAILED = "FAILED", "Failed"

    idempotency_key = models.CharField(max_length=255, unique=True)
    event_type = models.CharField(max_length=128)
    task = models.ForeignKey(
        TaskInstance,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="event_receipts",
    )
    payload = models.JSONField(default=dict)
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.RECEIVED, db_index=True
    )
    result = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True, default="")


class EventHistory(UUIDModel):
    task = models.ForeignKey(
        TaskInstance,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="event_history",
    )
    receipt = models.ForeignKey(
        EventReceipt, on_delete=models.CASCADE, related_name="history_entries"
    )
    event_type = models.CharField(max_length=128)
    status = models.CharField(max_length=16)
    details = models.JSONField(default=dict)
