from __future__ import annotations

from typing import Any

from common.exceptions import ValidationFailedError
from runtime.services import declared_udf_output_names
from tasks.models import TaskHistory, TaskInstance
from ui.key_pickers import sanitize_posted_key


OPERATORS = [
    ("eq", "equals"),
    ("neq", "not equals"),
    ("gte", "≥"),
    ("lte", "≤"),
    ("gt", ">"),
    ("lt", "<"),
    ("truthy", "is true / present"),
    ("falsy", "is false / empty"),
]


def get_state_binding(task: TaskInstance, state_key: str | None = None) -> dict:
    state_key = state_key or task.current_state_key
    cfg = task.runtime_config or {}
    bindings = cfg.get("bindings") or {}
    binding = dict(bindings.get(state_key) or {})
    # Migrate legacy pipeline_key → udf_key
    if not binding.get("udf_key") and binding.get("pipeline_key"):
        binding["udf_key"] = binding["pipeline_key"]
    return binding


def set_state_binding(task: TaskInstance, state_key: str, binding: dict, *, actor=None) -> TaskInstance:
    cfg = dict(task.runtime_config or {})
    bindings = dict(cfg.get("bindings") or {})
    before = bindings.get(state_key)
    cleaned = {
        "udf_key": (binding.get("udf_key") or binding.get("pipeline_key") or "").strip(),
        # input_name → path (e.g. outputs.Ingestion.score or task.data.model_name)
        "input_mapping": binding.get("input_mapping") or {},
        "output_field_map": binding.get("output_field_map") or {},
        "auto_transitions": binding.get("auto_transitions") or [],
    }
    bindings[state_key] = cleaned
    cfg["bindings"] = bindings
    task.runtime_config = cfg
    task.save(update_fields=["runtime_config", "updated_at"])
    TaskHistory.objects.create(
        task=task,
        change_type="UDF_BINDING_UPDATED",
        before=before,
        after=cleaned,
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        note=f"state={state_key}",
    )
    return task


def parse_binding_from_post(post) -> dict:
    udf_key = sanitize_posted_key(post.get("udf_key") or post.get("pipeline_key") or "")

    input_names = post.getlist("in_name")
    input_sources = post.getlist("in_source")
    input_mapping = {}
    for i, name in enumerate(input_names):
        name = (name or "").strip()
        source = (input_sources[i] if i < len(input_sources) else "").strip()
        if name and source:
            input_mapping[name] = source

    out_keys = post.getlist("map_output")
    field_keys = post.getlist("map_field")
    output_field_map = {}
    for i, out_key in enumerate(out_keys):
        out_key = (out_key or "").strip()
        field = (field_keys[i] if i < len(field_keys) else "").strip()
        if out_key and field:
            output_field_map[out_key] = field

    auto_transitions = []
    out_refs = post.getlist("auto_output")
    ops = post.getlist("auto_op")
    values = post.getlist("auto_value")
    to_states = post.getlist("auto_to_state")
    for i, out_ref in enumerate(out_refs):
        out_ref = (out_ref or "").strip()
        to_state = (to_states[i] if i < len(to_states) else "").strip()
        if not out_ref or not to_state:
            continue
        auto_transitions.append(
            {
                "output_key": out_ref,
                "operator": (ops[i] if i < len(ops) else "eq") or "eq",
                "value": values[i] if i < len(values) else "",
                "to_state": to_state,
            }
        )

    return {
        "udf_key": udf_key,
        "input_mapping": input_mapping,
        "output_field_map": output_field_map,
        "auto_transitions": auto_transitions,
    }


def binding_source_options(task: TaskInstance, *, field_names: list[str] | None = None) -> list[dict]:
    """Selectable sources for UDF input mapping (task fields + prior state outputs)."""
    from decisions.services import latest_validated_outputs

    options: list[dict] = []
    for name in field_names or []:
        if not name:
            continue
        options.append(
            {
                "path": f"task.data.{name}",
                "label": f"Task field · {name}",
                "group": "task",
            }
        )
    for state_key, outs in sorted(latest_validated_outputs(task).items()):
        for out_key in sorted((outs or {}).keys()):
            options.append(
                {
                    "path": f"outputs.{state_key}.{out_key}",
                    "label": f"{state_key} · {out_key}",
                    "group": "outputs",
                }
            )
    return options


def declared_output_names(udf_key: str) -> list[str]:
    return declared_udf_output_names(udf_key)


def unwrap_output_value(value: Any) -> Any:
    if isinstance(value, dict) and "media_type" in value:
        media = value.get("media_type")
        if media == "html":
            return value.get("html")
        if media == "image":
            return value.get("url")
        if media == "file":
            return value.get("filename")
        return value
    return value


def apply_output_field_map(task: TaskInstance, outputs: dict, mapping: dict, *, actor=None) -> dict:
    if not mapping:
        return {}
    data = dict(task.data or {})
    applied = {}
    for out_key, field_name in mapping.items():
        if out_key not in outputs:
            continue
        value = unwrap_output_value(outputs[out_key])
        data[field_name] = value
        applied[field_name] = value
    if applied:
        before = task.data
        task.data = data
        task.save(update_fields=["data", "updated_at"])
        TaskHistory.objects.create(
            task=task,
            change_type="OUTPUT_FIELD_MAP",
            before=before,
            after=data,
            actor=actor if getattr(actor, "is_authenticated", False) else None,
            note=f"mapped={list(applied.keys())}",
        )
    return applied


def _compare(operator: str, left: Any, right: str) -> bool:
    if operator == "truthy":
        return bool(left)
    if operator == "falsy":
        return not bool(left)

    right_val: Any = right
    if isinstance(left, bool):
        right_val = str(right).lower() in {"1", "true", "yes", "on"}
    elif isinstance(left, (int, float)):
        try:
            right_val = float(right)
            if isinstance(left, int) and "." not in str(right):
                right_val = int(right)
        except (TypeError, ValueError):
            return False

    if operator == "eq":
        return left == right_val
    if operator == "neq":
        return left != right_val
    try:
        if operator == "gte":
            return float(left) >= float(right_val)
        if operator == "lte":
            return float(left) <= float(right_val)
        if operator == "gt":
            return float(left) > float(right_val)
        if operator == "lt":
            return float(left) < float(right_val)
    except (TypeError, ValueError):
        return False
    return False


def evaluate_auto_transitions(
    task: TaskInstance,
    outputs: dict,
    rules: list[dict],
    *,
    actor=None,
) -> dict | None:
    if not rules:
        return None

    from tasks.transitions import commit_transition

    matches = []
    for rule in rules:
        out_key = rule.get("output_key")
        if out_key not in outputs:
            continue
        left = unwrap_output_value(outputs[out_key])
        if _compare(rule.get("operator", "eq"), left, str(rule.get("value", ""))):
            matches.append(rule)

    if not matches:
        return None
    if len(matches) > 1:
        from tasks.models import GovernanceHistory

        GovernanceHistory.objects.create(
            task=task,
            from_state=task.current_state_key,
            outcome=GovernanceHistory.Outcome.CONFLICT,
            origin="task.auto_transition",
            actor=actor if getattr(actor, "is_authenticated", False) else None,
            expected_revision=task.state_revision,
            details={
                "reason": "multiple_auto_transition_matches",
                "rules": matches,
            },
        )
        return {"outcome": "CONFLICT", "matches": matches}

    rule = matches[0]
    to_state = rule["to_state"]
    allowed = {
        t.get("to_state") for t in task.flow_version.outgoing_transitions(task.current_state_key)
    }
    if to_state not in allowed:
        raise ValidationFailedError(
            f"Auto-transition target {to_state} is not an outgoing edge from {task.current_state_key}",
            {"allowed": list(allowed)},
        )

    updated = commit_transition(
        task,
        to_state=to_state,
        expected_revision=task.state_revision,
        origin="task.auto_transition",
        actor=actor,
        details={"rule": rule},
        trigger_state_entry=True,
    )
    return {
        "outcome": "TRANSITIONED",
        "to_state": updated.current_state_key,
        "revision": updated.state_revision,
        "rule": rule,
    }
