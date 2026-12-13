from django.contrib import admin
from django.shortcuts import redirect
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from common.views import health
from config.views import (
    GovernanceFlowVersionViewSet,
    GovernanceFlowViewSet,
    TaskTemplateVersionViewSet,
    TaskTemplateViewSet,
    TemplateFlowLinkViewSet,
)
from events.views import EventIngestView, EventReceiptViewSet
from executions.views import PipelineExecutionViewSet
from hitl.views import GovernanceActionViewSet
from tasks.views import TaskInstanceViewSet

router = DefaultRouter()
router.register(r"templates", TaskTemplateViewSet, basename="template")
router.register(r"template-versions", TaskTemplateVersionViewSet, basename="template-version")
router.register(r"flows", GovernanceFlowViewSet, basename="flow")
router.register(r"flow-versions", GovernanceFlowVersionViewSet, basename="flow-version")
router.register(r"template-flow-links", TemplateFlowLinkViewSet, basename="template-flow-link")
router.register(r"tasks", TaskInstanceViewSet, basename="task")
router.register(r"executions", PipelineExecutionViewSet, basename="execution")
router.register(r"actions", GovernanceActionViewSet, basename="action")
router.register(r"event-receipts", EventReceiptViewSet, basename="event-receipt")

urlpatterns = [
    path("", lambda request: redirect("ui:my_task_list")),
    path("admin/", admin.site.urls),
    path("health/", health, name="health"),
    path("ui/", include("ui.urls")),
    path("api/", include(router.urls)),
    path("api/events/", EventIngestView.as_view(), name="event-ingest"),
    path("api-auth/", include("rest_framework.urls")),
]

handler403 = "ui.views.errors.permission_denied"
