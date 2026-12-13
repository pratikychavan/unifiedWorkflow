from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from common.rbac import user_can_manage_flows, user_can_manage_templates
from config.models import (
    GovernanceFlow,
    GovernanceFlowVersion,
    TaskTemplate,
    TaskTemplateVersion,
    TemplateFlowLink,
)
from config.serializers import (
    GovernanceFlowSerializer,
    GovernanceFlowVersionSerializer,
    TaskTemplateSerializer,
    TaskTemplateVersionSerializer,
    TemplateFlowLinkSerializer,
)
from config.services import publish_flow, publish_template


class TaskTemplateViewSet(viewsets.ModelViewSet):
    queryset = TaskTemplate.objects.all().order_by("name")
    serializer_class = TaskTemplateSerializer

    def _ensure_manage(self, request):
        if not user_can_manage_templates(request.user):
            raise PermissionDenied("Missing permission: manage task templates")

    def create(self, request, *args, **kwargs):
        self._ensure_manage(request)
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        self._ensure_manage(request)
        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        self._ensure_manage(request)
        return super().partial_update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        self._ensure_manage(request)
        return super().destroy(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        self._ensure_manage(request)
        template = self.get_object()
        version = publish_template(template, user=request.user)
        return Response(
            TaskTemplateVersionSerializer(version).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["get"])
    def versions(self, request, pk=None):
        template = self.get_object()
        qs = template.versions.all()
        return Response(TaskTemplateVersionSerializer(qs, many=True).data)


class GovernanceFlowViewSet(viewsets.ModelViewSet):
    queryset = GovernanceFlow.objects.all().order_by("name")
    serializer_class = GovernanceFlowSerializer

    def _ensure_manage(self, request):
        if not user_can_manage_flows(request.user):
            raise PermissionDenied("Missing permission: manage governance flows")

    def create(self, request, *args, **kwargs):
        self._ensure_manage(request)
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        self._ensure_manage(request)
        return super().update(request, *args, **kwargs)

    def partial_update(self, request, *args, **kwargs):
        self._ensure_manage(request)
        return super().partial_update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        self._ensure_manage(request)
        return super().destroy(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        self._ensure_manage(request)
        flow = self.get_object()
        version = publish_flow(flow, user=request.user)
        return Response(
            GovernanceFlowVersionSerializer(version).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["get"])
    def versions(self, request, pk=None):
        flow = self.get_object()
        qs = flow.versions.all()
        return Response(GovernanceFlowVersionSerializer(qs, many=True).data)


class TemplateFlowLinkViewSet(viewsets.ModelViewSet):
    queryset = TemplateFlowLink.objects.select_related("template", "flow").all()
    serializer_class = TemplateFlowLinkSerializer
    http_method_names = ["get", "post", "delete", "head", "options"]


class TaskTemplateVersionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = TaskTemplateVersion.objects.select_related("template").all()
    serializer_class = TaskTemplateVersionSerializer


class GovernanceFlowVersionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = GovernanceFlowVersion.objects.select_related("flow").all()
    serializer_class = GovernanceFlowVersionSerializer
