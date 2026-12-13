from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from common.exceptions import StaleRevisionError
from config.management.commands.seed_demo import DEMO_FLOW_DRAFT, DEMO_TEMPLATE_DRAFT
from config.models import GovernanceFlow, TaskTemplate, TemplateFlowLink
from config.services import publish_flow, publish_template
from events.models import EventReceipt
from events.services import ingest_event
from executions.models import PipelineExecution
from executions.services import retry_execution
from hitl.models import GovernanceAction
from hitl.services import submit_decision
from tasks.models import TaskInstance
from tasks.services import create_task
from tasks.transitions import commit_transition

User = get_user_model()


class MVPAcceptanceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="reviewer", password="pass")
        self.admin = User.objects.create_superuser(
            username="admin", password="admin", email="a@example.com"
        )
        self.template = TaskTemplate.objects.create(
            name="Model Validation Request",
            draft=DEMO_TEMPLATE_DRAFT,
            created_by=self.admin,
        )
        self.flow = GovernanceFlow.objects.create(
            name="Standard Model Governance",
            draft=DEMO_FLOW_DRAFT,
            created_by=self.admin,
        )
        TemplateFlowLink.objects.create(template=self.template, flow=self.flow)
        self.tv = publish_template(self.template, user=self.admin)
        self.fv = publish_flow(self.flow, user=self.admin)

    def test_happy_path_auto_to_review_then_hitl_approve(self):
        task = create_task(
            template_version=self.tv,
            flow_version=self.fv,
            data={
                "model_name": "risk-model",
                "model_version": "1.0",
                "_stub": {"documents_valid": True, "score": 0.95},
            },
            user=self.admin,
        )
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "Review")
        self.assertGreaterEqual(task.state_revision, 3)
        self.assertTrue(
            PipelineExecution.objects.filter(
                task=task, state_key="Submitted", status=PipelineExecution.Status.COMPLETED
            ).exists()
        )
        self.assertTrue(
            PipelineExecution.objects.filter(
                task=task, state_key="Assessment", status=PipelineExecution.Status.COMPLETED
            ).exists()
        )
        action = GovernanceAction.objects.filter(
            task=task, state_key="Review", status=GovernanceAction.Status.OPEN
        ).first()
        self.assertIsNotNone(action)

        result = submit_decision(
            action,
            decision={"type": "approve", "to_state": "Approved"},
            expected_action_revision=action.action_revision,
            expected_task_revision=task.state_revision,
            user=self.user,
            comments="LGTM",
        )
        self.assertEqual(result["outcome"], "TRANSITIONED")
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "Approved")
        self.assertTrue(task.is_terminal)

    def test_low_score_creates_hitl_in_assessment(self):
        task = create_task(
            template_version=self.tv,
            flow_version=self.fv,
            data={
                "model_name": "risk-model",
                "model_version": "1.0",
                "_stub": {"documents_valid": True, "score": 0.4},
            },
            user=self.admin,
        )
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "Assessment")
        action = GovernanceAction.objects.filter(
            task=task, state_key="Assessment", status=GovernanceAction.Status.OPEN
        ).first()
        self.assertIsNotNone(action)

    def test_pipeline_failure_stays_in_state_and_retry_creates_new_record(self):
        task = create_task(
            template_version=self.tv,
            flow_version=self.fv,
            data={
                "model_name": "risk-model",
                "model_version": "1.0",
                "_stub": {"fail": True, "error": "boom"},
            },
            user=self.admin,
        )
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "Submitted")
        failed = PipelineExecution.objects.filter(
            task=task, status=PipelineExecution.Status.FAILED
        )
        self.assertEqual(failed.count(), 1)

        before = PipelineExecution.objects.filter(task=task).count()
        task.data["_stub"] = {"documents_valid": True, "score": 0.9}
        task.save(update_fields=["data"])
        retry = retry_execution(task, actor=self.admin)
        self.assertEqual(retry.trigger_source, PipelineExecution.TriggerSource.RETRY)
        self.assertGreater(PipelineExecution.objects.filter(task=task).count(), before)
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "Review")

    def test_occ_stale_transition_rejected(self):
        task = create_task(
            template_version=self.tv,
            flow_version=self.fv,
            data={
                "model_name": "risk-model",
                "model_version": "1.0",
                "_stub": {"documents_valid": True, "score": 0.95},
            },
            user=self.admin,
        )
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "Review")

        # Two in-memory views of Review @ same revision (competing ops)
        op_a = TaskInstance.objects.get(pk=task.pk)
        op_b = TaskInstance.objects.get(pk=task.pk)
        stale_revision = op_a.state_revision

        commit_transition(
            op_a,
            to_state="Approved",
            expected_revision=stale_revision,
            origin="event",
            actor=self.admin,
            trigger_state_entry=False,
        )

        # op_b still believes it is in Review; OCC must reject
        with self.assertRaises(StaleRevisionError):
            commit_transition(
                op_b,
                to_state="Rejected",
                expected_revision=stale_revision,
                origin="hitl",
                actor=self.user,
                trigger_state_entry=False,
            )
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "Approved")

    def test_event_idempotency_and_applicability(self):
        task = create_task(
            template_version=self.tv,
            flow_version=self.fv,
            data={
                "model_name": "risk-model",
                "model_version": "1.0",
                "_stub": {"documents_valid": True, "score": 0.95},
            },
            user=self.admin,
        )
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "Review")

        r1 = ingest_event(
            idempotency_key="evt-1",
            event_type="EXTERNAL_APPROVAL_RECEIVED",
            task_id=task.id,
            payload={"approved": True},
        )
        self.assertEqual(r1.status, EventReceipt.Status.PROCESSED)
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "Approved")

        r2 = ingest_event(
            idempotency_key="evt-1",
            event_type="EXTERNAL_APPROVAL_RECEIVED",
            task_id=task.id,
            payload={"approved": True},
        )
        self.assertEqual(r2.id, r1.id)

        # Event while terminal / not subscribed
        r3 = ingest_event(
            idempotency_key="evt-2",
            event_type="EXTERNAL_APPROVAL_RECEIVED",
            task_id=task.id,
            payload={"approved": True},
        )
        self.assertEqual(r3.status, EventReceipt.Status.INAPPLICABLE)

    def test_api_create_task(self):
        client = APIClient()
        client.force_authenticate(user=self.admin)
        resp = client.post(
            "/api/tasks/",
            {
                "template_version_id": str(self.tv.id),
                "flow_version_id": str(self.fv.id),
                "data": {
                    "model_name": "api-model",
                    "model_version": "2.0",
                    "_stub": {"documents_valid": True, "score": 0.88},
                },
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["current_state_key"], "Review")
        self.assertTrue(resp.data.get("display_id", "").startswith("TASK-"))
        self.assertTrue(resp.data.get("title"))

    def test_health(self):
        client = APIClient()
        resp = client.get("/health/")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["database"])
