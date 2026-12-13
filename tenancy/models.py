from django.db import models

from common.models import UUIDModel


class Tenant(UUIDModel):
    class Status(models.TextChoices):
        PROVISIONING = "PROVISIONING", "Provisioning"
        ACTIVE = "ACTIVE", "Active"
        SUSPENDED = "SUSPENDED", "Suspended"
        DELETED = "DELETED", "Deleted"

    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=64, unique=True)
    db_name = models.CharField(max_length=128, unique=True)
    status = models.CharField(
        max_length=32, choices=Status.choices, default=Status.PROVISIONING, db_index=True
    )

    class Meta:
        ordering = ["slug"]

    def __str__(self) -> str:
        return f"{self.slug} ({self.db_name})"


class Domain(UUIDModel):
    domain = models.CharField(max_length=255, unique=True)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="domains")
    is_primary = models.BooleanField(default=True)

    class Meta:
        ordering = ["domain"]

    def __str__(self) -> str:
        return self.domain
