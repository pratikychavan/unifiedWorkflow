from __future__ import annotations

from common.exceptions import ValidationFailedError
from events.models import EventHistory, EventReceipt
from executions.services import start_pipeline_execution
from decisions.services import evaluate_and_act
from tasks.models import TaskInstance
from tenancy.db import tenant_atomic_decorator


@tenant_atomic_decorator
def ingest_event(
    *,
    idempotency_key: str,
    event_type: str,
    task_id,
    payload: dict,
) -> EventReceipt:
    existing = EventReceipt.objects.filter(idempotency_key=idempotency_key).first()
    if existing:
        return existing

    try:
        task = TaskInstance.objects.select_related("flow_version").get(pk=task_id)
    except TaskInstance.DoesNotExist as exc:
        receipt = EventReceipt.objects.create(
            idempotency_key=idempotency_key,
            event_type=event_type,
            payload=payload or {},
            status=EventReceipt.Status.REJECTED,
            error="Unknown task",
        )
        EventHistory.objects.create(
            task=None,
            receipt=receipt,
            event_type=event_type,
            status=receipt.status,
            details={"error": "unknown_task"},
        )
        return receipt

    # Validate event type is defined on the flow
    defined = {
        e.get("event_type") for e in task.flow_version.snapshot.get("event_definitions", [])
    }
    if event_type not in defined:
        receipt = EventReceipt.objects.create(
            idempotency_key=idempotency_key,
            event_type=event_type,
            task=task,
            payload=payload or {},
            status=EventReceipt.Status.REJECTED,
            error="Unknown event type for flow",
        )
        EventHistory.objects.create(
            task=task,
            receipt=receipt,
            event_type=event_type,
            status=receipt.status,
            details={"error": "unknown_event_type"},
        )
        return receipt

    receipt = EventReceipt.objects.create(
        idempotency_key=idempotency_key,
        event_type=event_type,
        task=task,
        payload=payload or {},
        status=EventReceipt.Status.PROCESSING,
    )

    state_cfg = task.flow_version.get_state(task.current_state_key) or {}
    subscriptions = [
        s
        for s in state_cfg.get("event_subscriptions", [])
        if s.get("event_type") == event_type
    ]
    if not subscriptions:
        receipt.status = EventReceipt.Status.INAPPLICABLE
        receipt.result = {"reason": "no_subscription_in_current_state"}
        receipt.save()
        EventHistory.objects.create(
            task=task,
            receipt=receipt,
            event_type=event_type,
            status=receipt.status,
            details=receipt.result,
        )
        return receipt

    results = []
    try:
        for sub in subscriptions:
            action = sub.get("action", "EVALUATE_TRANSITION")
            if action in {"EXECUTE_PIPELINE", "EXECUTE_PIPELINE_AND_EVALUATE"}:
                execution = start_pipeline_execution(
                    task,
                    trigger_source="EVENT",
                    event_payload=payload,
                    evaluate_after=action == "EXECUTE_PIPELINE_AND_EVALUATE",
                )
                results.append(
                    {
                        "action": action,
                        "execution_id": str(execution.id),
                        "status": execution.status,
                    }
                )
                task.refresh_from_db()
            if action == "EVALUATE_TRANSITION":
                outcome = evaluate_and_act(
                    task, origin="event", event_payload=payload
                )
                results.append({"action": action, "outcome": outcome})
                task.refresh_from_db()

        receipt.status = EventReceipt.Status.PROCESSED
        receipt.result = {"results": results}
        receipt.save()
        EventHistory.objects.create(
            task=task,
            receipt=receipt,
            event_type=event_type,
            status=receipt.status,
            details=receipt.result,
        )
    except Exception as exc:  # noqa: BLE001
        receipt.status = EventReceipt.Status.FAILED
        receipt.error = str(exc)
        receipt.save()
        EventHistory.objects.create(
            task=task,
            receipt=receipt,
            event_type=event_type,
            status=receipt.status,
            details={"error": str(exc)},
        )
        raise ValidationFailedError("Event processing failed", {"error": str(exc)}) from exc

    return receipt
