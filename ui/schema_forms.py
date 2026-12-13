from __future__ import annotations

import json
from typing import Any

from django import forms

from common.exceptions import ValidationFailedError


FIELD_TYPE_CHOICES = [
    ("string", "Text"),
    ("number", "Number"),
    ("boolean", "Yes / No"),
    ("data_key", "Data registry key"),
    ("model_key", "Model registry key"),
    ("udf_key", "UDF key"),
]

_ALLOWED_FIELD_TYPES = {c[0] for c in FIELD_TYPE_CHOICES}

EXECUTION_MODE_CHOICES = [
    ("AUTOMATIC", "Automatic"),
    ("MANUAL", "Manual"),
    ("EVENT_TRIGGERED", "Event-triggered"),
]

TRANSITION_MODE_CHOICES = [
    ("AUTOMATIC", "Automatic"),
    ("HUMAN_REVIEW", "Human review"),
    ("MANUAL_ONLY", "Manual only"),
]


def template_fields(snapshot_or_draft: dict | None) -> list[dict]:
    return list((snapshot_or_draft or {}).get("fields") or [])


def build_task_field_form(
    field_defs: list[dict],
    data=None,
    initial: dict | None = None,
    catalogs: dict[str, list[tuple[str, str]]] | None = None,
) -> forms.Form:
    """Dynamically build a form from template field definitions."""
    from ui.key_pickers import KeyPickerWidget, load_key_catalogs, resolve_key_kind

    initial = initial or {}
    catalogs = catalogs if catalogs is not None else load_key_catalogs()
    attrs: dict[str, Any] = {"__module__": __name__}

    for field in field_defs:
        name = field.get("name")
        if not name or not str(name).isidentifier():
            # Allow names with underscores; reject empty
            if not name:
                continue
        ftype = field.get("type", "string")
        required = bool(field.get("required"))
        label = str(name).replace("_", " ").title()
        if required:
            label = f"{label} *"
        value = initial.get(name)
        # Django field names must be valid identifiers; map via safe key
        key = f"f_{name}"

        if ftype == "boolean":
            attrs[key] = forms.BooleanField(
                required=False,
                label=label,
                initial=bool(value) if value is not None else False,
            )
        elif ftype == "number":
            attrs[key] = forms.FloatField(
                required=required,
                label=label,
                initial=value,
            )
        else:
            kind = resolve_key_kind(field)
            widget: forms.Widget
            if kind:
                blank = {
                    "data_key": "— select data asset —",
                    "model_key": "— select model —",
                    "udf_key": "— select UDF —",
                }.get(kind, "— select —")
                widget = KeyPickerWidget(
                    choices=catalogs.get(kind) or [],
                    blank_label=blank,
                )
            else:
                widget = forms.TextInput()
            attrs[key] = forms.CharField(
                required=required,
                label=label,
                initial="" if value is None else value,
                widget=widget,
            )

    DynamicTaskForm = type("DynamicTaskForm", (forms.Form,), attrs)
    if data is not None:
        return DynamicTaskForm(data)
    return DynamicTaskForm()


def extract_task_data(field_defs: list[dict], form: forms.Form) -> dict:
    data: dict[str, Any] = {}
    for field in field_defs:
        name = field.get("name")
        if not name:
            continue
        key = f"f_{name}"
        if key not in form.cleaned_data:
            continue
        value = form.cleaned_data[key]
        ftype = field.get("type", "string")
        if ftype == "boolean":
            data[name] = bool(value)
        elif ftype == "number":
            if value is None or value == "":
                continue
            data[name] = value
        else:
            data[name] = value
    return data


def parse_template_fields_from_post(post) -> list[dict]:
    names = post.getlist("field_name")
    types = post.getlist("field_type")
    required_idx = set(post.getlist("field_required_idx"))
    fields = []
    for i, name in enumerate(names):
        name = (name or "").strip()
        if not name:
            continue
        ftype = types[i] if i < len(types) else "string"
        if ftype not in _ALLOWED_FIELD_TYPES:
            ftype = "string"
        required = str(i) in required_idx
        fields.append({"name": name, "type": ftype, "required": bool(required)})
    return fields


def parse_flow_draft_from_post(post) -> dict:
    initial_state = (post.get("initial_state") or "").strip()

    state_keys = post.getlist("state_key")
    state_names = post.getlist("state_name")
    state_modes = post.getlist("state_execution_mode")
    state_pipelines = [
        "" if (p or "").strip() == "__custom__" else (p or "").strip()
        for p in post.getlist("state_pipeline")
    ]
    state_roles = post.getlist("state_assign_role")

    existing_raw = post.get("existing_states_json") or "[]"
    try:
        existing_states = {s.get("key"): s for s in json.loads(existing_raw) if s.get("key")}
    except json.JSONDecodeError:
        existing_states = {}

    # Per-state UDF input mapping rows (state, udf, input name, source path).
    map_states = post.getlist("sim_state")
    map_udfs = post.getlist("sim_udf")
    map_names = post.getlist("sim_name")
    map_sources = post.getlist("sim_source")
    input_maps: dict[str, dict[str, str]] = {}
    udf_from_maps: dict[str, str] = {}
    for i, sk in enumerate(map_states):
        sk = (sk or "").strip()
        name = (map_names[i] if i < len(map_names) else "").strip()
        source = (map_sources[i] if i < len(map_sources) else "").strip()
        udf = (map_udfs[i] if i < len(map_udfs) else "").strip()
        if udf == "__custom__":
            udf = ""
        if not sk or not name or not source:
            continue
        input_maps.setdefault(sk, {})[name] = source
        if udf:
            udf_from_maps[sk] = udf

    states = []
    for i, key in enumerate(state_keys):
        key = (key or "").strip()
        if not key:
            continue
        prev = dict(existing_states.get(key, {}))
        pipeline = (state_pipelines[i] if i < len(state_pipelines) else "") or None
        if pipeline is not None:
            pipeline = pipeline.strip() or None
        # Mapping-table UDF wins when set (keeps States table + mappings aligned).
        if key in udf_from_maps:
            pipeline = udf_from_maps[key]
        assign_role = (state_roles[i] if i < len(state_roles) else "") or ""
        assign_role = assign_role.strip() or None
        state = {
            **prev,
            "key": key,
            "name": (state_names[i] if i < len(state_names) else key) or key,
            "execution_mode": (state_modes[i] if i < len(state_modes) else "MANUAL")
            or "MANUAL",
            "pipeline": pipeline,
            "assign_role": assign_role,
            # Posted rows fully replace mapping for this save (empty = clear).
            "input_mapping": dict(input_maps.get(key) or {}),
        }
        state.setdefault("output_contract", {})
        state.setdefault("event_subscriptions", [])
        state.setdefault("validation_rules", {})
        state.setdefault("failure_policy", {})
        state.setdefault("review_configuration", {})
        states.append(state)

    from_states = post.getlist("tr_from")
    to_states = post.getlist("tr_to")
    tr_modes = post.getlist("tr_mode")
    tr_keys = post.getlist("tr_key")
    tr_conditions = post.getlist("tr_condition")

    existing_tr_raw = post.get("existing_transitions_json") or "[]"
    try:
        existing_trs = {t.get("key"): t for t in json.loads(existing_tr_raw) if t.get("key")}
    except json.JSONDecodeError:
        existing_trs = {}

    transitions = []
    for i, src in enumerate(from_states):
        src = (src or "").strip()
        dst = (to_states[i] if i < len(to_states) else "").strip()
        if not src or not dst:
            continue
        key = (tr_keys[i] if i < len(tr_keys) else "").strip() or f"{src}->{dst}"
        mode = (tr_modes[i] if i < len(tr_modes) else "AUTOMATIC") or "AUTOMATIC"
        cond_raw = (tr_conditions[i] if i < len(tr_conditions) else "true").strip()
        if cond_raw.lower() in {"true", "always", ""}:
            conditions: Any = True
        elif cond_raw.lower() in {"false", "never"}:
            conditions = False
        else:
            try:
                conditions = json.loads(cond_raw)
            except json.JSONDecodeError as exc:
                raise ValidationFailedError(f"Invalid condition for {key}: {exc}") from exc
        prev = dict(existing_trs.get(key, {}))
        transitions.append(
            {
                **prev,
                "key": key,
                "from_state": src,
                "to_state": dst,
                "mode": mode,
                "conditions": conditions,
            }
        )

    event_types = post.getlist("event_type_def")
    event_descs = post.getlist("event_description")
    event_definitions = []
    for i, etype in enumerate(event_types):
        etype = (etype or "").strip()
        if not etype:
            continue
        event_definitions.append(
            {
                "event_type": etype,
                "description": (event_descs[i] if i < len(event_descs) else "") or "",
                "payload_schema": {"required": []},
            }
        )

    return {
        "initial_state": initial_state,
        "states": states,
        "transitions": transitions,
        "event_definitions": event_definitions,
    }


def condition_display(conditions: Any) -> str:
    if conditions is True:
        return "always"
    if conditions is False:
        return "never"
    try:
        return json.dumps(conditions)
    except TypeError:
        return str(conditions)


_JSONLOGIC_OPS = {
    "==": "==",
    "!=": "≠",
    ">=": "≥",
    "<=": "≤",
    ">": ">",
    "<": "<",
}


def _short_var(path: str) -> str:
    path = path or ""
    if path.startswith("outputs."):
        return path[len("outputs.") :]
    if path.startswith("task.data."):
        return path[len("task.data.") :]
    if path.startswith("event.payload."):
        return f"event.{path[len('event.payload.') :]}"
    return path


def condition_summary(conditions: Any) -> str:
    """Human-readable one-liner for common JSON Logic shapes."""
    if conditions is True:
        return "always"
    if conditions is False:
        return "never"
    if isinstance(conditions, dict) and len(conditions) == 1:
        op, args = next(iter(conditions.items()))
        if op in _JSONLOGIC_OPS and isinstance(args, list) and len(args) == 2:
            left, right = args
            if isinstance(left, dict) and "var" in left:
                left_s = _short_var(str(left.get("var") or ""))
            else:
                left_s = json.dumps(left) if not isinstance(left, str) else left
            if isinstance(right, dict) and "var" in right:
                right_s = _short_var(str(right.get("var") or ""))
            elif isinstance(right, bool):
                right_s = "true" if right else "false"
            else:
                right_s = json.dumps(right) if not isinstance(right, str) else right
            return f"{left_s} {_JSONLOGIC_OPS[op]} {right_s}"
    return condition_display(conditions)


def flatten_state_input_mappings(draft: dict | None) -> list[dict]:
    rows: list[dict] = []
    for state in (draft or {}).get("states") or []:
        key = state.get("key") or ""
        udf = (state.get("udf") or state.get("pipeline") or "").strip()
        mapping = state.get("input_mapping") or {}
        for name, source in mapping.items():
            rows.append(
                {
                    "state_key": key,
                    "udf": udf,
                    "name": name,
                    "source": source,
                }
            )
    return rows


def binding_has_override(binding: dict | None) -> bool:
    binding = binding or {}
    return bool(
        (binding.get("udf_key") or binding.get("pipeline_key") or "").strip()
        or binding.get("input_mapping")
        or binding.get("output_field_map")
        or binding.get("auto_transitions")
    )


def flow_diagram_mermaid(snapshot_or_draft: dict | None, current_state: str | None = None) -> str:
    draft = snapshot_or_draft or {}
    lines = ["flowchart LR"]
    initial = draft.get("initial_state")
    for state in draft.get("states", []):
        key = state.get("key") or "unknown"
        label = (state.get("name") or key).replace('"', "'")
        mode = state.get("execution_mode", "")
        udf = state.get("udf") or state.get("pipeline") or "none"
        role = state.get("assign_role") or ""
        role_bit = f" · {role}" if role else ""
        safe = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in key)
        lines.append(f'  {safe}["{label}<br/>{mode} / {udf}{role_bit}"]')
        if current_state and key == current_state:
            lines.append(f"  style {safe} fill:#d6e6f5,stroke:#1a4f8b,stroke-width:2px")
        if key == initial:
            lines.append(f"  style {safe} stroke-dasharray: 5 3")
    for tr in draft.get("transitions", []):
        src = "".join(
            ch if ch.isalnum() or ch == "_" else "_" for ch in (tr.get("from_state") or "")
        )
        dst = "".join(
            ch if ch.isalnum() or ch == "_" else "_" for ch in (tr.get("to_state") or "")
        )
        mode = tr.get("mode", "")
        if src and dst:
            lines.append(f"  {src} -->|{mode}| {dst}")
    if len(lines) == 1:
        lines.append('  empty["No states yet"]')
    return "\n".join(lines)


def parse_event_payload_from_post(post) -> dict:
    keys = post.getlist("payload_key")
    values = post.getlist("payload_value")
    types = post.getlist("payload_type")
    payload: dict[str, Any] = {}
    for i, key in enumerate(keys):
        key = (key or "").strip()
        if not key:
            continue
        raw = values[i] if i < len(values) else ""
        ptype = types[i] if i < len(types) else "string"
        if ptype == "boolean":
            payload[key] = str(raw).lower() in {"1", "true", "yes", "on"}
        elif ptype == "number":
            try:
                payload[key] = float(raw) if "." in str(raw) else int(raw)
            except (TypeError, ValueError) as exc:
                raise ValidationFailedError(f"Payload {key} must be a number") from exc
        else:
            payload[key] = raw
    return payload
