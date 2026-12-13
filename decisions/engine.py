from __future__ import annotations

from typing import Any

from json_logic import jsonLogic

from common.exceptions import ValidationFailedError


def build_eval_context(
    *,
    task_data: dict,
    outputs_by_state: dict[str, dict],
    event_payload: dict | None = None,
    meta: dict | None = None,
) -> dict[str, Any]:
    return {
        "task": {"data": task_data or {}},
        "outputs": outputs_by_state or {},
        "event": {"payload": event_payload or {}},
        "meta": meta or {},
    }


def evaluate_condition(conditions: Any, context: dict[str, Any]) -> bool:
    """Evaluate JSONLogic conditions. Bare True/False allowed."""
    if conditions is True:
        return True
    if conditions is False or conditions is None:
        return False
    if isinstance(conditions, (int, float, str)):
        return bool(conditions)
    try:
        result = jsonLogic(conditions, context)
    except Exception as exc:  # noqa: BLE001
        raise ValidationFailedError("Condition evaluation failed", {"error": str(exc)}) from exc
    return bool(result)


def classify_transitions(
    transitions: list[dict], context: dict[str, Any]
) -> dict[str, list[dict]]:
    """Return matching transitions grouped by mode."""
    matched = {"AUTOMATIC": [], "HUMAN_REVIEW": [], "MANUAL_ONLY": []}
    for tr in transitions:
        mode = tr.get("mode", "AUTOMATIC")
        if mode not in matched:
            continue
        if evaluate_condition(tr.get("conditions", True), context):
            matched[mode].append(tr)
    return matched
