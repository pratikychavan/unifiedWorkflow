from django.contrib import admin

from executions.models import ExecutionHistory, PipelineExecution


admin.site.register(PipelineExecution)
admin.site.register(ExecutionHistory)
