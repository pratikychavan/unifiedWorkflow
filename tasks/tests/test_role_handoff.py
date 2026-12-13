from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase

from common.rbac import ROLE_DEVELOPER, ROLE_VALIDATOR
from config.management.commands.seed_demo import (
    DEMO_TEMPLATE_DRAFT,
    INGESTION_FLOW_DRAFT,
)
from config.models import GovernanceFlow, TaskTemplate
from config.services import publish_flow, publish_template
from tasks.services import create_task, manual_transition

User = get_user_model()


class RoleHandoffTests(TestCase):
    def setUp(self):
        self.dev_group, _ = Group.objects.get_or_create(name=ROLE_DEVELOPER)
        self.val_group, _ = Group.objects.get_or_create(name=ROLE_VALIDATOR)
        self.developer = User.objects.create_user(username="developer", password="x")
        self.developer.groups.add(self.dev_group)
        self.validator = User.objects.create_user(username="validator", password="x")
        self.validator.groups.add(self.val_group)

        template = TaskTemplate.objects.create(
            name="Ingestion Template", draft=DEMO_TEMPLATE_DRAFT
        )
        flow = GovernanceFlow.objects.create(
            name="Ingestion Flow", draft=INGESTION_FLOW_DRAFT
        )
        self.tv = publish_template(template, user=self.developer)
        self.fv = publish_flow(flow, user=self.validator)

    def test_ingestion_assigns_developer_validation_assigns_validator(self):
        task = create_task(
            template_version=self.tv,
            flow_version=self.fv,
            data={
                "model_name": "risk",
                "model_version": "1",
                "model_file_uri": "s3://bucket/model.pkl",
                "supporting_docs_uri": "s3://bucket/docs.zip",
            },
            user=self.developer,
            title="Ingest risk model",
            assignee=self.developer,
        )
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "Ingestion")
        self.assertEqual(task.assignee_id, self.developer.id)
        self.assertEqual(task.created_by_id, self.developer.id)

        task = manual_transition(
            task,
            to_state="Validation",
            expected_revision=task.state_revision,
            user=self.developer,
        )
        task.refresh_from_db()
        self.assertEqual(task.current_state_key, "Validation")
        self.assertEqual(task.assignee_id, self.validator.id)
