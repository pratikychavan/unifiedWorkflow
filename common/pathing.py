from __future__ import annotations

from typing import Any


def resolve_path(context: dict[str, Any], path: str) -> Any:
    """Resolve a dotted path against a nested context.

    Supports keys like task.data.foo, outputs.Submitted.score, event.payload.x
    """
    if not path:
        return None
    current: Any = context
    for part in path.split("."):
        if current is None:
            return None
        if isinstance(current, dict):
            current = current.get(part)
        else:
            return None
    return current


def apply_mapping(mapping: dict[str, str], context: dict[str, Any]) -> dict[str, Any]:
    """Map path expressions to a flat input dict for pipeline execution."""
    result: dict[str, Any] = {}
    for target, source_path in (mapping or {}).items():
        if isinstance(source_path, str):
            result[target] = resolve_path(context, source_path)
        else:
            result[target] = source_path
    return result
