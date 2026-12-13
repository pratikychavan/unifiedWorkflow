from __future__ import annotations

from typing import Any


def validate_outputs(outputs: dict[str, Any], contract: dict[str, Any]) -> dict[str, Any]:
    """Validate outputs against a simple state-level output contract.

    Contract shape:
      {
        "required": ["field_a", "field_b"],
        "properties": {
          "field_a": {"type": "string"},
          "field_b": {"type": "number"}
        }
      }
    """
    errors: list[str] = []
    outputs = outputs or {}
    contract = contract or {}
    required = contract.get("required", [])
    properties = contract.get("properties", {})

    for name in required:
        if name not in outputs or outputs[name] is None:
            errors.append(f"missing required output: {name}")

    type_map = {
        "string": str,
        "number": (int, float),
        "integer": int,
        "boolean": bool,
        "object": dict,
        "array": list,
    }
    for name, schema in properties.items():
        if name not in outputs:
            continue
        expected = schema.get("type")
        if not expected:
            continue
        py_type = type_map.get(expected)
        if py_type and not isinstance(outputs[name], py_type):
            # Allow int for number
            if expected == "number" and isinstance(outputs[name], (int, float)):
                continue
            errors.append(
                f"output {name} expected type {expected}, got {type(outputs[name]).__name__}"
            )

    return {"valid": len(errors) == 0, "errors": errors}
