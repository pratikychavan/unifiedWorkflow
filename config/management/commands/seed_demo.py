from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.management.base import BaseCommand

from common.rbac import ROLE_ADMIN, ROLE_DEVELOPER, ROLE_VALIDATOR
from config.models import GovernanceFlow, TaskTemplate, TemplateFlowLink
from config.services import publish_flow, publish_template
from pipelines.models import UserDefinedFunction
from registries.models import DataAsset, ModelAsset

User = get_user_model()


def _ensure_role_groups() -> dict[str, Group]:
    """Admin manages templates; Validator manages flows/automations; Developer executes tasks."""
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


DEMO_TEMPLATE_DRAFT = {
    "fields": [
        {"name": "model_name", "type": "string", "required": True},
        {"name": "model_version", "type": "string", "required": True},
        {"name": "model_file_uri", "type": "string", "required": False},
        {"name": "supporting_docs_uri", "type": "string", "required": False},
        {"name": "requester", "type": "string", "required": False},
    ],
    "validations": {},
    "metadata": {"domain": "model_validation"},
}

DEMO_FLOW_DRAFT = {
    "initial_state": "Submitted",
    "event_definitions": [
        {
            "event_type": "EXTERNAL_APPROVAL_RECEIVED",
            "description": "External approval callback",
            "payload_schema": {"required": ["approved"]},
        }
    ],
    "states": [
        {
            "key": "Submitted",
            "name": "Submitted",
            "execution_mode": "AUTOMATIC",
            "pipeline": "document_validation",
            "input_mapping": {
                "model_name": "task.data.model_name",
                "model_version": "task.data.model_version",
            },
            "output_contract": {
                "required": ["documents_valid", "status"],
                "properties": {
                    "documents_valid": {"type": "boolean"},
                    "status": {"type": "string"},
                },
            },
            "event_subscriptions": [],
        },
        {
            "key": "Assessment",
            "name": "Assessment",
            "execution_mode": "AUTOMATIC",
            "pipeline": "model_assessment",
            "input_mapping": {
                "model_name": "task.data.model_name",
                "prior_status": "outputs.Submitted.status",
            },
            "output_contract": {
                "required": ["score", "status"],
                "properties": {
                    "score": {"type": "number"},
                    "status": {"type": "string"},
                },
            },
            "event_subscriptions": [],
        },
        {
            "key": "Review",
            "name": "Review",
            "execution_mode": "MANUAL",
            "pipeline": None,
            "assign_role": ROLE_VALIDATOR,
            "event_subscriptions": [
                {
                    "event_type": "EXTERNAL_APPROVAL_RECEIVED",
                    "action": "EVALUATE_TRANSITION",
                }
            ],
        },
        {
            "key": "Approved",
            "name": "Approved",
            "execution_mode": "MANUAL",
            "pipeline": None,
        },
        {
            "key": "Rework",
            "name": "Rework",
            "execution_mode": "AUTOMATIC",
            "pipeline": "rework_assessment",
            "input_mapping": {"model_name": "task.data.model_name"},
            "output_contract": {
                "required": ["status"],
                "properties": {"status": {"type": "string"}},
            },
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
            "key": "Submitted->Assessment",
            "from_state": "Submitted",
            "to_state": "Assessment",
            "mode": "AUTOMATIC",
            "conditions": {"==": [{"var": "outputs.Submitted.documents_valid"}, True]},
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
                "title": "Review low assessment score",
                "description": "Score below threshold; human approval required",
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
                "description": "Approve or reject the validation request",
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


# Developer uploads model + docs; auto handoff to Validation (Validator role).
INGESTION_FLOW_DRAFT = {
    "initial_state": "Ingestion",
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
    help = "Seed demo Model Validation template and governance flow"

    def handle(self, *args, **options):
        roles = _ensure_role_groups()
        user = _ensure_user(
            "admin",
            "admin",
            groups=[roles[ROLE_ADMIN]],
            staff=True,
            superuser=True,
        )
        _ensure_user(
            "developer",
            "developer",
            groups=[roles[ROLE_DEVELOPER]],
        )
        _ensure_user(
            "validator",
            "validator",
            groups=[roles[ROLE_VALIDATOR]],
        )

        # UDFs are attached directly to flow states / task bindings (no pipeline layer)
        UserDefinedFunction.objects.update_or_create(
            key="document_validation",
            defaults={
                "name": "Document Validation",
                "description": "Placeholder document validation UDF",
                "language": "python",
                "placeholder_code": "def run(inputs):\n    return {'documents_valid': True, 'status': 'ok'}",
                "outputs": [
                    {
                        "name": "documents_valid",
                        "media_type": "boolean",
                        "description": "Whether documents passed checks",
                        "placeholder": "true",
                        "filename": "",
                        "mime_type": "",
                    },
                    {
                        "name": "status",
                        "media_type": "string",
                        "description": "Status",
                        "placeholder": "ok",
                        "filename": "",
                        "mime_type": "",
                    },
                    {
                        "name": "validation_report",
                        "media_type": "html",
                        "description": "Human-readable validation report",
                        "placeholder": "",
                        "filename": "",
                        "mime_type": "text/html",
                    },
                ],
                "created_by": user,
            },
        )
        UserDefinedFunction.objects.update_or_create(
            key="model_assessment",
            defaults={
                "name": "Model Assessment",
                "description": "Placeholder model assessment UDF",
                "language": "python",
                "placeholder_code": "def run(inputs):\n    return {'score': 0.9, 'status': 'ok'}",
                "outputs": [
                    {
                        "name": "score",
                        "media_type": "number",
                        "description": "Assessment score",
                        "placeholder": "0.9",
                        "filename": "",
                        "mime_type": "",
                    },
                    {
                        "name": "status",
                        "media_type": "string",
                        "description": "Status",
                        "placeholder": "ok",
                        "filename": "",
                        "mime_type": "",
                    },
                    {
                        "name": "score_chart",
                        "media_type": "image",
                        "description": "Placeholder score visualization",
                        "placeholder": "",
                        "filename": "",
                        "mime_type": "image/svg+xml",
                    },
                    {
                        "name": "assessment_pack",
                        "media_type": "file",
                        "description": "Downloadable assessment package",
                        "placeholder": "Assessment package (placeholder)\n",
                        "filename": "assessment.txt",
                        "mime_type": "text/plain",
                    },
                ],
                "created_by": user,
            },
        )
        UserDefinedFunction.objects.update_or_create(
            key="rework_assessment",
            defaults={
                "name": "Rework Assessment",
                "description": "Placeholder rework UDF",
                "language": "python",
                "placeholder_code": "def run(inputs):\n    return {'status': 'ok'}",
                "outputs": [
                    {
                        "name": "status",
                        "media_type": "string",
                        "description": "Rework status",
                        "placeholder": "ok",
                        "filename": "",
                        "mime_type": "",
                    },
                    {
                        "name": "rework_notes",
                        "media_type": "html",
                        "description": "Rework notes",
                        "placeholder": "",
                        "filename": "",
                        "mime_type": "text/html",
                    },
                ],
                "created_by": user,
            },
        )

        validator_user = User.objects.get(username="validator")

        template, _ = TaskTemplate.objects.update_or_create(
            name="Model Validation Request",
            defaults={
                "description": "Demo template for model validation / ingestion",
                "draft": DEMO_TEMPLATE_DRAFT,
                "created_by": user,
            },
        )
        flow, _ = GovernanceFlow.objects.update_or_create(
            name="Standard Model Governance",
            defaults={
                "description": "Automated assessment then validator review",
                "draft": DEMO_FLOW_DRAFT,
                "created_by": validator_user,
            },
        )
        ingestion_flow, _ = GovernanceFlow.objects.update_or_create(
            name="Model Ingestion & Validation",
            defaults={
                "description": (
                    "Developer uploads model + docs in Ingestion; "
                    "submit hands off to Validation (Validator role)."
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
                "description": "Feature table used by model validation checks",
                "media_type": "table",
                "location": "s3://nimbus-demo/features/validation/",
                "schema": {
                    "fields": [
                        {"name": "entity_id", "type": "string"},
                        {"name": "score_input", "type": "number"},
                    ]
                },
                "tags": ["demo", "features"],
                "created_by": user,
            },
        )
        ModelAsset.objects.update_or_create(
            key="risk_score_v1",
            defaults={
                "name": "Risk Score Model",
                "description": "Demo production risk model",
                "framework": "sklearn",
                "version": "1.0.0",
                "stage": "production",
                "artifact_uri": "s3://nimbus-demo/models/risk_score/1.0.0/",
                "metrics": {"auc": 0.91, "ks": 0.42},
                "tags": ["demo", "risk"],
                "created_by": user,
            },
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded template_version={tv.id} v{tv.version}, "
                f"flow_version={fv.id} v{fv.version}, registries; "
                f"admin/admin (Admin), developer/developer, validator/validator"
            )
        )
