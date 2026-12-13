from django.conf import settings
from django.db import models

from common.models import UUIDModel
from tasks.models import TaskInstance


class GovernanceAction(UUIDModel):
    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    task = models.ForeignKey(
        TaskInstance, on_delete=models.CASCADE, related_name="governance_actions"
    )
    state_key = models.CharField(max_length=128)
    transition_key = models.CharField(max_length=255, blank=True, default="")
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.OPEN, db_index=True
    )
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_governance_actions",
    )
    action_revision = models.PositiveIntegerField(default=1)
    decision = models.JSONField(default=dict, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="decided_governance_actions",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    comments = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["-created_at"]
