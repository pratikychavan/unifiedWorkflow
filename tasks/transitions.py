from __future__ import annotations

from django.db.models import F

from common.exceptions import StaleRevisionError, ValidationFailedError
from common.outbox import enqueue
from tasks.models import GovernanceHistory, TaskInstance
from tenancy.db import tenant_atomic


def commit_transition(
    task: TaskInstance,
    *,
    to_state: str,
    expected_revision: int,
    origin: str,
    actor=None,
    details: dict | None = None,
    trigger_state_entry: bool = True,
) -> TaskInstance:
    """Atomically commit a state transition under optimistic concurrency."""
    with tenant_atomic():
        return _commit_transition_locked(
            task,
            to_state=to_state,
            expected_revision=expected_revision,
            origin=origin,
            actor=actor,
            details=details,
            trigger_state_entry=trigger_state_entry,
        )


def _commit_transition_locked(
    task: TaskInstance,
    *,
    to_state: str,
    expected_revision: int,
    origin: str,
    actor=None,
    details: dict | None = None,
    trigger_state_entry: bool = True,
) -> TaskInstance:
    flow = task.flow_version
    if flow.get_state(to_state) is None:
        raise ValidationFailedError(f"Unknown destination state: {to_state}")

    # Allow any configured edge from current state; callers enforce mode rules.
    allowed_destinations = {
        t.get("to_state") for t in flow.outgoing_transitions(task.current_state_key)
    }
    if to_state not in allowed_destinations and task.current_state_key != to_state:
        # Same-state no-op not allowed via this path
        raise ValidationFailedError(
            f"No transition from {task.current_state_key} to {to_state}",
            {"allowed": list(allowed_destinations)},
        )

    from_state = task.current_state_key
    updated = (
        TaskInstance.objects.filter(pk=task.pk, state_revision=expected_revision)
        .update(
            current_state_key=to_state,
            state_revision=F("state_revision") + 1,
        )
    )
    if updated != 1:
        task.refresh_from_db()
        GovernanceHistory.objects.create(
            task=task,
            from_state=from_state,
            to_state=to_state,
            expected_revision=expected_revision,
            outcome=GovernanceHistory.Outcome.STALE,
            origin=origin,
            actor=actor,
            details=details or {},
        )
        raise StaleRevisionError(
            current_state=task.current_state_key,
            current_revision=task.state_revision,
        )

    task.refresh_from_db()
    GovernanceHistory.objects.create(
        task=task,
        from_state=from_state,
        to_state=to_state,
        expected_revision=expected_revision,
        resulting_revision=task.state_revision,
        outcome=GovernanceHistory.Outcome.TRANSITIONED,
        origin=origin,
        actor=actor,
        details=details or {},
    )
    enqueue(
        "transition.committed",
        {
            "task_id": str(task.id),
            "from_state": from_state,
            "to_state": to_state,
            "revision": task.state_revision,
            "origin": origin,
        },
    )

    # Role handoff (e.g. Ingestion → Validation assigns Validator) before pipelines.
    from tasks.services import apply_state_role_assignment

    apply_state_role_assignment(task, actor=actor)
    task.refresh_from_db()

    if trigger_state_entry:
        # Import locally to avoid circular imports at module load.
        from executions.services import maybe_run_state_pipeline

        maybe_run_state_pipeline(
            task,
            trigger_source="STATE_ENTRY",
            actor=actor,
        )
    return task
