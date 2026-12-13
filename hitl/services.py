from __future__ import annotations

from django.db.models import F
from django.utils import timezone

from common.exceptions import StaleRevisionError, ValidationFailedError
from common.outbox import enqueue
from hitl.models import GovernanceAction
from tasks.models import GovernanceHistory, TaskInstance
from tasks.transitions import commit_transition
from tenancy.db import tenant_atomic_decorator


@tenant_atomic_decorator
def reassign_action(action: GovernanceAction, assignee, *, actor=None) -> GovernanceAction:
    if action.status != GovernanceAction.Status.OPEN:
        raise ValidationFailedError("Only open actions can be reassigned")
    action.assignee = assignee
    action.action_revision = F("action_revision") + 1
    action.save(update_fields=["assignee", "action_revision", "updated_at"])
    action.refresh_from_db()
    enqueue(
        "governance_action.assigned",
        {
            "action_id": str(action.id),
            "task_id": str(action.task_id),
            "assignee_id": assignee.id if assignee else None,
            "reassigned": True,
        },
    )
    return action


@tenant_atomic_decorator
def submit_decision(
    action: GovernanceAction,
    *,
    decision: dict,
    expected_action_revision: int,
    expected_task_revision: int,
    user,
    comments: str = "",
) -> dict:
    if action.status != GovernanceAction.Status.OPEN:
        raise ValidationFailedError("Action is not open")

    updated = GovernanceAction.objects.filter(
        pk=action.pk,
        status=GovernanceAction.Status.OPEN,
        action_revision=expected_action_revision,
    ).update(
        status=GovernanceAction.Status.COMPLETED,
        decision=decision or {},
        comments=comments or "",
        decided_by=user,
        decided_at=timezone.now(),
        action_revision=F("action_revision") + 1,
    )
    if updated != 1:
        action.refresh_from_db()
        raise StaleRevisionError(
            current_state=action.task.current_state_key,
            current_revision=action.task.state_revision,
            message="Stale governance action revision",
        )

    action.refresh_from_db()
    task: TaskInstance = action.task
    decision_type = (decision or {}).get("type", "approve")
    to_state = (decision or {}).get("to_state")

    if not to_state and action.transition_key:
        for tr in task.flow_version.outgoing_transitions(action.state_key):
            if tr.get("key") == action.transition_key:
                to_state = tr.get("to_state")
                break

    if decision_type in {"approve", "transition"} and to_state:
        if task.current_state_key != action.state_key:
            raise ValidationFailedError(
                "Task is no longer in the action's state; decision is inapplicable"
            )
        updated_task = commit_transition(
            task,
            to_state=to_state,
            expected_revision=expected_task_revision,
            origin="hitl",
            actor=user,
            details={
                "action_id": str(action.id),
                "decision": decision,
                "comments": comments,
            },
        )
        return {"outcome": "TRANSITIONED", "task_id": str(updated_task.id), "action": action}

    if decision_type == "reject":
        # Optional explicit reject target
        reject_state = to_state or (decision or {}).get("reject_state")
        if reject_state:
            updated_task = commit_transition(
                task,
                to_state=reject_state,
                expected_revision=expected_task_revision,
                origin="hitl",
                actor=user,
                details={"action_id": str(action.id), "decision": decision},
            )
            return {"outcome": "TRANSITIONED", "task_id": str(updated_task.id), "action": action}

    GovernanceHistory.objects.create(
        task=task,
        from_state=task.current_state_key,
        outcome=GovernanceHistory.Outcome.EVALUATED,
        origin="hitl",
        actor=user,
        expected_revision=expected_task_revision,
        details={"action_id": str(action.id), "decision": decision, "comments": comments},
    )
    return {"outcome": "RECORDED", "action": action}
