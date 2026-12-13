from django.contrib import admin

from common.models import OutboxMessage


@admin.register(OutboxMessage)
class OutboxMessageAdmin(admin.ModelAdmin):
    list_display = ("id", "message_type", "status", "attempts", "created_at", "processed_at")
    list_filter = ("status", "message_type")
