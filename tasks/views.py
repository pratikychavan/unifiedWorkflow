from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from tasks.models import TaskInstance
from tasks.serializers import (
    GovernanceHistorySerializer,
    ManualTransitionSerializer,
    TaskCreateSerializer,
    TaskDataPatchSerializer,
    TaskHistorySerializer,
    TaskInstanceSerializer,
)
from tasks.services import assign_task, create_task, manual_transition, patch_task_data


class TaskInstanceViewSet(viewsets.ModelViewSet):
    queryset = TaskInstance.objects.select_related(
        "template_version__template",
        "flow_version__flow",
        "created_by",
        "assignee",
    ).all()
    serializer_class = TaskInstanceSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    def create(self, request, *args, **kwargs):
        ser = TaskCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        task = create_task(
            template_version=ser.validated_data["template_version"],
            flow_version=ser.validated_data["flow_version"],
            data=ser.validated_data.get("data") or {},
            user=request.user,
            title=ser.validated_data.get("title") or "",
            assignee=ser.validated_data.get("assignee"),
        )
        return Response(TaskInstanceSerializer(task).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        task = self.get_object()
        if "assignee" in request.data or "assignee_id" in request.data:
            assignee_id = request.data.get("assignee_id", request.data.get("assignee"))
            assignee = None
            if assignee_id not in (None, ""):
                from django.contrib.auth import get_user_model

                User = get_user_model()
                try:
                    assignee = User.objects.get(pk=assignee_id, is_active=True)
                except User.DoesNotExist:
                    return Response(
                        {"assignee": "Not found"}, status=status.HTTP_400_BAD_REQUEST
                    )
            task = assign_task(task, assignee=assignee, user=request.user)
            if "data" not in request.data:
                return Response(TaskInstanceSerializer(task).data)
        if "data" in request.data:
            ser = TaskDataPatchSerializer(data=request.data)
            ser.is_valid(raise_exception=True)
            task = patch_task_data(task, ser.validated_data["data"], user=request.user)
            return Response(TaskInstanceSerializer(task).data)
        return Response(TaskInstanceSerializer(task).data)

    @action(detail=True, methods=["post"], url_path="transitions")
    def transitions(self, request, pk=None):
        task = self.get_object()
        ser = ManualTransitionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        task = manual_transition(
            task,
            to_state=ser.validated_data["to_state"],
            expected_revision=ser.validated_data["expected_revision"],
            user=request.user,
            note=ser.validated_data.get("note", ""),
        )
        return Response(TaskInstanceSerializer(task).data)

    @action(detail=True, methods=["get"], url_path="history/task")
    def task_history(self, request, pk=None):
        task = self.get_object()
        return Response(TaskHistorySerializer(task.task_history.all(), many=True).data)

    @action(detail=True, methods=["get"], url_path="history/governance")
    def governance_history(self, request, pk=None):
        task = self.get_object()
        return Response(
            GovernanceHistorySerializer(task.governance_history.all(), many=True).data
        )
