from django.contrib import admin

from tasks.models import GovernanceHistory, TaskHistory, TaskInstance


admin.site.register(TaskInstance)
admin.site.register(TaskHistory)
admin.site.register(GovernanceHistory)
