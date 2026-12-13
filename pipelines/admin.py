from django.contrib import admin

from pipelines.models import UserDefinedFunction


@admin.register(UserDefinedFunction)
class UserDefinedFunctionAdmin(admin.ModelAdmin):
    list_display = ("key", "name", "language", "updated_at")
    search_fields = ("key", "name")
