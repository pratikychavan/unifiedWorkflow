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
    # Missing docs → fail; otherwise accept demo URIs / any non-empty path
    if not uri:
        return False
    return True


def run(inputs: dict) -> dict:
    model_name = inputs.get("model_name") or "unknown"
    model_version = inputs.get("model_version") or ""
    dataset_key = inputs.get("dataset_key") or "validation_features"
    asset = {}
    try:
        asset = load_data_asset(dataset_key)
    except Exception as exc:  # noqa: BLE001
        asset = {"key": dataset_key, "error": str(exc)}

    ok = _docs_look_valid(inputs)
    loc = asset.get("location") or "(registry unavailable)"
    report = f"""
<section style="font-family:IBM Plex Sans,system-ui,sans-serif;padding:1rem;
  border:1px solid #c9d3df;background:#f8fbff;border-radius:8px">
  <h2 style="margin:0 0 .5rem;color:#0f1c2e">Document validation</h2>
  <p style="margin:0 0 .75rem;color:#5b6b7c">
    Model <strong>{model_name}</strong> @ <code>{model_version}</code>
  </p>
  <ul style="margin:0;padding-left:1.2rem;color:#0f1c2e">
    <li>Supporting docs URI: <code>{inputs.get("supporting_docs_uri") or "(none)"}</code></li>
    <li>Dataset: <code>{asset.get("key", dataset_key)}</code> → <code>{loc}</code></li>
    <li>Result: <strong>{"PASS" if ok else "FAIL"}</strong></li>
  </ul>
</section>
""".strip()

    return {
        "documents_valid": ok,
        "status": "ok" if ok else "failed",
        "model_name": model_name,
        "dataset_key": asset.get("key", dataset_key),
        "validation_report": {"media_type": "html", "html": report},
        "checks": {
            "docs_present": bool((inputs.get("supporting_docs_uri") or "").strip()),
            "registry_ok": "error" not in asset,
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
    # Deterministic demo score from version string
    version = str(inputs.get("model_version") or "1.0")
    bump = (sum(ord(c) for c in version) % 20) / 100.0
    return round(0.78 + bump, 3)


def run(inputs: dict) -> dict:
    model_name = inputs.get("model_name") or "unknown"
    model_key = inputs.get("model_registry_key") or "risk_score_v1"
    model = {}
    try:
        model = load_model_asset(model_key)
    except Exception as exc:  # noqa: BLE001
        model = {"key": model_key, "error": str(exc), "metrics": {}}

    score = _score_for(inputs, model)
    tier = "high" if score >= 0.85 else ("medium" if score >= 0.7 else "low")
    prior = inputs.get("prior_status") or ""
    report = f"""
<section style="font-family:IBM Plex Sans,system-ui,sans-serif;padding:1rem;
  border:1px solid #c9d3df;background:#f3f6f9;border-radius:8px">
  <h2 style="margin:0 0 .5rem;color:#0f1c2e">Model assessment</h2>
  <p style="margin:0 0 .75rem;color:#5b6b7c">
    <strong>{model.get("name") or model_name}</strong>
    · registry <code>{model.get("key", model_key)}</code>
    · stage <code>{model.get("stage") or "n/a"}</code>
  </p>
  <div style="font-size:2rem;font-weight:700;color:#1a5fbf;margin:.25rem 0 .75rem">
    {score:.3f}
    <span style="font-size:.9rem;color:#5b6b7c;font-weight:500">({tier} confidence)</span>
  </div>
  <ul style="margin:0;padding-left:1.2rem;color:#0f1c2e">
    <li>Prior doc status: <code>{prior or "n/a"}</code></li>
    <li>Framework: <code>{model.get("framework") or "n/a"}</code></li>
    <li>Artifact: <code>{model.get("artifact_uri") or "n/a"}</code></li>
    <li>Thresholds: auto-review ≥ 0.70 · prefer ≥ 0.85</li>
  </ul>
</section>
""".strip()

    return {
        "score": score,
        "status": "ok",
        "tier": tier,
        "prior_status": prior,
        "model_name": model_name,
        "model_registry_key": model.get("key", model_key),
        "assessment_report": {"media_type": "html", "html": report},
        "metrics": model.get("metrics") or {},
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

DEMO_TEMPLATE_DRAFT = {
    "fields": [
        {"name": "model_name", "type": "string", "required": True},
        {"name": "model_version", "type": "string", "required": True},
        {
            "name": "model_registry_key",
            "type": "string",
            "required": False,
            "description": "Key in the Model Registry (e.g. risk_score_v1)",
        },
        {
            "name": "dataset_key",
            "type": "string",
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
            "End-to-end model validation: auto document checks → assessment "
            "→ human review / external events → approve, reject, or rework."
        ),
    },
}

DEMO_FLOW_DRAFT = {
    "initial_state": "Submitted",
    "metadata": {
        "showcase": True,
        "caption": "Fully automated model validation with HITL + external events",
    },
    "event_definitions": [
        {
            "event_type": "EXTERNAL_APPROVAL_RECEIVED",
            "description": "Callback from an external approval system",
            "payload_schema": {"required": ["approved"]},
        },
        {
            "event_type": "MODEL_METRICS_UPDATED",
            "description": "Upstream metrics refresh while in review",
            "payload_schema": {"required": ["score"]},
        },
    ],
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
            "name": "Validator review",
            "description": "Human review (or external approval event) before release",
            "execution_mode": "MANUAL",
            "pipeline": None,
            "assign_role": ROLE_VALIDATOR,
            "event_subscriptions": [
                {
                    "event_type": "EXTERNAL_APPROVAL_RECEIVED",
                    "action": "EVALUATE_TRANSITION",
                },
                {
                    "event_type": "MODEL_METRICS_UPDATED",
                    "action": "EVALUATE_TRANSITION",
                },
            ],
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
        {
            "key": "Assessment->Review",
            "from_state": "Assessment",
            "to_state": "Review",
            "mode": "AUTOMATIC",
            "conditions": {">=": [{"var": "outputs.Assessment.score"}, 0.7]},
        },
        {
            "key": "Assessment->HITL",
            "from_state": "Assessment",
            "to_state": "Review",
            "mode": "HUMAN_REVIEW",
            "conditions": {"<": [{"var": "outputs.Assessment.score"}, 0.7]},
            "review_configuration": {
                "title": "Low assessment score — human gate",
                "description": (
                    "Score is below 0.70. Approve to continue to Review, "
                    "or reject / request changes."
                ),
            },
        },
        {
            "key": "Review->Approved",
            "from_state": "Review",
            "to_state": "Approved",
            "mode": "HUMAN_REVIEW",
            "conditions": True,
            "review_configuration": {
                "title": "Approve model validation",
                "description": "Release the model, send to rework, or reject.",
            },
        },
        {
            "key": "Review->Approved-auto-event",
            "from_state": "Review",
            "to_state": "Approved",
            "mode": "AUTOMATIC",
            "conditions": {"==": [{"var": "event.payload.approved"}, True]},
        },
        {
            "key": "Review->Rework",
            "from_state": "Review",
            "to_state": "Rework",
            "mode": "MANUAL_ONLY",
            "conditions": True,
        },
        {
            "key": "Review->Rejected",
            "from_state": "Review",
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
                    {"name": "validation_report", "media_type": "html"},
                ],
            ),
            (
                "model_assessment",
                "Model Assessment",
                "Scores the model using registry metrics + task inputs (warpdrive).",
                MODEL_ASSESSMENT_SRC,
                [
                    {"name": "score", "media_type": "number"},
                    {"name": "status", "media_type": "string"},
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
                    "Showcase template: register a model for automated validation, "
                    "assessment, and governed release."
                ),
                "draft": DEMO_TEMPLATE_DRAFT,
                "created_by": user,
            },
        )
        flow, _ = GovernanceFlow.objects.update_or_create(
            name="Standard Model Governance",
            defaults={
                "description": (
                    "Fully automated path: document checks → model score → "
                    "validator HITL / external approval → approve, reject, or rework loop."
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
                "location": "s3://nimbus-demo/features/validation/",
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
                "location": "s3://nimbus-demo/docs/model-cards/",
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
                "artifact_uri": "s3://nimbus-demo/models/risk_score/1.0.0/",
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
                "artifact_uri": "s3://nimbus-demo/models/fraud_ranker/2.1.0/",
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
        """Create one showcase task that exercises the automated path."""
        from tasks.models import TaskInstance
        from tasks.services import create_task

        existing = (
            TaskInstance.objects.filter(title__startswith="Showcase:")
            .order_by("-created_at")
            .first()
        )
        if existing:
            return existing.display_id or str(existing.id)

        from django.conf import settings

        data = {
            "model_name": "Risk Score Model",
            "model_version": "1.0.0",
            "model_registry_key": "risk_score_v1",
            "dataset_key": "validation_features",
            "risk_tier": "high",
            "business_unit": "Credit Risk",
            "model_file_uri": "s3://nimbus-demo/models/risk_score/1.0.0/model.pkl",
            "supporting_docs_uri": "s3://nimbus-demo/docs/model-cards/risk_score_v1.pdf",
            "requester": "developer",
        }
        # Unit/async-off tests rely on stubs; in compose (queue on) real UDFs run.
        if not getattr(settings, "USE_RUNTIME_QUEUE", True):
            data["_stub"] = {"documents_valid": True, "score": 0.91, "status": "ok"}

        task = create_task(
            template_version=tv,
            flow_version=fv,
            data=data,
            user=developer,
            title="Showcase: Risk Score Model validation",
            assignee=developer,
        )
        return task.display_id or str(task.id)
