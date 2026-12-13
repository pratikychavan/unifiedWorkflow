from django.contrib import admin

from events.models import EventHistory, EventReceipt


admin.site.register(EventReceipt)
admin.site.register(EventHistory)
