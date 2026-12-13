from __future__ import annotations

from typing import Any


from common.outbox import enqueue
from decisions.engine import build_eval_context, classify_transitions
from executions.models import PipelineExecution
from hitl.models import GovernanceAction
from tasks.models import GovernanceHistory, TaskInstance
from tasks.transitions import commit_transition


def latest_validated_outputs(task: TaskInstance) -> dict[str, dict]:
    """Latest COMPLETED execution outputs keyed by state_key."""
    result: dict[str, dict] = {}
    seen: set[str] = set()
    for ex in PipelineExecution.objects.filter(
        task=task, status=PipelineExecution.Status.COMPLETED
    ).order_by("-created_at"):
        if ex.state_key in seen:
            continue
        seen.add(ex.state_key)
        result[ex.state_key] = ex.outputs or {}
    return result


def evaluate_and_act(
    task: TaskInstance,
    *,
    origin: str = "system",
    actor=None,
    event_payload: dict | None = None,
    auto_create_actions: bool = True,
) -> dict[str, Any]:
    """Evaluate outgoing transitions for the current state and act."""
    flow = task.flow_version
    transitions = flow.outgoing_transitions(task.current_state_key)
    context = build_eval_context(
        task_data=task.data,
        outputs_by_state=latest_validated_outputs(task),
        event_payload=event_payload,
        meta={
            "current_state": task.current_state_key,
            "revision": task.state_revision,
            "task_id": str(task.id),
        },
    )
    matched = classify_transitions(transitions, context)
    autos = matched["AUTOMATIC"]
    reviews = matched["HUMAN_REVIEW"]

    if len(autos) > 1:
        GovernanceHistory.objects.create(
            task=task,
            from_state=task.current_state_key,
            outcome=GovernanceHistory.Outcome.CONFLICT,
            origin=origin,
            actor=actor,
            expected_revision=task.state_revision,
            details={
                "reason": "multiple_automatic_matches",
                "transitions": [t.get("key") for t in autos],
            },
        )
        return {"outcome": "CONFLICT", "transitions": [t.get("key") for t in autos]}

    if len(autos) == 1:
        tr = autos[0]
        updated = commit_transition(
            task,
            to_state=tr["to_state"],
            expected_revision=task.state_revision,
            origin=origin,
            actor=actor,
            details={"transition_key": tr.get("key"), "mode": "AUTOMATIC"},
        )
        return {
            "outcome": "TRANSITIONED",
            "to_state": updated.current_state_key,
            "revision": updated.state_revision,
            "task_id": str(updated.id),
        }

    if reviews and auto_create_actions:
        created = []
        from tenancy.db import tenant_atomic

        with tenant_atomic():
            for tr in reviews:
                review_cfg = tr.get("review_configuration") or {}
                title = review_cfg.get("title") or f"Review transition {tr.get('key')}"
                action = GovernanceAction.objects.create(
                    task=task,
                    state_key=task.current_state_key,
                    transition_key=tr.get("key", ""),
                    title=title,
                    description=review_cfg.get("description", ""),
                    assignee_id=review_cfg.get("assignee_id"),
                )
                if action.assignee_id:
                    enqueue(
                        "governance_action.assigned",
                        {
                            "action_id": str(action.id),
                            "task_id": str(task.id),
                            "assignee_id": action.assignee_id,
                        },
                    )
                created.append(str(action.id))
            GovernanceHistory.objects.create(
                task=task,
                from_state=task.current_state_key,
                outcome=GovernanceHistory.Outcome.ACTION_CREATED,
                origin=origin,
                actor=actor,
                expected_revision=task.state_revision,
                details={"action_ids": created, "transitions": [t.get("key") for t in reviews]},
            )
        return {"outcome": "ACTION_CREATED", "action_ids": created}

    GovernanceHistory.objects.create(
        task=task,
        from_state=task.current_state_key,
        outcome=GovernanceHistory.Outcome.BLOCKED,
        origin=origin,
        actor=actor,
        expected_revision=task.state_revision,
        details={"reason": "no_matching_transition"},
    )
    return {"outcome": "BLOCKED"}
