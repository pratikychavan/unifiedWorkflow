from django.conf import settings
from django.db import models

from common.models import UUIDModel


class TaskTemplate(UUIDModel):
    name = models.CharField(max_length=255, unique=True)
    description = models.TextField(blank=True, default="")
    draft = models.JSONField(
        default=dict,
        help_text="Editable draft: {fields: [...], validations: {...}, metadata: {...}}",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_templates",
    )

    class Meta:
        permissions = [
            ("manage_task_templates", "Can create and publish task templates"),
        ]

    def __str__(self) -> str:
        return self.name


class TaskTemplateVersion(UUIDModel):
    template = models.ForeignKey(
        TaskTemplate, on_delete=models.CASCADE, related_name="versions"
    )
    version = models.PositiveIntegerField()
    snapshot = models.JSONField(
        help_text="Immutable published snapshot of fields/validations/metadata"
    )
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="published_template_versions",
    )
    published_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("template", "version")
        ordering = ["-version"]

    def __str__(self) -> str:
        return f"{self.template.name}@v{self.version}"


class GovernanceFlow(UUIDModel):
    name = models.CharField(max_length=255, unique=True)
    description = models.TextField(blank=True, default="")
    draft = models.JSONField(
        default=dict,
        help_text=(
            "Editable draft graph: {initial_state, states: [...], transitions: [...], "
            "event_definitions: [...]}"
        ),
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_flows",
    )

    class Meta:
        permissions = [
            ("manage_governance_flows", "Can create and publish governance flows"),
        ]

    def __str__(self) -> str:
        return self.name


class GovernanceFlowVersion(UUIDModel):
    flow = models.ForeignKey(
        GovernanceFlow, on_delete=models.CASCADE, related_name="versions"
    )
    version = models.PositiveIntegerField()
    snapshot = models.JSONField(help_text="Immutable published governance graph")
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="published_flow_versions",
    )
    published_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("flow", "version")
        ordering = ["-version"]

    def __str__(self) -> str:
        return f"{self.flow.name}@v{self.version}"

    @property
    def initial_state(self) -> str:
        return self.snapshot.get("initial_state", "")

    def get_state(self, state_key: str) -> dict | None:
        for state in self.snapshot.get("states", []):
            if state.get("key") == state_key:
                return state
        return None

    def outgoing_transitions(self, state_key: str) -> list[dict]:
        return [
            t
            for t in self.snapshot.get("transitions", [])
            if t.get("from_state") == state_key
        ]

    def is_terminal(self, state_key: str) -> bool:
        return len(self.outgoing_transitions(state_key)) == 0


class TemplateFlowLink(UUIDModel):
    template = models.ForeignKey(
        TaskTemplate, on_delete=models.CASCADE, related_name="flow_links"
    )
    flow = models.ForeignKey(
        GovernanceFlow, on_delete=models.CASCADE, related_name="template_links"
    )

    class Meta:
        unique_together = ("template", "flow")

    def __str__(self) -> str:
        return f"{self.template.name} <-> {self.flow.name}"
