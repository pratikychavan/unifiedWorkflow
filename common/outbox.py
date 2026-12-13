import logging
from typing import Any

from django.db import transaction
from django.utils import timezone

from common.models import OutboxMessage

logger = logging.getLogger(__name__)


def enqueue(message_type: str, payload: dict[str, Any]) -> OutboxMessage:
    """Create an outbox row. Caller should be inside a transaction."""
    return OutboxMessage.objects.create(message_type=message_type, payload=payload)


def process_pending(limit: int = 50) -> int:
    """Process pending outbox messages. Returns count processed."""
    from common.notifications import deliver_notification

    processed = 0
    with transaction.atomic():
        try:
            qs = (
                OutboxMessage.objects.select_for_update(skip_locked=True)
                .filter(status=OutboxMessage.Status.PENDING)
                .order_by("created_at")[:limit]
            )
            messages = list(qs)
        except Exception:  # noqa: BLE001
            # SQLite / backends without skip_locked
            messages = list(
                OutboxMessage.objects.filter(status=OutboxMessage.Status.PENDING)
                .order_by("created_at")[:limit]
            )
        for msg in messages:
            msg.status = OutboxMessage.Status.PROCESSING
            msg.attempts += 1
            msg.save(update_fields=["status", "attempts", "updated_at"])

    for msg in messages:
        try:
            deliver_notification(msg.message_type, msg.payload)
            OutboxMessage.objects.filter(pk=msg.pk).update(
                status=OutboxMessage.Status.PROCESSED,
                processed_at=timezone.now(),
                error="",
                updated_at=timezone.now(),
            )
            processed += 1
        except Exception as exc:  # noqa: BLE001
            logger.exception("Outbox delivery failed for %s", msg.id)
            OutboxMessage.objects.filter(pk=msg.pk).update(
                status=OutboxMessage.Status.FAILED,
                error=str(exc),
                updated_at=timezone.now(),
            )
    return processed
