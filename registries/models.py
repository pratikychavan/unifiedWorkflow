from django.conf import settings
from django.db import models

from common.models import UUIDModel


class DataAsset(UUIDModel):
    """Entry in the Data Registry."""

    key = models.SlugField(max_length=128, unique=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    media_type = models.CharField(
        max_length=64,
        default="table",
        help_text="table | file | stream | api | other",
    )
    schema = models.JSONField(
        default=dict,
        blank=True,
        help_text="Optional field schema / column definitions",
    )
    location = models.CharField(
        max_length=512,
        blank=True,
        default="",
        help_text="URI, path, or connection reference",
    )
    tags = models.JSONField(default=list, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_data_assets",
    )

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "data assets"

    def __str__(self) -> str:
        return f"{self.name} ({self.key})"


class ModelAsset(UUIDModel):
    """Entry in the Model Registry."""

    key = models.SlugField(max_length=128, unique=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    framework = models.CharField(max_length=64, blank=True, default="")
    version = models.CharField(max_length=64, blank=True, default="1.0")
    stage = models.CharField(
        max_length=64,
        default="draft",
        help_text="draft | staging | production | retired",
    )
    artifact_uri = models.CharField(max_length=512, blank=True, default="")
    metrics = models.JSONField(default=dict, blank=True)
    tags = models.JSONField(default=list, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="created_model_assets",
    )

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name}@{self.version} ({self.key})"
