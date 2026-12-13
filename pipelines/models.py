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


class UserDefinedFunction(UUIDModel):
    """Placeholder UDF definition (not executed natively in MVP)."""

    key = models.SlugField(max_length=128, unique=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    language = models.CharField(max_length=64, default="python", blank=True)
    placeholder_code = models.TextField(
        blank=True,
        default="# Placeholder UDF\ndef run(inputs):\n    return {}",
    )
    # outputs: [{name, media_type, description, placeholder, filename, mime_type}]
    outputs = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_udfs",
    )

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.key})"


# Pipeline catalog removed — flow states and task bindings attach UDFs directly.
