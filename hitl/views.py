from django.contrib.auth import get_user_model
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from hitl.models import GovernanceAction
from hitl.serializers import (
    GovernanceActionSerializer,
    ReassignSerializer,
    SubmitDecisionSerializer,
)
from hitl.services import reassign_action, submit_decision

User = get_user_model()


class GovernanceActionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = GovernanceAction.objects.select_related("task", "assignee").all()
    serializer_class = GovernanceActionSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        mine = self.request.query_params.get("mine")
        status_filter = self.request.query_params.get("status")
        task_id = self.request.query_params.get("task")
        if mine in {"1", "true", "yes"}:
            qs = qs.filter(assignee=self.request.user)
        if status_filter:
            qs = qs.filter(status=status_filter)
        if task_id:
            qs = qs.filter(task_id=task_id)
        return qs

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        action_obj = self.get_object()
        ser = SubmitDecisionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        result = submit_decision(
            action_obj,
            decision=ser.validated_data["decision"],
            expected_action_revision=ser.validated_data["expected_action_revision"],
            expected_task_revision=ser.validated_data["expected_task_revision"],
            user=request.user,
            comments=ser.validated_data.get("comments", ""),
        )
        return Response(
            {
                "outcome": result["outcome"],
                "action": GovernanceActionSerializer(result["action"]).data,
            }
        )

    @action(detail=True, methods=["post"])
    def reassign(self, request, pk=None):
        action_obj = self.get_object()
        ser = ReassignSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        assignee = User.objects.get(pk=ser.validated_data["assignee_id"])
        action_obj = reassign_action(action_obj, assignee, actor=request.user)
        return Response(GovernanceActionSerializer(action_obj).data)
