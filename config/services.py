from __future__ import annotations

from copy import deepcopy

from django.utils import timezone

from common.exceptions import ValidationFailedError
from config.models import (
    GovernanceFlow,
    GovernanceFlowVersion,
    TaskTemplate,
    TaskTemplateVersion,
)
from tenancy.db import tenant_atomic_decorator


TRANSITION_MODES = {"AUTOMATIC", "HUMAN_REVIEW", "MANUAL_ONLY"}
EXECUTION_MODES = {"AUTOMATIC", "MANUAL", "EVENT_TRIGGERED"}


def _require(condition: bool, message: str, details: dict | None = None) -> None:
    if not condition:
        raise ValidationFailedError(message, details)


def validate_template_draft(draft: dict) -> dict:
    draft = deepcopy(draft) if draft else {}
    fields = draft.get("fields", [])
    _require(isinstance(fields, list), "fields must be a list")
    names = set()
    for field in fields:
        _require(isinstance(field, dict), "each field must be an object")
        name = field.get("name")
        _require(isinstance(name, str) and name, "field.name is required")
        _require(name not in names, f"duplicate field name: {name}")
        names.add(name)
        _require("type" in field, f"field {name} missing type")
    draft.setdefault("validations", {})
    draft.setdefault("metadata", {})
    return draft


def validate_flow_draft(draft: dict) -> dict:
    draft = deepcopy(draft) if draft else {}
    states = draft.get("states", [])
    transitions = draft.get("transitions", [])
    event_definitions = draft.get("event_definitions", [])
    initial_state = draft.get("initial_state")

    _require(isinstance(states, list) and states, "states must be a non-empty list")
    _require(isinstance(transitions, list), "transitions must be a list")
    _require(isinstance(event_definitions, list), "event_definitions must be a list")

    state_keys: set[str] = set()
    for state in states:
        _require(isinstance(state, dict), "each state must be an object")
        key = state.get("key")
        _require(isinstance(key, str) and key, "state.key is required")
        _require(key not in state_keys, f"duplicate state key: {key}")
        state_keys.add(key)
        mode = state.get("execution_mode", "MANUAL")
        _require(mode in EXECUTION_MODES, f"invalid execution_mode for {key}: {mode}")
        state.setdefault("pipeline", None)
        state.setdefault("input_mapping", {})
        state.setdefault("output_contract", {})
        state.setdefault("validation_rules", {})
        state.setdefault("failure_policy", {"create_governance_action": False})
        state.setdefault("review_configuration", {})
        state.setdefault("event_subscriptions", [])
        state.setdefault("pipeline_execute_roles", ["pipeline.execute"])

    _require(
        isinstance(initial_state, str) and initial_state in state_keys,
        "initial_state must reference an existing state key",
    )

    event_types = set()
    for edef in event_definitions:
        _require(isinstance(edef, dict), "each event definition must be an object")
        etype = edef.get("event_type")
        _require(isinstance(etype, str) and etype, "event_type is required")
        _require(etype not in event_types, f"duplicate event_type: {etype}")
        event_types.add(etype)
        edef.setdefault("payload_schema", {})
        edef.setdefault("description", "")

    for state in states:
        for sub in state.get("event_subscriptions", []):
            _require(isinstance(sub, dict), "event subscription must be an object")
            etype = sub.get("event_type")
            _require(etype in event_types, f"unknown event_type subscription: {etype}")
            action = sub.get("action", "EVALUATE_TRANSITION")
            _require(
                action
                in {
                    "EXECUTE_PIPELINE",
                    "EVALUATE_TRANSITION",
                    "EXECUTE_PIPELINE_AND_EVALUATE",
                },
                f"invalid subscription action: {action}",
            )

    auto_by_source: dict[str, list[dict]] = {}
    for tr in transitions:
        _require(isinstance(tr, dict), "each transition must be an object")
        src = tr.get("from_state")
        dst = tr.get("to_state")
        mode = tr.get("mode", "AUTOMATIC")
        _require(src in state_keys, f"from_state unknown: {src}")
        _require(dst in state_keys, f"to_state unknown: {dst}")
        _require(mode in TRANSITION_MODES, f"invalid transition mode: {mode}")
        tr.setdefault("conditions", True)
        tr.setdefault("key", f"{src}->{dst}")
        tr.setdefault("review_configuration", {})
        tr.setdefault("permissions", [])
        if mode == "AUTOMATIC":
            auto_by_source.setdefault(src, []).append(tr)

    # Static overlap check: identical JSONLogic conditions under same source are rejected.
    for src, autos in auto_by_source.items():
        seen = []
        for tr in autos:
            cond = tr.get("conditions")
            if cond in seen:
                raise ValidationFailedError(
                    "Overlapping automatic transition conditions detected",
                    {"from_state": src, "conditions": cond},
                )
            seen.append(cond)

    draft["states"] = states
    draft["transitions"] = transitions
    draft["event_definitions"] = event_definitions
    draft["initial_state"] = initial_state
    return draft


@tenant_atomic_decorator
def publish_template(template: TaskTemplate, user=None) -> TaskTemplateVersion:
    draft = validate_template_draft(template.draft or {})
    latest = template.versions.order_by("-version").first()
    next_version = (latest.version + 1) if latest else 1
    version = TaskTemplateVersion.objects.create(
        template=template,
        version=next_version,
        snapshot=draft,
        published_by=user,
    )
    template.updated_at = timezone.now()
    template.save(update_fields=["updated_at"])
    return version


@tenant_atomic_decorator
def publish_flow(flow: GovernanceFlow, user=None) -> GovernanceFlowVersion:
    draft = validate_flow_draft(flow.draft or {})
    latest = flow.versions.order_by("-version").first()
    next_version = (latest.version + 1) if latest else 1
    version = GovernanceFlowVersion.objects.create(
        flow=flow,
        version=next_version,
        snapshot=draft,
        published_by=user,
    )
    flow.updated_at = timezone.now()
    flow.save(update_fields=["updated_at"])
    return version
