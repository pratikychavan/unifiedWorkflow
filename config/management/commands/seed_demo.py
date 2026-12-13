"""Seed a full Model Validation showcase: template, flow, UDFs, registries, sample task."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.management.base import BaseCommand

from common.rbac import ROLE_ADMIN, ROLE_DEVELOPER, ROLE_VALIDATOR
from config.models import GovernanceFlow, TaskTemplate, TemplateFlowLink
from config.services import publish_flow, publish_template
from registries.models import DataAsset, ModelAsset
from runtime.models import UdfPackage

User = get_user_model()


# ---------------------------------------------------------------------------
# UDF sources (warpdrive) — real runtime path when USE_RUNTIME_QUEUE=1
# ---------------------------------------------------------------------------

DOC_VALIDATION_SRC = r'''from warpdrive import load_data_asset, load_inputs, save_outputs


def _docs_look_valid(inputs: dict) -> bool:
    uri = (inputs.get("supporting_docs_uri") or "").strip()
    if inputs.get("force_docs_invalid"):
        return False
    if inputs.get("force_docs_valid"):
        return True
    if not uri:
        return False
    return True


def run(inputs: dict) -> dict:
    model_name = inputs.get("model_name") or "unknown"
    model_version = inputs.get("model_version") or ""
    dataset_key = (inputs.get("dataset_key") or "validation_features").strip()
    fetched = False
    fetch_error = ""
    try:
        asset = load_data_asset(dataset_key)
        fetched = "error" not in asset and bool(asset.get("key") or asset.get("name"))
    except Exception as exc:  # noqa: BLE001
        fetch_error = str(exc)
        asset = {"key": dataset_key, "error": fetch_error}

    ok = _docs_look_valid(inputs) and fetched
    loc = asset.get("location") or "(missing)"
    name = asset.get("name") or dataset_key
    media = asset.get("media_type") or "—"
    tags = ", ".join(asset.get("tags") or []) or "—"
    schema_fields = asset.get("schema") or {}
    field_n = len((schema_fields.get("fields") or [])) if isinstance(schema_fields, dict) else 0
    banner = "LOADED FROM DATA REGISTRY" if fetched else "DATA REGISTRY FETCH FAILED"
    report = f"""
<section style="font-family:IBM Plex Sans,system-ui,sans-serif;padding:1rem;
  border:1px solid #b0ecec;background:#f7fcfc;border-radius:8px">
  <div style="display:inline-block;padding:.25rem .55rem;margin:0 0 .75rem;
    background:#001534;color:#00e5e5;font-size:.7rem;font-weight:700;
    letter-spacing:.08em;border-radius:4px">{banner}</div>
  <h2 style="margin:0 0 .5rem;color:#001534">Document validation</h2>
  <p style="margin:0 0 .75rem;color:#5a7390">
    Model <strong>{model_name}</strong> @ <code>{model_version}</code>
  </p>
  <h3 style="margin:0 0 .35rem;font-size:.85rem;color:#001534">Data Registry asset</h3>
  <table style="width:100%;border-collapse:collapse;font-size:.9rem;margin:0 0 .85rem">
    <tr><td style="padding:.25rem .4rem;color:#5a7390">API</td>
        <td style="padding:.25rem .4rem"><code>warpdrive.load_data_asset("{dataset_key}")</code></td></tr>
    <tr><td style="padding:.25rem .4rem;color:#5a7390">Key</td>
        <td style="padding:.25rem .4rem"><code>{asset.get("key", dataset_key)}</code></td></tr>
    <tr><td style="padding:.25rem .4rem;color:#5a7390">Name</td>
        <td style="padding:.25rem .4rem">{name}</td></tr>
    <tr><td style="padding:.25rem .4rem;color:#5a7390">Location</td>
        <td style="padding:.25rem .4rem"><code>{loc}</code></td></tr>
    <tr><td style="padding:.25rem .4rem;color:#5a7390">Media / fields</td>
        <td style="padding:.25rem .4rem">{media} · {field_n} schema fields · tags {tags}</td></tr>
  </table>
  <ul style="margin:0;padding-left:1.2rem;color:#001534">
    <li>Supporting docs URI: <code>{inputs.get("supporting_docs_uri") or "(none)"}</code></li>
    <li>Result: <strong>{"PASS" if ok else "FAIL"}</strong>
      {"· registry fetch error: " + fetch_error if fetch_error else ""}</li>
  </ul>
</section>
""".strip()

    data_ref = {
        "registry": "data",
        "key": asset.get("key", dataset_key),
        "name": name,
        "location": loc,
        "media_type": media,
        "tags": list(asset.get("tags") or []),
        "fetched": fetched,
        "via": "warpdrive.load_data_asset",
        "error": fetch_error or None,
    }
    return {
        "documents_valid": ok,
        "status": "ok" if ok else "failed",
        "model_name": model_name,
        "dataset_key": data_ref["key"],
        "data_asset": data_ref,
        "registry_sources": {"data_assets": [data_ref], "model_assets": []},
        "validation_report": {"media_type": "html", "html": report},
        "checks": {
            "docs_present": bool((inputs.get("supporting_docs_uri") or "").strip()),
            "data_registry_ok": fetched,
        },
    }


if __name__ == "__main__":
    save_outputs(run(load_inputs()))
'''

MODEL_ASSESSMENT_SRC = r'''from warpdrive import load_inputs, load_model_asset, save_outputs


def _score_for(inputs: dict, model: dict) -> float:
    if inputs.get("score") is not None:
        try:
            return float(inputs["score"])
        except (TypeError, ValueError):
            pass
    metrics = model.get("metrics") or {}
    if "auc" in metrics:
        try:
            return float(metrics["auc"])
        except (TypeError, ValueError):
            pass
    version = str(inputs.get("model_version") or "1.0")
    bump = (sum(ord(c) for c in version) % 20) / 100.0
    return round(0.78 + bump, 3)


def run(inputs: dict) -> dict:
    model_name = inputs.get("model_name") or "unknown"
    model_key = (inputs.get("model_registry_key") or "risk_score_v1").strip()
    fetched = False
    fetch_error = ""
    try:
        model = load_model_asset(model_key)
        fetched = "error" not in model and bool(model.get("key") or model.get("name"))
    except Exception as exc:  # noqa: BLE001
        fetch_error = str(exc)
        model = {"key": model_key, "error": fetch_error, "metrics": {}}

    score = _score_for(inputs, model)
    tier = "high" if score >= 0.85 else ("medium" if score >= 0.7 else "low")
    prior = inputs.get("prior_status") or ""
    metrics = model.get("metrics") or {}
    metrics_html = ", ".join(f"{k}={v}" for k, v in metrics.items()) or "(none)"
    score_source = (
        "task override"
        if inputs.get("score") is not None
        else ("Model Registry metrics.auc" if "auc" in metrics else "demo fallback")
    )
    banner = "LOADED FROM MODEL REGISTRY" if fetched else "MODEL REGISTRY FETCH FAILED"
    report = f"""
<section style="font-family:IBM Plex Sans,system-ui,sans-serif;padding:1rem;
  border:1px solid #b0ecec;background:#f7fcfc;border-radius:8px">
  <div style="display:inline-block;padding:.25rem .55rem;margin:0 0 .75rem;
    background:#001534;color:#00e5e5;font-size:.7rem;font-weight:700;
    letter-spacing:.08em;border-radius:4px">{banner}</div>
  <h2 style="margin:0 0 .5rem;color:#001534">Model assessment</h2>
  <h3 style="margin:0 0 .35rem;font-size:.85rem;color:#001534">Model Registry asset</h3>
  <table style="width:100%;border-collapse:collapse;font-size:.9rem;margin:0 0 .85rem">
    <tr><td style="padding:.25rem .4rem;color:#5a7390">API</td>
        <td style="padding:.25rem .4rem"><code>warpdrive.load_model_asset("{model_key}")</code></td></tr>
    <tr><td style="padding:.25rem .4rem;color:#5a7390">Key</td>
        <td style="padding:.25rem .4rem"><code>{model.get("key", model_key)}</code></td></tr>
    <tr><td style="padding:.25rem .4rem;color:#5a7390">Name / stage</td>
        <td style="padding:.25rem .4rem">{model.get("name") or model_name}
          · <code>{model.get("stage") or "n/a"}</code>
          · <code>{model.get("framework") or "n/a"}</code>
          · v{model.get("version") or "n/a"}</td></tr>
    <tr><td style="padding:.25rem .4rem;color:#5a7390">Artifact</td>
        <td style="padding:.25rem .4rem"><code>{model.get("artifact_uri") or "n/a"}</code></td></tr>
    <tr><td style="padding:.25rem .4rem;color:#5a7390">Metrics</td>
        <td style="padding:.25rem .4rem"><code>{metrics_html}</code></td></tr>
  </table>
  <div style="font-size:2rem;font-weight:700;color:#0a9e9e;margin:.25rem 0 .35rem">
    {score:.3f}
    <span style="font-size:.9rem;color:#5a7390;font-weight:500">({tier})</span>
  </div>
  <p style="margin:0 0 .75rem;color:#5a7390;font-size:.85rem">
    Score source: <strong>{score_source}</strong>
    · prior doc status <code>{prior or "n/a"}</code>
    {"· fetch error: " + fetch_error if fetch_error else ""}
  </p>
  <p style="margin:0;color:#5a7390;font-size:.85rem">
    Thresholds: auto sign-off ≥ 0.70 · prefer ≥ 0.85
  </p>
</section>
""".strip()

    model_ref = {
        "registry": "model",
        "key": model.get("key", model_key),
        "name": model.get("name") or model_name,
        "version": model.get("version"),
        "stage": model.get("stage"),
        "framework": model.get("framework"),
        "artifact_uri": model.get("artifact_uri"),
        "metrics": metrics,
        "fetched": fetched,
        "via": "warpdrive.load_model_asset",
        "score_source": score_source,
        "error": fetch_error or None,
    }
    return {
        "score": score,
        "status": "ok" if fetched else "degraded",
        "tier": tier,
        "prior_status": prior,
        "model_name": model_name,
        "model_registry_key": model_ref["key"],
        "model_asset": model_ref,
        "registry_sources": {"data_assets": [], "model_assets": [model_ref]},
        "assessment_report": {"media_type": "html", "html": report},
        "metrics": metrics,
        "checks": {"model_registry_ok": fetched},
    }


if __name__ == "__main__":
    save_outputs(run(load_inputs()))
'''

REWORK_SRC = r'''from warpdrive import load_inputs, save_outputs


def run(inputs: dict) -> dict:
    model_name = inputs.get("model_name") or "unknown"
    notes = (inputs.get("rework_notes") or "Addressed reviewer feedback; ready for re-assessment.").strip()
    body = f"""
<section style="font-family:IBM Plex Sans,system-ui,sans-serif;padding:1rem;
  border:1px solid #c9d3df;background:#fff8f0;border-radius:8px">
  <h2 style="margin:0 0 .5rem;color:#0f1c2e">Rework complete</h2>
  <p style="margin:0;color:#5b6b7c">Model <strong>{model_name}</strong></p>
  <p style="margin:.75rem 0 0;color:#0f1c2e">{notes}</p>
</section>
""".strip()
    return {
        "status": "ok",
        "model_name": model_name,
        "rework_notes": {"media_type": "html", "html": body},
    }


if __name__ == "__main__":
    save_outputs(run(load_inputs()))
'''

FINAL_SIGNOFF_SRC = r'''from warpdrive import load_inputs, load_model_asset, save_outputs


def run(inputs: dict) -> dict:
    model_name = inputs.get("model_name") or "unknown"
    model_key = (inputs.get("model_registry_key") or "").strip()
    try:
        score = float(inputs.get("score") if inputs.get("score") is not None else 0.0)
    except (TypeError, ValueError):
        score = 0.0
    tier = (inputs.get("tier") or "").strip() or (
        "high" if score >= 0.85 else ("medium" if score >= 0.7 else "low")
    )
    rework_ok = (inputs.get("rework_status") or "") == "ok"
    model = {}
    fetched = False
    if model_key:
        try:
            model = load_model_asset(model_key)
            fetched = "error" not in model and bool(model.get("key") or model.get("name"))
        except Exception as exc:  # noqa: BLE001
            model = {"key": model_key, "error": str(exc)}

    if inputs.get("force_reject"):
        approved = False
    elif inputs.get("force_approve"):
        approved = True
    else:
        approved = score >= 0.7 or rework_ok

    reason = (
        "forced reject" if inputs.get("force_reject")
        else "forced approve" if inputs.get("force_approve")
        else "score ≥ 0.70" if score >= 0.7
        else "rework completed" if rework_ok
        else "below threshold"
    )
    banner = (
        "CROSS-CHECKED MODEL REGISTRY" if fetched
        else ("NO MODEL KEY IN INPUTS" if not model_key else "MODEL REGISTRY LOOKUP FAILED")
    )
    report = f"""
<section style="font-family:IBM Plex Sans,system-ui,sans-serif;padding:1rem;
  border:1px solid #b0ecec;background:#eefaf4;border-radius:8px">
  <div style="display:inline-block;padding:.25rem .55rem;margin:0 0 .75rem;
    background:#001534;color:#00e5e5;font-size:.7rem;font-weight:700;
    letter-spacing:.08em;border-radius:4px">{banner}</div>
  <h2 style="margin:0 0 .5rem;color:#001534">Automated sign-off</h2>
  <p style="margin:0 0 .5rem;color:#5a7390">
    Task model <strong>{model_name}</strong>
    · assessment score <code>{score:.3f}</code> · tier <code>{tier}</code>
  </p>
  <p style="margin:0 0 .75rem;color:#5a7390;font-size:.9rem">
    Registry: <code>{model.get("key") or model_key or "—"}</code>
    · <code>{model.get("name") or "—"}</code>
    · stage <code>{model.get("stage") or "n/a"}</code>
  </p>
  <p style="margin:0;color:#001534;font-size:1.1rem;font-weight:600">
    Decision: {"APPROVED" if approved else "REJECTED"}
  </p>
  <p style="margin:.5rem 0 0;color:#5a7390;font-size:.9rem">Policy: {reason}</p>
</section>
""".strip()

    model_ref = None
    if model_key:
        model_ref = {
            "registry": "model",
            "key": model.get("key") or model_key,
            "name": model.get("name"),
            "stage": model.get("stage"),
            "fetched": fetched,
            "via": "warpdrive.load_model_asset",
            "error": model.get("error"),
        }
    return {
        "approved": approved,
        "status": "ok" if approved else "rejected",
        "score": score,
        "tier": tier,
        "model_name": model_name,
        "model_registry_key": (model_ref or {}).get("key") or model_key or None,
        "model_asset": model_ref,
        "registry_sources": {
            "data_assets": [],
            "model_assets": [model_ref] if model_ref else [],
        },
        "signoff_report": {"media_type": "html", "html": report},
    }


if __name__ == "__main__":
    save_outputs(run(load_inputs()))
'''


def _ensure_role_groups() -> dict[str, Group]:
    admin, _ = Group.objects.get_or_create(name=ROLE_ADMIN)
    developer, _ = Group.objects.get_or_create(name=ROLE_DEVELOPER)
    validator, _ = Group.objects.get_or_create(name=ROLE_VALIDATOR)

    def _add_perm(group: Group, model, codename: str) -> None:
        ct = ContentType.objects.get_for_model(model)
        perm = Permission.objects.filter(content_type=ct, codename=codename).first()
        if perm:
            group.permissions.add(perm)

    _add_perm(admin, TaskTemplate, "manage_task_templates")
    _add_perm(validator, GovernanceFlow, "manage_governance_flows")
    return {
        ROLE_ADMIN: admin,
        ROLE_DEVELOPER: developer,
        ROLE_VALIDATOR: validator,
    }


def _ensure_user(username: str, password: str, *, groups, staff=False, superuser=False):
    user, _ = User.objects.get_or_create(
        username=username,
        defaults={"is_staff": staff, "is_superuser": superuser},
    )
    user.is_staff = staff
    user.is_superuser = superuser
    user.set_password(password)
    user.save()
    user.groups.set(groups)
    return user


# ---------------------------------------------------------------------------
# Template + flows (state keys / thresholds kept test-compatible)
# ---------------------------------------------------------------------------

# Shared JSONLogic: assessment passed (score or post-rework).
_ASSESSMENT_PASSED = {
    "or": [
        {">=": [{"var": "outputs.Assessment.score"}, 0.7]},
        {"==": [{"var": "outputs.Rework.status"}, "ok"]},
    ]
}

DEMO_TEMPLATE_DRAFT = {
    "fields": [
        {"name": "model_name", "type": "string", "required": True},
        {"name": "model_version", "type": "string", "required": True},
        {
            "name": "governance_path",
            "type": "string",
            "required": False,
            "description": (
                "How the workflow decides after assessment: "
                "automatic (default) | manual | human_review"
            ),
        },
        {
            "name": "model_registry_key",
            "type": "model_key",
            "required": False,
            "description": "Key in the Model Registry (e.g. risk_score_v1)",
        },
        {
            "name": "dataset_key",
            "type": "data_key",
            "required": False,
            "description": "Key in the Data Registry used for validation features",
        },
        {"name": "risk_tier", "type": "string", "required": False},
        {"name": "business_unit", "type": "string", "required": False},
        {"name": "model_file_uri", "type": "string", "required": False},
        {"name": "supporting_docs_uri", "type": "string", "required": False},
        {"name": "requester", "type": "string", "required": False},
    ],
    "validations": {},
    "metadata": {
        "domain": "model_validation",
        "showcase": True,
        "summary": (
            "Model validation with a task field (governance_path) that selects "
            "automatic accept/reject, manual accept/reject, or human-review inbox."
        ),
    },
}

DEMO_FLOW_DRAFT = {
    "initial_state": "Submitted",
    "metadata": {
        "showcase": True,
        "caption": (
            "Shared intake + assessment, then branch on task.data.governance_path: "
            "automatic | manual | human_review"
        ),
    },
    "event_definitions": [],
    "states": [
        {
            "key": "Submitted",
            "name": "Document intake",
            "description": "Automatic document + registry checks via document_validation UDF",
            "execution_mode": "AUTOMATIC",
            "pipeline": "document_validation",
            "input_mapping": {
                "model_name": "task.data.model_name",
                "model_version": "task.data.model_version",
                "supporting_docs_uri": "task.data.supporting_docs_uri",
                "dataset_key": "task.data.dataset_key",
            },
            "output_contract": {
                "required": ["documents_valid", "status"],
                "properties": {
                    "documents_valid": {"type": "boolean"},
                    "status": {"type": "string"},
                },
            },
            "failure_policy": {"create_governance_action": True},
            "event_subscriptions": [],
        },
        {
            "key": "Assessment",
            "name": "Model assessment",
            "description": "Scores the model (registry metrics + inputs) via model_assessment UDF",
            "execution_mode": "AUTOMATIC",
            "pipeline": "model_assessment",
            "input_mapping": {
                "model_name": "task.data.model_name",
                "model_version": "task.data.model_version",
                "model_registry_key": "task.data.model_registry_key",
                "prior_status": "outputs.Submitted.status",
            },
            "output_contract": {
                "required": ["score", "status"],
                "properties": {
                    "score": {"type": "number"},
                    "status": {"type": "string"},
                },
            },
            "failure_policy": {"create_governance_action": True},
            "event_subscriptions": [],
        },
        {
            "key": "Review",
            "name": "Automated sign-off",
            "description": (
                "governance_path=automatic — final_signoff UDF accepts/rejects "
                "(threshold ≥ 0.70)"
            ),
            "execution_mode": "AUTOMATIC",
            "pipeline": "final_signoff",
            "input_mapping": {
                "model_name": "task.data.model_name",
                "model_registry_key": "task.data.model_registry_key",
                "score": "outputs.Assessment.score",
                "tier": "outputs.Assessment.tier",
                "rework_status": "outputs.Rework.status",
            },
            "output_contract": {
                "required": ["approved", "status"],
                "properties": {
                    "approved": {"type": "boolean"},
                    "status": {"type": "string"},
                },
            },
            "failure_policy": {"create_governance_action": True},
            "event_subscriptions": [],
        },
        {
            "key": "ManualDecision",
            "name": "Manual accept / reject",
            "description": (
                "governance_path=manual — operator clicks Approve or Reject "
                "(no UDF, no inbox action)"
            ),
            "execution_mode": "MANUAL",
            "pipeline": None,
            "assign_role": ROLE_VALIDATOR,
            "event_subscriptions": [],
        },
        {
            "key": "CommitteeReview",
            "name": "Human review",
            "description": (
                "governance_path=human_review — opens a Governance Action in the "
                "Actions inbox for formal accept/reject"
            ),
            "execution_mode": "MANUAL",
            "pipeline": None,
            "assign_role": ROLE_VALIDATOR,
            "event_subscriptions": [],
        },
        {
            "key": "Approved",
            "name": "Approved",
            "description": "Terminal — model validated for use",
            "execution_mode": "MANUAL",
            "pipeline": None,
        },
        {
            "key": "Rework",
            "name": "Rework",
            "description": "Automatic rework package, then loop back to assessment",
            "execution_mode": "AUTOMATIC",
            "pipeline": "rework_assessment",
            "input_mapping": {
                "model_name": "task.data.model_name",
                "rework_notes": "task.data.rework_notes",
            },
            "output_contract": {
                "required": ["status"],
                "properties": {"status": {"type": "string"}},
            },
            "event_subscriptions": [],
        },
        {
            "key": "Rejected",
            "name": "Rejected",
            "description": "Terminal — validation failed or declined",
            "execution_mode": "MANUAL",
            "pipeline": None,
        },
    ],
    "transitions": [
        {
            "key": "Submitted->Assessment",
            "from_state": "Submitted",
            "to_state": "Assessment",
            "mode": "AUTOMATIC",
            "conditions": {"==": [{"var": "outputs.Submitted.documents_valid"}, True]},
        },
        {
            "key": "Submitted->Rejected",
            "from_state": "Submitted",
            "to_state": "Rejected",
            "mode": "AUTOMATIC",
            "conditions": {"==": [{"var": "outputs.Submitted.documents_valid"}, False]},
        },
        # --- After assessment: path switch on task.data.governance_path ---
        {
            "key": "Assessment->Review",
            "from_state": "Assessment",
            "to_state": "Review",
            "mode": "AUTOMATIC",
            "conditions": {
                "and": [
                    _ASSESSMENT_PASSED,
                    # Default / automatic (anything other than manual|human_review)
                    {"!=": [{"var": "task.data.governance_path"}, "manual"]},
                    {"!=": [{"var": "task.data.governance_path"}, "human_review"]},
                ]
            },
        },
        {
            "key": "Assessment->ManualDecision",
            "from_state": "Assessment",
            "to_state": "ManualDecision",
            "mode": "AUTOMATIC",
            "conditions": {
                "and": [
                    _ASSESSMENT_PASSED,
                    {"==": [{"var": "task.data.governance_path"}, "manual"]},
                ]
            },
        },
        {
            "key": "Assessment->CommitteeReview",
            "from_state": "Assessment",
            "to_state": "CommitteeReview",
            "mode": "AUTOMATIC",
            "conditions": {
                "and": [
                    _ASSESSMENT_PASSED,
                    {"==": [{"var": "task.data.governance_path"}, "human_review"]},
                ]
            },
        },
        {
            "key": "Assessment->Rework",
            "from_state": "Assessment",
            "to_state": "Rework",
            "mode": "AUTOMATIC",
            # Only the first low score — avoids Assessment⇄Rework loops.
            "conditions": {
                "and": [
                    {"<": [{"var": "outputs.Assessment.score"}, 0.7]},
                    {"!": [{"var": "outputs.Rework.status"}]},
                ]
            },
        },
        # --- Path A: automatic UDF accept/reject ---
        {
            "key": "Review->Approved",
            "from_state": "Review",
            "to_state": "Approved",
            "mode": "AUTOMATIC",
            "conditions": {"==": [{"var": "outputs.Review.approved"}, True]},
        },
        {
            "key": "Review->Rejected",
            "from_state": "Review",
            "to_state": "Rejected",
            "mode": "AUTOMATIC",
            "conditions": {"==": [{"var": "outputs.Review.approved"}, False]},
        },
        # --- Path B: manual transition buttons ---
        {
            "key": "ManualDecision->Approved",
            "from_state": "ManualDecision",
            "to_state": "Approved",
            "mode": "MANUAL_ONLY",
            "conditions": True,
        },
        {
            "key": "ManualDecision->Rejected",
            "from_state": "ManualDecision",
            "to_state": "Rejected",
            "mode": "MANUAL_ONLY",
            "conditions": True,
        },
        # --- Path C: human review inbox (Governance Action) ---
        {
            "key": "CommitteeReview->Approved",
            "from_state": "CommitteeReview",
            "to_state": "Approved",
            "mode": "HUMAN_REVIEW",
            "conditions": True,
            "review_configuration": {
                "title": "Committee review — approve or reject release",
                "description": (
                    "Formal human review. Submit Approve→Approved or Reject→Rejected "
                    "from the Actions inbox."
                ),
            },
        },
        {
            "key": "CommitteeReview->Rejected",
            "from_state": "CommitteeReview",
            "to_state": "Rejected",
            "mode": "MANUAL_ONLY",
            "conditions": True,
        },
        {
            "key": "Rework->Assessment",
            "from_state": "Rework",
            "to_state": "Assessment",
            "mode": "AUTOMATIC",
            "conditions": True,
        },
    ],
}


# Lightweight alternate path: developer intake → validator handoff (no UDF)
INGESTION_FLOW_DRAFT = {
    "initial_state": "Ingestion",
    "metadata": {"showcase": True, "caption": "Manual handoff path (no pipelines)"},
    "event_definitions": [],
    "states": [
        {
            "key": "Ingestion",
            "name": "Model ingestion",
            "execution_mode": "MANUAL",
            "pipeline": None,
            "assign_role": ROLE_DEVELOPER,
            "event_subscriptions": [],
        },
        {
            "key": "Validation",
            "name": "Validation",
            "execution_mode": "MANUAL",
            "pipeline": None,
            "assign_role": ROLE_VALIDATOR,
            "event_subscriptions": [],
        },
        {
            "key": "Approved",
            "name": "Approved",
            "execution_mode": "MANUAL",
            "pipeline": None,
        },
        {
            "key": "Rejected",
            "name": "Rejected",
            "execution_mode": "MANUAL",
            "pipeline": None,
        },
    ],
    "transitions": [
        {
            "key": "Ingestion->Validation",
            "from_state": "Ingestion",
            "to_state": "Validation",
            "mode": "MANUAL_ONLY",
            "conditions": True,
        },
        {
            "key": "Validation->Approved",
            "from_state": "Validation",
            "to_state": "Approved",
            "mode": "MANUAL_ONLY",
            "conditions": True,
        },
        {
            "key": "Validation->Rejected",
            "from_state": "Validation",
            "to_state": "Rejected",
            "mode": "MANUAL_ONLY",
            "conditions": True,
        },
    ],
}


class Command(BaseCommand):
    help = "Seed the Model Validation showcase (template, flow, UDFs, registries, sample task)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--tenant",
            default="",
            help="Tenant slug to seed (required when MULTI_TENANT=1 unless already bound)",
        )
        parser.add_argument(
            "--no-sample-task",
            action="store_true",
            help="Skip creating the sample showcase task",
        )

    def handle(self, *args, **options):
        from django.conf import settings

        tenant_slug = (options.get("tenant") or "").strip()
        self._no_sample = bool(options.get("no_sample_task"))
        if getattr(settings, "MULTI_TENANT", False) and tenant_slug:
            from tenancy.connection import ensure_tenant_connection
            from tenancy.context import clear_current_tenant, set_current_tenant
            from tenancy.models import Tenant

            tenant = Tenant.objects.using("shared").filter(slug=tenant_slug).first()
            if tenant is None:
                raise SystemExit(f"Unknown tenant slug: {tenant_slug}")
            ensure_tenant_connection(tenant)
            set_current_tenant(tenant)
            try:
                self._seed()
            finally:
                clear_current_tenant()
            return
        self._seed()

    def _seed(self):
        roles = _ensure_role_groups()
        user = _ensure_user(
            "admin",
            "admin",
            groups=[roles[ROLE_ADMIN]],
            staff=True,
            superuser=True,
        )
        developer = _ensure_user(
            "developer",
            "developer",
            groups=[roles[ROLE_DEVELOPER]],
        )
        validator_user = _ensure_user(
            "validator",
            "validator",
            groups=[roles[ROLE_VALIDATOR]],
        )

        from django.conf import settings as dj_settings
        from runtime.gitops import ensure_package_repo

        udf_specs = [
            (
                "document_validation",
                "Document Validation",
                "Checks supporting docs and pulls Data Registry context (warpdrive).",
                DOC_VALIDATION_SRC,
                [
                    {"name": "documents_valid", "media_type": "boolean"},
                    {"name": "status", "media_type": "string"},
                    {"name": "data_asset", "media_type": "json"},
                    {"name": "registry_sources", "media_type": "json"},
                    {"name": "validation_report", "media_type": "html"},
                ],
            ),
            (
                "model_assessment",
                "Model Assessment",
                "Scores the model using Model Registry metrics + task inputs (warpdrive).",
                MODEL_ASSESSMENT_SRC,
                [
                    {"name": "score", "media_type": "number"},
                    {"name": "status", "media_type": "string"},
                    {"name": "model_asset", "media_type": "json"},
                    {"name": "registry_sources", "media_type": "json"},
                    {"name": "assessment_report", "media_type": "html"},
                ],
            ),
            (
                "rework_assessment",
                "Rework Assessment",
                "Packages rework notes then returns to assessment (warpdrive).",
                REWORK_SRC,
                [
                    {"name": "status", "media_type": "string"},
                    {"name": "rework_notes", "media_type": "html"},
                ],
            ),
            (
                "final_signoff",
                "Final Sign-off",
                "Automated release gate; re-reads Model Registry for the sign-off record.",
                FINAL_SIGNOFF_SRC,
                [
                    {"name": "approved", "media_type": "boolean"},
                    {"name": "status", "media_type": "string"},
                    {"name": "model_asset", "media_type": "json"},
                    {"name": "registry_sources", "media_type": "json"},
                    {"name": "signoff_report", "media_type": "html"},
                ],
            ),
        ]
        for key, name, desc, src, outs in udf_specs:
            pkg, _ = UdfPackage.objects.update_or_create(
                key=key,
                defaults={
                    "name": name,
                    "description": desc,
                    "language": "python",
                    "entrypoint": "main.py",
                    "source_kind": UdfPackage.SourceKind.GIT,
                    "source_code": src,
                    "git_ref": "main",
                    "outputs": outs,
                    "created_by": user,
                },
            )
            if getattr(dj_settings, "GITSERVER_ENABLED", False):
                try:
                    ensure_package_repo(pkg)
                except Exception as exc:  # noqa: BLE001
                    self.stdout.write(self.style.WARNING(f"git seed {key}: {exc}"))

        template, _ = TaskTemplate.objects.update_or_create(
            name="Model Validation Request",
            defaults={
                "description": (
                    "Showcase template: set governance_path to automatic, manual, or "
                    "human_review to demonstrate the three decision styles."
                ),
                "draft": DEMO_TEMPLATE_DRAFT,
                "created_by": user,
            },
        )
        flow, _ = GovernanceFlow.objects.update_or_create(
            name="Standard Model Governance",
            defaults={
                "description": (
                    "Shared document checks + assessment, then branches on "
                    "governance_path: automatic (UDF sign-off), manual (Approve/Reject "
                    "buttons), or human_review (Actions inbox)."
                ),
                "draft": DEMO_FLOW_DRAFT,
                "created_by": validator_user,
            },
        )
        ingestion_flow, _ = GovernanceFlow.objects.update_or_create(
            name="Model Ingestion & Validation",
            defaults={
                "description": (
                    "Manual alternate: developer ingestion then validator handoff "
                    "(no UDF pipelines)."
                ),
                "draft": INGESTION_FLOW_DRAFT,
                "created_by": validator_user,
            },
        )
        TemplateFlowLink.objects.get_or_create(template=template, flow=flow)
        TemplateFlowLink.objects.get_or_create(template=template, flow=ingestion_flow)
        tv = publish_template(template, user=user)
        fv = publish_flow(flow, user=validator_user)
        publish_flow(ingestion_flow, user=validator_user)

        DataAsset.objects.update_or_create(
            key="validation_features",
            defaults={
                "name": "Validation feature store",
                "description": "Feature table used by document/model validation checks",
                "media_type": "table",
                "location": "s3://causality-demo/features/validation/",
                "schema": {
                    "fields": [
                        {"name": "entity_id", "type": "string"},
                        {"name": "score_input", "type": "number"},
                        {"name": "as_of_date", "type": "string"},
                    ]
                },
                "tags": ["demo", "features", "showcase"],
                "created_by": user,
            },
        )
        DataAsset.objects.update_or_create(
            key="model_card_docs",
            defaults={
                "name": "Model card document pack",
                "description": "Canonical supporting documents for validation intake",
                "media_type": "file",
                "location": "s3://causality-demo/docs/model-cards/",
                "schema": {},
                "tags": ["demo", "docs", "showcase"],
                "created_by": user,
            },
        )
        ModelAsset.objects.update_or_create(
            key="risk_score_v1",
            defaults={
                "name": "Risk Score Model",
                "description": "Production risk model used by the showcase assessment UDF",
                "framework": "sklearn",
                "version": "1.0.0",
                "stage": "production",
                "artifact_uri": "s3://causality-demo/models/risk_score/1.0.0/",
                "metrics": {"auc": 0.91, "ks": 0.42, "psi": 0.08},
                "tags": ["demo", "risk", "showcase"],
                "created_by": user,
            },
        )
        ModelAsset.objects.update_or_create(
            key="fraud_ranker_v2",
            defaults={
                "name": "Fraud Ranker",
                "description": "Secondary model for alternate showcase runs",
                "framework": "xgboost",
                "version": "2.1.0",
                "stage": "staging",
                "artifact_uri": "s3://causality-demo/models/fraud_ranker/2.1.0/",
                "metrics": {"auc": 0.86, "recall@1pct": 0.55},
                "tags": ["demo", "fraud", "showcase"],
                "created_by": user,
            },
        )

        sample_id = ""
        if not self._no_sample:
            sample_id = self._seed_sample_task(
                tv=tv, fv=fv, developer=developer, admin=user
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded template_version={tv.id} v{tv.version}, "
                f"flow_version={fv.id} v{fv.version}, registries"
                + (f", sample_task={sample_id}" if sample_id else "")
                + "; admin/admin, developer/developer, validator/validator"
            )
        )

    def _seed_sample_task(self, *, tv, fv, developer, admin) -> str:
        """Create three showcase tasks — one per governance_path."""
        from django.conf import settings

        from tasks.models import TaskInstance
        from tasks.services import create_task

        # Drop prior showcase tasks so reseed always exercises the new published flow.
        TaskInstance.objects.filter(title__startswith="Showcase:").delete()

        base = {
            "model_name": "Risk Score Model",
            "model_version": "1.0.0",
            "model_registry_key": "risk_score_v1",
            "dataset_key": "validation_features",
            "risk_tier": "high",
            "business_unit": "Credit Risk",
            "model_file_uri": "s3://causality-demo/models/risk_score/1.0.0/model.pkl",
            "supporting_docs_uri": "s3://causality-demo/docs/model-cards/risk_score_v1.pdf",
            "requester": "developer",
            "rework_notes": "Automated remediation pack applied for demo.",
        }
        stub = None
        # Unit/async-off tests rely on stubs; in compose (queue on) real UDFs run.
        if not getattr(settings, "USE_RUNTIME_QUEUE", True):
            stub = {
                "documents_valid": True,
                "score": 0.91,
                "status": "ok",
                "approved": True,
                "tier": "high",
            }

        paths = [
            (
                "automatic",
                "Showcase: automatic accept/reject",
                developer,
            ),
            (
                "manual",
                "Showcase: manual accept/reject",
                developer,
            ),
            (
                "human_review",
                "Showcase: human review inbox",
                developer,
            ),
        ]
        ids: list[str] = []
        for path, title, assignee in paths:
            data = {**base, "governance_path": path}
            if stub is not None:
                data["_stub"] = dict(stub)
            task = create_task(
                template_version=tv,
                flow_version=fv,
                data=data,
                user=developer,
                title=title,
                assignee=assignee,
            )
            ids.append(task.display_id or str(task.id))
        return ", ".join(ids)
