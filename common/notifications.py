import logging
from typing import Any

logger = logging.getLogger(__name__)


def deliver_notification(message_type: str, payload: dict[str, Any]) -> None:
    """MVP notification sink: log only."""
    logger.info("notification type=%s payload=%s", message_type, payload)
