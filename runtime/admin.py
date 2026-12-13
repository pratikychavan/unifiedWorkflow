from django.contrib import admin

from runtime.models import IdeSession, RuntimeArtifact, RuntimeJob, UdfPackage


@admin.register(UdfPackage)
class UdfPackageAdmin(admin.ModelAdmin):
    list_display = ("key", "name", "language", "source_kind", "updated_at")
    search_fields = ("key", "name")
    list_filter = ("source_kind", "language")


@admin.register(RuntimeJob)
class RuntimeJobAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "package_key",
        "status",
        "execution_id",
        "tenant_slug",
        "created_at",
    )
    list_filter = ("status",)
    search_fields = ("package_key", "correlation_token", "execution_id")


@admin.register(RuntimeArtifact)
class RuntimeArtifactAdmin(admin.ModelAdmin):
    list_display = ("name", "job", "media_type", "size_bytes")


@admin.register(IdeSession)
class IdeSessionAdmin(admin.ModelAdmin):
    list_display = (
        "package_key",
        "tenant_slug",
        "status",
        "host_label",
        "last_active_at",
    )
    list_filter = ("status",)
    search_fields = ("package_key", "tenant_slug", "container_name")
