from django.contrib.auth import get_user_model
from django.test import TestCase

from config.management.commands.seed_demo import DEMO_FLOW_DRAFT, DEMO_TEMPLATE_DRAFT
from config.models import GovernanceFlow, TaskTemplate, TemplateFlowLink
from config.services import publish_flow, publish_template
from executions.services import start_pipeline_execution
from pipelines.models import UserDefinedFunction
from tasks.bindings import set_state_binding
from tasks.services import create_task

User = get_user_model()


class TaskBindingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="u", password="p")
        self.template = TaskTemplate.objects.create(
            name="T", draft=DEMO_TEMPLATE_DRAFT
        )
        draft = dict(DEMO_TEMPLATE_DRAFT)
        draft["fields"] = list(draft["fields"]) + [
            {"name": "last_status", "type": "string", "required": False}
        ]
        self.template.draft = draft
        self.template.save()
        self.flow = GovernanceFlow.objects.create(name="F", draft=DEMO_FLOW_DRAFT)
        TemplateFlowLink.objects.create(template=self.template, flow=self.flow)
        self.tv = publish_template(self.template)
        self.fv = publish_flow(self.flow)

        UserDefinedFunction.objects.create(
            key="document_validation",
            name="Validate",
            outputs=[
                {
                    "name": "documents_valid",
                    "media_type": "boolean",
                    "placeholder": "true",
                },
                {"name": "status", "media_type": "string", "placeholder": "ok"},
            ],
        )

    def test_binding_maps_fields_and_auto_transitions(self):
        task = create_task(
            template_version=self.tv,
            flow_version=self.fv,
            data={
                "model_name": "m",
                "model_version": "1",
                "_stub": {"documents_valid": True, "score": 0.95},
            },
            user=self.user,
        )
        task.current_state_key = "Submitted"
        task.save(update_fields=["current_state_key"])

        set_state_binding(
            task,
            "Submitted",
            {
                "udf_key": "document_validation",
                "output_field_map": {"status": "last_status"},
                "auto_transitions": [
                    {
                        "output_key": "documents_valid",
                        "operator": "eq",
                        "value": "true",
                        "to_state": "Assessment",
                    }
                ],
            },
            actor=self.user,
        )
        start_pipeline_execution(
            task, trigger_source="MANUAL", actor=self.user, evaluate_after=True
        )
        task.refresh_from_db()
        self.assertEqual(task.data.get("last_status"), "ok")
        self.assertNotEqual(task.current_state_key, "Submitted")

    def test_input_mapping_from_prior_state_outputs(self):
        UserDefinedFunction.objects.create(
            key="model_assessment",
            name="Assess",
            outputs=[
                {"name": "score", "media_type": "number", "placeholder": "0.9"},
                {"name": "status", "media_type": "string", "placeholder": "ok"},
            ],
        )
        task = create_task(
            template_version=self.tv,
            flow_version=self.fv,
            data={
                "model_name": "m",
                "model_version": "1",
                "_stub": {"documents_valid": True, "score": 0.95, "status": "ok"},
            },
            user=self.user,
        )
        # Run Submitted so prior outputs exist, then bind Assessment to consume them.
        task.current_state_key = "Submitted"
        task.save(update_fields=["current_state_key"])
        set_state_binding(
            task,
            "Submitted",
            {"udf_key": "document_validation", "output_field_map": {}, "auto_transitions": []},
            actor=self.user,
        )
        start_pipeline_execution(
            task, trigger_source="MANUAL", actor=self.user, evaluate_after=False
        )

        task.current_state_key = "Assessment"
        task.state_revision = task.state_revision  # no-op keep
        task.save(update_fields=["current_state_key"])
        set_state_binding(
            task,
            "Assessment",
            {
                "udf_key": "model_assessment",
                "input_mapping": {
                    "prior_status": "outputs.Submitted.status",
                    "model_name": "task.data.model_name",
                },
                "output_field_map": {},
                "auto_transitions": [],
            },
            actor=self.user,
        )
        execution = start_pipeline_execution(
            task, trigger_source="MANUAL", actor=self.user, evaluate_after=False
        )
        self.assertEqual(execution.input_snapshot.get("prior_status"), "ok")
        self.assertEqual(execution.input_snapshot.get("model_name"), "m")
        # Confirm we did not need to map Submitted.status into task.data
        self.assertNotIn("prior_status", task.data or {})
