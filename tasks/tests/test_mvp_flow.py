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

    def test_happy_path_fully_automatic_to_approved(self):
        task = create_task(
            template_version=self.tv,
            flow_version=self.fv,
            data={
                "model_name": "risk-model",
                "model_version": "1.0",
                "governance_path": "automatic",
                "_stub": {
                    "documents_valid": True,
                    "score": 0.95,
                    "status": "ok",
                    "approved": True,
                    "tier": "high",
                },
            },
            user=self.admin,
        )
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "Approved")
        self.assertTrue(task.is_terminal)
        self.assertGreaterEqual(task.state_revision, 4)
        for state in ("Submitted", "Assessment", "Review"):
            self.assertTrue(
                PipelineExecution.objects.filter(
                    task=task,
                    state_key=state,
                    status=PipelineExecution.Status.COMPLETED,
                ).exists(),
                msg=f"expected completed execution for {state}",
            )

    def test_manual_path_stops_for_accept_or_reject(self):
        from tasks.services import manual_transition

        task = create_task(
            template_version=self.tv,
            flow_version=self.fv,
            data={
                "model_name": "risk-model",
                "model_version": "1.0",
                "governance_path": "manual",
                "_stub": {
                    "documents_valid": True,
                    "score": 0.95,
                    "status": "ok",
                    "approved": True,
                    "tier": "high",
                },
            },
            user=self.admin,
        )
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "ManualDecision")
        self.assertFalse(task.is_terminal)

        manual_transition(
            task,
            to_state="Approved",
            expected_revision=task.state_revision,
            user=self.admin,
        )
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "Approved")

    def test_human_review_path_creates_governance_action(self):
        from hitl.models import GovernanceAction
        from hitl.services import submit_decision

        task = create_task(
            template_version=self.tv,
            flow_version=self.fv,
            data={
                "model_name": "risk-model",
                "model_version": "1.0",
                "governance_path": "human_review",
                "_stub": {
                    "documents_valid": True,
                    "score": 0.95,
                    "status": "ok",
                    "approved": True,
                    "tier": "high",
                },
            },
            user=self.admin,
        )
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "CommitteeReview")
        action = GovernanceAction.objects.filter(
            task=task, status=GovernanceAction.Status.OPEN
        ).first()
        self.assertIsNotNone(action)
        self.assertEqual(action.transition_key, "CommitteeReview->Approved")

        submit_decision(
            action,
            decision={"type": "approve", "to_state": "Approved"},
            expected_action_revision=action.action_revision,
            expected_task_revision=task.state_revision,
            user=self.user,
            comments="Looks good",
        )
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "Approved")

    def test_low_score_rework_then_auto_approve(self):
        task = create_task(
            template_version=self.tv,
            flow_version=self.fv,
            data={
                "model_name": "risk-model",
                "model_version": "1.0",
                "rework_notes": "Fix feature drift",
                "_stub": {
                    "documents_valid": True,
                    "score": 0.4,
                    "status": "ok",
                    "approved": True,
                    "tier": "low",
                },
            },
            user=self.admin,
        )
        task.refresh_from_db()
        # Low score → Rework → Assessment → Review (rework_ok) → Approved
        self.assertEqual(task.current_state_key, "Approved")
        self.assertTrue(
            PipelineExecution.objects.filter(
                task=task,
                state_key="Rework",
                status=PipelineExecution.Status.COMPLETED,
            ).exists()
        )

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
        task.data["_stub"] = {
            "documents_valid": True,
            "score": 0.9,
            "status": "ok",
            "approved": True,
        }
        task.save(update_fields=["data"])
        retry = retry_execution(task, actor=self.admin)
        self.assertEqual(retry.trigger_source, PipelineExecution.TriggerSource.RETRY)
        self.assertGreater(PipelineExecution.objects.filter(task=task).count(), before)
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "Approved")

    def test_occ_stale_transition_rejected(self):
        task = create_task(
            template_version=self.tv,
            flow_version=self.fv,
            data={
                "model_name": "risk-model",
                "model_version": "1.0",
                "_stub": {
                    "documents_valid": True,
                    "score": 0.95,
                    "status": "ok",
                    "approved": True,
                },
            },
            user=self.admin,
        )
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "Approved")

        # Competing transitions from Approved are invalid; use a mid-path OCC check
        # by recreating a task stopped before terminal via failed stub, then manual.
        mid = create_task(
            template_version=self.tv,
            flow_version=self.fv,
            data={
                "model_name": "risk-model",
                "model_version": "1.0",
                "_stub": {"fail": True, "error": "pause"},
            },
            user=self.admin,
        )
        mid.refresh_from_db()
        self.assertEqual(mid.current_state_key, "Submitted")
        op_a = TaskInstance.objects.get(pk=mid.pk)
        op_b = TaskInstance.objects.get(pk=mid.pk)
        stale_revision = op_a.state_revision

        commit_transition(
            op_a,
            to_state="Rejected",
            expected_revision=stale_revision,
            origin="event",
            actor=self.admin,
            trigger_state_entry=False,
        )

        with self.assertRaises(StaleRevisionError):
            commit_transition(
                op_b,
                to_state="Assessment",
                expected_revision=stale_revision,
                origin="hitl",
                actor=self.user,
                trigger_state_entry=False,
            )
        mid.refresh_from_db()
        self.assertEqual(mid.current_state_key, "Rejected")

    def test_event_inapplicable_on_terminal_auto_path(self):
        task = create_task(
            template_version=self.tv,
            flow_version=self.fv,
            data={
                "model_name": "risk-model",
                "model_version": "1.0",
                "_stub": {
                    "documents_valid": True,
                    "score": 0.95,
                    "status": "ok",
                    "approved": True,
                },
            },
            user=self.admin,
        )
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "Approved")

        r1 = ingest_event(
            idempotency_key="evt-1",
            event_type="EXTERNAL_APPROVAL_RECEIVED",
            task_id=task.id,
            payload={"approved": True},
        )
        self.assertIn(
            r1.status,
            {
                EventReceipt.Status.INAPPLICABLE,
                EventReceipt.Status.REJECTED,
            },
        )

        r2 = ingest_event(
            idempotency_key="evt-1",
            event_type="EXTERNAL_APPROVAL_RECEIVED",
            task_id=task.id,
            payload={"approved": True},
        )
        self.assertEqual(r2.id, r1.id)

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
                    "_stub": {
                        "documents_valid": True,
                        "score": 0.88,
                        "status": "ok",
                        "approved": True,
                    },
                },
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["current_state_key"], "Approved")
        self.assertTrue(resp.data.get("display_id", "").startswith("TASK-"))
        self.assertTrue(resp.data.get("title"))

    def test_health(self):
        client = APIClient()
        resp = client.get("/health/")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["database"])
