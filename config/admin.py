from django.contrib import admin

from config.models import (
    GovernanceFlow,
    GovernanceFlowVersion,
    TaskTemplate,
    TaskTemplateVersion,
    TemplateFlowLink,
)


admin.site.register(TaskTemplate)
admin.site.register(TaskTemplateVersion)
admin.site.register(GovernanceFlow)
admin.site.register(GovernanceFlowVersion)
admin.site.register(TemplateFlowLink)
