from __future__ import annotations

import uuid

from django.conf import settings
from django.utils import timezone

from tenancy.db import tenant_atomic

from common.exceptions import ValidationFailedError
from common.outbox import enqueue
from common.pathing import apply_mapping
from decisions.services import evaluate_and_act, latest_validated_outputs
from executions.models import ExecutionHistory, PipelineExecution
from executions.validation import validate_outputs
from integrations.pipeline import get_pipeline_client
from tasks.bindings import (
    apply_output_field_map,
    evaluate_auto_transitions,
    get_state_binding,
    unwrap_output_value,
)
from tasks.models import TaskInstance


def _outputs_for_mapping(task: TaskInstance) -> dict:
    """Prior UDF outputs with rich media unwrapped for path resolution."""
    raw = latest_validated_outputs(task)
    return {
        state_key: {
            key: unwrap_output_value(value) for key, value in (outs or {}).items()
        }
        for state_key, outs in raw.items()
    }


def _build_mapping_context(task: TaskInstance, event_payload: dict | None = None) -> dict:
    return {
        "task": {"data": task.data or {}},
        "outputs": _outputs_for_mapping(task),
        "event": {"payload": event_payload or {}},
        "meta": {
            "current_state": task.current_state_key,
            "revision": task.state_revision,
        },
    }


def user_can_execute_pipeline(user, state_cfg: dict) -> bool:
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False):
        return True
    roles = state_cfg.get("pipeline_execute_roles") or ["pipeline.execute"]
    user_perms = set(user.get_all_permissions())
    group_names = set(user.groups.values_list("name", flat=True))
    for role in roles:
        if role in group_names or role in user_perms or role == "pipeline.execute":
            return True
    return False


def flow_state_udf_key(state_cfg: dict) -> str:
    """UDF attached on the flow state (legacy key name: pipeline)."""
    return (state_cfg.get("udf") or state_cfg.get("pipeline") or "").strip()


def resolve_udf_ref(task: TaskInstance, state_cfg: dict) -> str:
    binding = get_state_binding(task)
    return (binding.get("udf_key") or flow_state_udf_key(state_cfg) or "").strip()


def _use_async_runtime() -> bool:
    client_path = getattr(settings, "PIPELINE_CLIENT", "") or ""
    if "StubPipelineClient" in client_path:
        return False
    return getattr(settings, "USE_RUNTIME_QUEUE", True)


def _apply_success_side_effects(
    task: TaskInstance,
    execution: PipelineExecution,
    outputs: dict,
    *,
    actor=None,
    evaluate_after: bool = True,
    trigger_source: str = "",
) -> None:
    binding = get_state_binding(task)
    apply_output_field_map(
        task,
        outputs or {},
        binding.get("output_field_map") or {},
        actor=actor,
    )
    task.refresh_from_db()

    if evaluate_after:
        auto = evaluate_auto_transitions(
            task,
            outputs or {},
            binding.get("auto_transitions") or [],
            actor=actor,
        )
        if auto and auto.get("outcome") in {"TRANSITIONED", "CONFLICT"}:
            task.refresh_from_db()
        else:
            evaluate_and_act(
                task, origin=f"execution:{trigger_source or execution.trigger_source}", actor=actor
            )
            task.refresh_from_db()


def complete_pipeline_execution(
    execution_id: uuid.UUID | str,
    *,
    outputs: dict | None = None,
    error: str = "",
    success: bool = True,
    actor=None,
    evaluate_after: bool = True,
) -> PipelineExecution:
    """Idempotent completion path used by the runtime worker relay."""
    with tenant_atomic():
        return _complete_pipeline_execution_locked(
            execution_id,
            outputs=outputs,
            error=error,
            success=success,
            actor=actor,
            evaluate_after=evaluate_after,
        )


def _complete_pipeline_execution_locked(
    execution_id: uuid.UUID | str,
    *,
    outputs: dict | None = None,
    error: str = "",
    success: bool = True,
    actor=None,
    evaluate_after: bool = True,
) -> PipelineExecution:
    execution = (
        PipelineExecution.objects.select_for_update()
        .select_related("task", "task__flow_version")
        .get(pk=execution_id)
    )
    # Already finished — ignore duplicate relays
    if execution.status in {
        PipelineExecution.Status.COMPLETED,
        PipelineExecution.Status.FAILED,
        PipelineExecution.Status.VALIDATION_FAILED,
    }:
        return execution

    task = execution.task
    state_cfg = task.flow_version.get_state(execution.state_key) or {}
    binding = get_state_binding(task)

    if not success:
        execution.status = PipelineExecution.Status.FAILED
        execution.error = error or "runtime failure"
        execution.completed_at = timezone.now()
        execution.save()
        ExecutionHistory.objects.create(
            task=task,
            execution=execution,
            event="FAILED",
            details={"error": execution.error},
        )
        enqueue(
            "pipeline.failed",
            {
                "task_id": str(task.id),
                "execution_id": str(execution.id),
                "state": execution.state_key,
                "error": execution.error,
            },
        )
        failure_policy = state_cfg.get("failure_policy") or {}
        if failure_policy.get("create_governance_action"):
            from hitl.models import GovernanceAction

            GovernanceAction.objects.create(
                task=task,
                state_key=execution.state_key,
                title=f"UDF failed in {execution.state_key}",
                description=execution.error,
                assignee_id=failure_policy.get("assignee_id"),
            )
        return execution

    outputs = outputs or {}
    contract = state_cfg.get("output_contract") or {}
    # Declared contracts are advisory when empty/required missing; only enforce
    # when the flow explicitly lists required keys.
    required = contract.get("required") or []
    if required:
        validation = validate_outputs(outputs, contract)
    else:
        validation = {"valid": True, "errors": []}

    execution.outputs = outputs
    execution.validation_result = validation
    execution.completed_at = timezone.now()

    if not validation["valid"]:
        execution.status = PipelineExecution.Status.VALIDATION_FAILED
        execution.error = "; ".join(validation["errors"])
        execution.save()
        ExecutionHistory.objects.create(
            task=task,
            execution=execution,
            event="VALIDATION_FAILED",
            details=validation,
        )
        return execution

    execution.status = PipelineExecution.Status.COMPLETED
    execution.error = ""
    execution.save()
    ExecutionHistory.objects.create(
        task=task,
        execution=execution,
        event="COMPLETED",
        details={"outputs_keys": list(outputs.keys())},
    )
    _apply_success_side_effects(
        task,
        execution,
        outputs,
        actor=actor or execution.triggered_by,
        evaluate_after=evaluate_after,
        trigger_source=execution.trigger_source,
    )
    return execution


def start_pipeline_execution(
    task: TaskInstance,
    *,
    trigger_source: str,
    actor=None,
    event_payload: dict | None = None,
    evaluate_after: bool = True,
    force: bool = False,
) -> PipelineExecution:
    with tenant_atomic():
        state_cfg = task.flow_version.get_state(task.current_state_key)
        if not state_cfg:
            raise ValidationFailedError(f"Unknown state: {task.current_state_key}")

        binding = get_state_binding(task)
        udf_ref = resolve_udf_ref(task, state_cfg)
        if not udf_ref and not force:
            raise ValidationFailedError(
                f"State {task.current_state_key} has no UDF attached "
                "(set one on the task page or in the flow state)"
            )

        context = _build_mapping_context(task, event_payload)
        input_snapshot = apply_mapping(state_cfg.get("input_mapping") or {}, context)
        binding_inputs = apply_mapping(binding.get("input_mapping") or {}, context)
        input_snapshot.update(binding_inputs)
        if "_stub" in (task.data or {}):
            input_snapshot["_stub"] = task.data["_stub"]

        execution = PipelineExecution.objects.create(
            task=task,
            state_key=task.current_state_key,
            pipeline_ref=udf_ref or "",
            status=PipelineExecution.Status.RUNNING,
            trigger_source=trigger_source,
            input_snapshot=input_snapshot,
            triggered_by=actor if getattr(actor, "is_authenticated", False) else None,
            started_at=timezone.now(),
        )
        ExecutionHistory.objects.create(
            task=task,
            execution=execution,
            event="STARTED",
            details={
                "trigger_source": trigger_source,
                "udf_ref": udf_ref,
                "task_binding": bool(binding.get("udf_key")),
                "async": _use_async_runtime(),
            },
        )

        if _use_async_runtime():
            from runtime.services import enqueue_runtime_job

            enqueue_runtime_job(
                execution_id=execution.id,
                package_key=udf_ref or "noop",
                inputs=input_snapshot,
            )
            return execution

        client = get_pipeline_client()
        result = client.execute(
            udf_ref or "noop",
            input_snapshot,
            context={"task_id": str(task.id), "state": task.current_state_key},
        )
        return _complete_pipeline_execution_locked(
            execution.id,
            outputs=result.outputs,
            error=result.error,
            success=result.success,
            actor=actor,
            evaluate_after=evaluate_after,
        )


def maybe_run_state_pipeline(
    task: TaskInstance,
    *,
    trigger_source: str = "STATE_ENTRY",
    actor=None,
    event_payload: dict | None = None,
) -> PipelineExecution | None:
    state_cfg = task.flow_version.get_state(task.current_state_key)
    if not state_cfg:
        return None
    mode = state_cfg.get("execution_mode", "MANUAL")
    udf_ref = resolve_udf_ref(task, state_cfg)

    if mode == "AUTOMATIC":
        if udf_ref:
            return start_pipeline_execution(
                task,
                trigger_source=trigger_source,
                actor=actor,
                event_payload=event_payload,
                evaluate_after=True,
            )
        evaluate_and_act(
            task, origin=f"state_entry:{task.current_state_key}", actor=actor
        )
        return None

    if trigger_source == "STATE_ENTRY":
        evaluate_and_act(
            task, origin=f"state_entry:{task.current_state_key}", actor=actor
        )
    return None


def retry_execution(task: TaskInstance, *, actor=None) -> PipelineExecution:
    state_cfg = task.flow_version.get_state(task.current_state_key) or {}
    if not user_can_execute_pipeline(actor, state_cfg):
        raise ValidationFailedError("Not permitted to retry UDF execution")
    return start_pipeline_execution(
        task,
        trigger_source=PipelineExecution.TriggerSource.RETRY,
        actor=actor,
        evaluate_after=True,
    )
