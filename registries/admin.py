from django.contrib import admin

from registries.models import DataAsset, ModelAsset


@admin.register(DataAsset)
class DataAssetAdmin(admin.ModelAdmin):
    list_display = ("key", "name", "media_type", "updated_at")
    search_fields = ("key", "name")


@admin.register(ModelAsset)
class ModelAssetAdmin(admin.ModelAdmin):
    list_display = ("key", "name", "version", "stage", "framework", "updated_at")
    search_fields = ("key", "name")
