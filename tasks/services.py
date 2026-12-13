from __future__ import annotations

from copy import deepcopy

from django.db.models import F

from common.exceptions import ValidationFailedError
from common.rbac import resolve_role_assignee
from config.models import GovernanceFlowVersion, TaskTemplateVersion
from executions.services import maybe_run_state_pipeline
from tasks.models import GovernanceHistory, TaskHistory, TaskInstance, TaskNumberSequence
from tasks.transitions import commit_transition
from tenancy.db import tenant_atomic


def allocate_task_number() -> tuple[int, str]:
    """Return (task_number, display_id) under row lock (caller must be in tenant_atomic)."""
    seq, _ = TaskNumberSequence.objects.select_for_update().get_or_create(
        pk=1, defaults={"last_value": 0}
    )
    TaskNumberSequence.objects.filter(pk=1).update(last_value=F("last_value") + 1)
    seq.refresh_from_db()
    number = seq.last_value
    return number, f"TASK-{number:05d}"


def default_task_title(template_version: TaskTemplateVersion, data: dict) -> str:
    template_name = template_version.template.name
    model_name = (data or {}).get("model_name")
    if isinstance(model_name, str) and model_name.strip():
        return f"{template_name}: {model_name.strip()}"
    return template_name


def _validate_task_data(template_snapshot: dict, data: dict) -> dict:
    data = deepcopy(data or {})
    fields = template_snapshot.get("fields", [])
    field_map = {f["name"]: f for f in fields}
    for name, field in field_map.items():
        if field.get("required") and (name not in data or data[name] in (None, "")):
            raise ValidationFailedError(f"Missing required field: {name}")
        if name in data and field.get("type") == "number":
            if not isinstance(data[name], (int, float)):
                raise ValidationFailedError(f"Field {name} must be a number")
        if name in data and field.get("type") == "string":
            if not isinstance(data[name], str):
                raise ValidationFailedError(f"Field {name} must be a string")
        if name in data and field.get("type") == "boolean":
            if not isinstance(data[name], bool):
                raise ValidationFailedError(f"Field {name} must be a boolean")
    # Strip unknown keys except _stub for testing
    allowed = set(field_map) | {"_stub"}
    return {k: v for k, v in data.items() if k in allowed}


def create_task(
    *,
    template_version: TaskTemplateVersion,
    flow_version: GovernanceFlowVersion,
    data: dict,
    user=None,
    title: str | None = None,
    assignee=None,
) -> TaskInstance:
    # Flow is chosen at task creation (or later); no template–flow link required.
    validated = _validate_task_data(template_version.snapshot, data)
    initial = flow_version.initial_state
    if not initial:
        raise ValidationFailedError("Flow version has no initial_state")

    with tenant_atomic():
        task_number, display_id = allocate_task_number()
        resolved_title = (title or "").strip() or default_task_title(
            template_version, validated
        )
        reporter = user if getattr(user, "is_authenticated", False) else None
        if assignee is None:
            assignee = reporter

        task = TaskInstance.objects.create(
            task_number=task_number,
            display_id=display_id,
            title=resolved_title,
            template_version=template_version,
            flow_version=flow_version,
            data=validated,
            current_state_key=initial,
            state_revision=1,
            created_by=reporter,
            assignee=assignee,
        )
        TaskHistory.objects.create(
            task=task,
            change_type="CREATED",
            after={
                "data": validated,
                "state": initial,
                "title": resolved_title,
                "assignee_id": str(assignee.id) if assignee else None,
                "reporter_id": str(reporter.id) if reporter else None,
            },
            actor=reporter,
        )
        GovernanceHistory.objects.create(
            task=task,
            from_state="",
            to_state=initial,
            resulting_revision=1,
            outcome=GovernanceHistory.Outcome.TRANSITIONED,
            origin="task.create",
            actor=user if getattr(user, "is_authenticated", False) else None,
            details={"initial": True},
        )

        apply_state_role_assignment(task, actor=reporter)
        maybe_run_state_pipeline(task, trigger_source="STATE_ENTRY", actor=user)
        task.refresh_from_db()
        return task


def assign_task(task: TaskInstance, *, assignee, user=None) -> TaskInstance:
    before = {"assignee_id": str(task.assignee_id) if task.assignee_id else None}
    task.assignee = assignee
    task.save(update_fields=["assignee", "updated_at"])
    TaskHistory.objects.create(
        task=task,
        change_type="ASSIGNEE_UPDATED",
        before=before,
        after={"assignee_id": str(assignee.id) if assignee else None},
        actor=user if getattr(user, "is_authenticated", False) else None,
    )
    return task


def apply_state_role_assignment(task: TaskInstance, *, actor=None) -> TaskInstance:
    """
    If the current flow state declares assign_role (Admin/Developer/Validator),
    reassign the task to a matching user.
    """
    state_cfg = task.flow_version.get_state(task.current_state_key) or {}
    role = (state_cfg.get("assign_role") or "").strip()
    if not role:
        return task
    assignee = resolve_role_assignee(
        role,
        current_assignee=task.assignee,
        reporter=task.created_by,
    )
    if assignee is None:
        return task
    if task.assignee_id == assignee.id:
        return task
    return assign_task(task, assignee=assignee, user=actor)


def patch_task_data(task: TaskInstance, data: dict, *, user=None) -> TaskInstance:
    if task.is_terminal:
        raise ValidationFailedError("Cannot modify data on a terminal task")
    merged = {**(task.data or {}), **(data or {})}
    validated = _validate_task_data(task.template_version.snapshot, merged)
    before = task.data
    task.data = validated
    task.save(update_fields=["data", "updated_at"])
    TaskHistory.objects.create(
        task=task,
        change_type="DATA_UPDATED",
        before=before,
        after=validated,
        actor=user if getattr(user, "is_authenticated", False) else None,
    )
    return task


def manual_transition(
    task: TaskInstance,
    *,
    to_state: str,
    expected_revision: int,
    user=None,
    note: str = "",
) -> TaskInstance:
    flow = task.flow_version
    candidates = [
        t
        for t in flow.outgoing_transitions(task.current_state_key)
        if t.get("to_state") == to_state
    ]
    if not candidates:
        raise ValidationFailedError(
            f"No transition from {task.current_state_key} to {to_state}"
        )
    # Prefer MANUAL_ONLY / HUMAN_REVIEW edges for explicit manual; allow AUTOMATIC too
    # if permissions permit (manual override of an auto edge).
    return commit_transition(
        task,
        to_state=to_state,
        expected_revision=expected_revision,
        origin="manual",
        actor=user,
        details={"note": note, "manual": True},
        trigger_state_entry=True,
    )
