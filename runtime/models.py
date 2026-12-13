from django.conf import settings
from django.db import models

from common.models import UUIDModel


class OutputMediaType(models.TextChoices):
    STRING = "string", "Text"
    NUMBER = "number", "Number"
    BOOLEAN = "boolean", "Boolean"
    JSON = "json", "JSON"
    IMAGE = "image", "Image"
    HTML = "html", "HTML"
    FILE = "file", "File"


class UdfPackage(UUIDModel):
    """Executable UDF package — catalog entry and run source of truth."""

    class SourceKind(models.TextChoices):
        INLINE = "inline", "Inline"
        GIT = "git", "Git"
        UPLOAD = "upload", "Upload"

    key = models.SlugField(max_length=128, unique=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    language = models.CharField(max_length=64, default="python", blank=True)
    entrypoint = models.CharField(max_length=255, default="main.py")
    source_kind = models.CharField(
        max_length=16, choices=SourceKind.choices, default=SourceKind.INLINE
    )
    # Inline source (Python module that prints JSON outputs to stdout)
    source_code = models.TextField(
        blank=True,
        default=(
            "# UDF package\n"
            "import json, sys\n"
            "def run(inputs):\n"
            "    return {\"echo\": inputs}\n"
            "if __name__ == \"__main__\":\n"
            "    inputs = json.load(sys.stdin)\n"
            "    json.dump(run(inputs), sys.stdout)\n"
        ),
    )
    git_url = models.CharField(max_length=512, blank=True, default="")
    git_ref = models.CharField(max_length=128, blank=True, default="main")
    archive_path = models.CharField(max_length=512, blank=True, default="")
    # Optional declared hints for UI; not required for mapping
    outputs = models.JSONField(default=list, blank=True)
    # Observed keys/types from successful runs (dynamic schema)
    output_schema = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_udf_packages",
    )

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.key})"


class RuntimeJob(UUIDModel):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RUNNING = "RUNNING", "Running"
        COMPLETED = "COMPLETED", "Completed"
        FAILED = "FAILED", "Failed"

    execution_id = models.UUIDField(db_index=True)
    package = models.ForeignKey(
        UdfPackage, on_delete=models.SET_NULL, null=True, blank=True, related_name="jobs"
    )
    package_key = models.CharField(max_length=128, blank=True, default="")
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    correlation_token = models.CharField(max_length=64, unique=True, db_index=True)
    workspace_path = models.CharField(max_length=512, blank=True, default="")
    input_snapshot = models.JSONField(default=dict, blank=True)
    outputs = models.JSONField(default=dict, blank=True)
    error = models.TextField(blank=True, default="")
    # Audit: exact entrypoint source executed for this job (immutable after complete)
    source_entrypoint = models.CharField(max_length=255, blank=True, default="")
    source_git_sha = models.CharField(max_length=64, blank=True, default="")
    source_snapshot = models.TextField(blank=True, default="")
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    # Tenant slug denormalized for worker logs (DB is already tenant-scoped)
    tenant_slug = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"RuntimeJob:{self.id}:{self.status}"


class RuntimeArtifact(UUIDModel):
    job = models.ForeignKey(RuntimeJob, on_delete=models.CASCADE, related_name="artifacts")
    name = models.CharField(max_length=255)
    media_type = models.CharField(max_length=64, blank=True, default="application/octet-stream")
    relative_path = models.CharField(max_length=512)
    size_bytes = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["name"]


class IdeSession(UUIDModel):
    """One code-server container per UDF package (tenant-scoped)."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RUNNING = "RUNNING", "Running"
        STOPPING = "STOPPING", "Stopping"
        STOPPED = "STOPPED", "Stopped"
        ERROR = "ERROR", "Error"

    package = models.ForeignKey(
        UdfPackage, on_delete=models.CASCADE, related_name="ide_sessions"
    )
    package_key = models.CharField(max_length=128, db_index=True)
    tenant_slug = models.CharField(max_length=64, db_index=True)
    container_id = models.CharField(max_length=128, blank=True, default="")
    container_name = models.CharField(max_length=255, blank=True, default="")
    host_label = models.CharField(max_length=255, blank=True, default="")
    public_url = models.CharField(max_length=512, blank=True, default="")
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    password_hint = models.CharField(max_length=64, blank=True, default="")
    error = models.TextField(blank=True, default="")
    last_active_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["tenant_slug", "package_key"],
                condition=models.Q(status__in=["PENDING", "RUNNING"]),
                name="uniq_active_ide_session_per_package",
            )
        ]

    def __str__(self) -> str:
        return f"IdeSession:{self.tenant_slug}/{self.package_key}:{self.status}"

