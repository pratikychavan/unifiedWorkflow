from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from executions.models import PipelineExecution
from executions.serializers import PipelineExecutionSerializer
from executions.services import retry_execution, start_pipeline_execution
from tasks.models import TaskInstance


class PipelineExecutionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = PipelineExecution.objects.select_related("task").all()
    serializer_class = PipelineExecutionSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        task_id = self.request.query_params.get("task")
        if task_id:
            qs = qs.filter(task_id=task_id)
        return qs

    @action(detail=False, methods=["post"], url_path="trigger")
    def trigger(self, request):
        task_id = request.data.get("task_id")
        try:
            task = TaskInstance.objects.get(pk=task_id)
        except TaskInstance.DoesNotExist:
            return Response({"detail": "Task not found"}, status=status.HTTP_404_NOT_FOUND)
        execution = start_pipeline_execution(
            task,
            trigger_source=PipelineExecution.TriggerSource.MANUAL,
            actor=request.user,
            evaluate_after=True,
        )
        return Response(
            PipelineExecutionSerializer(execution).data, status=status.HTTP_201_CREATED
        )

    @action(detail=False, methods=["post"], url_path="retry")
    def retry(self, request):
        task_id = request.data.get("task_id")
        try:
            task = TaskInstance.objects.get(pk=task_id)
        except TaskInstance.DoesNotExist:
            return Response({"detail": "Task not found"}, status=status.HTTP_404_NOT_FOUND)
        execution = retry_execution(task, actor=request.user)
        return Response(
            PipelineExecutionSerializer(execution).data, status=status.HTTP_201_CREATED
        )
