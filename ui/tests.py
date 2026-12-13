from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import Client, TestCase

from config.management.commands.seed_demo import DEMO_FLOW_DRAFT, DEMO_TEMPLATE_DRAFT
from config.models import GovernanceFlow, TaskTemplate, TemplateFlowLink
from config.services import publish_flow, publish_template
from tasks.services import create_task

User = get_user_model()


class UiSmokeTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="admin", password="admin", is_superuser=True, is_staff=True
        )
        self.client = Client()
        self.client.login(username="admin", password="admin")
        self.template = TaskTemplate.objects.create(
            name="Model Validation Request", draft=DEMO_TEMPLATE_DRAFT
        )
        self.flow = GovernanceFlow.objects.create(
            name="Standard Model Governance", draft=DEMO_FLOW_DRAFT
        )
        TemplateFlowLink.objects.create(template=self.template, flow=self.flow)
        self.tv = publish_template(self.template, user=self.user)
        self.fv = publish_flow(self.flow, user=self.user)
        self.task = create_task(
            template_version=self.tv,
            flow_version=self.fv,
            data={
                "model_name": "m",
                "model_version": "1",
                "_stub": {"documents_valid": True, "score": 0.95},
            },
            user=self.user,
            title="Demo validation task",
        )

    def test_pages_render(self):
        paths = [
            "/ui/tasks/",
            "/ui/tasks/mine/",
            f"/ui/tasks/{self.task.id}/",
            "/ui/tasks/new/",
            "/ui/actions/",
            "/ui/templates/",
            f"/ui/templates/{self.template.id}/",
            "/ui/flows/",
            f"/ui/flows/{self.flow.id}/",
            "/ui/events/",
            "/ui/udfs/",
            "/ui/registries/data/",
            "/ui/registries/models/",
        ]
        # Superuser admin can open all config pages including UDFs.
        for path in paths:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, path)

    def test_login_required(self):
        c = Client()
        resp = c.get("/ui/tasks/")
        self.assertEqual(resp.status_code, 302)

    def test_root_redirects(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/ui/tasks/mine/", resp["Location"])

    def test_history_partial(self):
        resp = self.client.get(f"/ui/tasks/{self.task.id}/history/?kind=governance")
        self.assertEqual(resp.status_code, 200)

    def test_my_tasks_search(self):
        resp = self.client.get("/ui/tasks/mine/", {"q": self.task.display_id})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, self.task.display_id)
        resp = self.client.get("/ui/tasks/mine/", {"q": "Demo validation"})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Demo validation task")
        resp = self.client.get("/ui/tasks/mine/", {"q": "no-such-task"})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "No tasks match")

    def test_template_create_rbac(self):
        operator = User.objects.create_user(username="ops", password="ops")
        c = Client()
        c.login(username="ops", password="ops")
        resp = c.get("/ui/templates/")
        self.assertEqual(resp.status_code, 403)
        resp = c.get("/ui/templates/new/")
        self.assertEqual(resp.status_code, 403)
        resp = c.get("/ui/tasks/mine/")
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, "Task templates")
        self.assertNotContains(resp, "Flows")

        perm = Permission.objects.get(codename="manage_task_templates")
        operator.user_permissions.add(perm)
        # Permission cache on the user attached to the session is stale; re-login.
        c.logout()
        c.login(username="ops", password="ops")
        resp = c.get("/ui/templates/new/")
        self.assertEqual(resp.status_code, 200)
        resp = c.get("/ui/tasks/mine/")
        self.assertContains(resp, "Task templates")

    def test_flow_create_rbac(self):
        operator = User.objects.create_user(username="ops2", password="ops2")
        c = Client()
        c.login(username="ops2", password="ops2")
        resp = c.get("/ui/flows/")
        self.assertEqual(resp.status_code, 403)
        resp = c.get("/ui/flows/new/")
        self.assertEqual(resp.status_code, 403)
