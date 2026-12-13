from django.conf import settings
from django.db import models

from common.models import UUIDModel
from config.models import GovernanceFlowVersion, TaskTemplateVersion


class TaskInstance(UUIDModel):
    task_number = models.PositiveIntegerField(unique=True, null=True, blank=True)
    display_id = models.CharField(
        max_length=32, unique=True, null=True, blank=True, db_index=True
    )
    title = models.CharField(max_length=255, blank=True, default="")
    template_version = models.ForeignKey(
        TaskTemplateVersion, on_delete=models.PROTECT, related_name="task_instances"
    )
    flow_version = models.ForeignKey(
        GovernanceFlowVersion, on_delete=models.PROTECT, related_name="task_instances"
    )
    data = models.JSONField(default=dict)
    # Per-state UDF bindings:
    # {bindings: {StateKey: {udf_key, input_mapping, output_field_map, auto_transitions}}}
    runtime_config = models.JSONField(default=dict, blank=True)
    current_state_key = models.CharField(max_length=128, db_index=True)
    state_revision = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_tasks",
        help_text="Reporter / creator of the task",
    )
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_tasks",
        help_text="User currently responsible for the task",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        label = self.display_id or str(self.id)
        return f"{label}:{self.current_state_key}@r{self.state_revision}"

    @property
    def reporter(self):
        """Alias for created_by (reporter / creator)."""
        return self.created_by

    @property
    def is_terminal(self) -> bool:
        return self.flow_version.is_terminal(self.current_state_key)


class TaskNumberSequence(models.Model):
    """Singleton counter for human-readable task IDs (TASK-00001)."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    last_value = models.PositiveIntegerField(default=0)

    def __str__(self) -> str:
        return f"TaskNumberSequence@{self.last_value}"


class TaskHistory(UUIDModel):
    task = models.ForeignKey(
        TaskInstance, on_delete=models.CASCADE, related_name="task_history"
    )
    change_type = models.CharField(max_length=64)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="task_history_entries",
    )
    note = models.TextField(blank=True, default="")


class GovernanceHistory(UUIDModel):
    class Outcome(models.TextChoices):
        TRANSITIONED = "TRANSITIONED", "Transitioned"
        BLOCKED = "BLOCKED", "Blocked"
        CONFLICT = "CONFLICT", "Conflict"
        STALE = "STALE", "Stale"
        ACTION_CREATED = "ACTION_CREATED", "Action Created"
        EVALUATED = "EVALUATED", "Evaluated"

    task = models.ForeignKey(
        TaskInstance, on_delete=models.CASCADE, related_name="governance_history"
    )
    from_state = models.CharField(max_length=128, blank=True, default="")
    to_state = models.CharField(max_length=128, blank=True, default="")
    expected_revision = models.PositiveIntegerField(null=True, blank=True)
    resulting_revision = models.PositiveIntegerField(null=True, blank=True)
    outcome = models.CharField(max_length=32, choices=Outcome.choices)
    origin = models.CharField(max_length=64, default="system")
    details = models.JSONField(default=dict)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="governance_history_entries",
    )
