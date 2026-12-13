import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="UdfPackage",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("key", models.SlugField(max_length=128, unique=True)),
                ("name", models.CharField(max_length=255)),
                ("description", models.TextField(blank=True, default="")),
                ("language", models.CharField(blank=True, default="python", max_length=64)),
                ("entrypoint", models.CharField(default="main.py", max_length=255)),
                (
                    "source_kind",
                    models.CharField(
                        choices=[
                            ("inline", "Inline"),
                            ("git", "Git"),
                            ("upload", "Upload"),
                        ],
                        default="inline",
                        max_length=16,
                    ),
                ),
                (
                    "source_code",
                    models.TextField(
                        blank=True,
                        default=(
                            "# UDF package\n"
                            "import json, sys\n"
                            "def run(inputs):\n"
                            "    return {\"echo\": inputs}\n"
                            "if __name__ == \"__main__\":\n"
                            "    inputs = json.load(sys.stdin)\n"
                            "    json.dump(run(inputs), sys.stdout)\n"
                        ),
                    ),
                ),
                ("git_url", models.CharField(blank=True, default="", max_length=512)),
                ("git_ref", models.CharField(blank=True, default="main", max_length=128)),
                ("archive_path", models.CharField(blank=True, default="", max_length=512)),
                ("outputs", models.JSONField(blank=True, default=list)),
                ("output_schema", models.JSONField(blank=True, default=dict)),
                (
                    "created_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="created_udf_packages",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ["name"]},
        ),
        migrations.CreateModel(
            name="RuntimeJob",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("execution_id", models.UUIDField(db_index=True)),
                ("package_key", models.CharField(blank=True, default="", max_length=128)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("PENDING", "Pending"),
                            ("RUNNING", "Running"),
                            ("COMPLETED", "Completed"),
                            ("FAILED", "Failed"),
                        ],
                        db_index=True,
                        default="PENDING",
                        max_length=16,
                    ),
                ),
                (
                    "correlation_token",
                    models.CharField(db_index=True, max_length=64, unique=True),
                ),
                ("workspace_path", models.CharField(blank=True, default="", max_length=512)),
                ("input_snapshot", models.JSONField(blank=True, default=dict)),
                ("outputs", models.JSONField(blank=True, default=dict)),
                ("error", models.TextField(blank=True, default="")),
                ("started_at", models.DateTimeField(blank=True, null=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("tenant_slug", models.CharField(blank=True, default="", max_length=64)),
                (
                    "package",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="jobs",
                        to="runtime.udfpackage",
                    ),
                ),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="RuntimeArtifact",
            fields=[
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("name", models.CharField(max_length=255)),
                (
                    "media_type",
                    models.CharField(
                        blank=True, default="application/octet-stream", max_length=64
                    ),
                ),
                ("relative_path", models.CharField(max_length=512)),
                ("size_bytes", models.PositiveIntegerField(default=0)),
                (
                    "job",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="artifacts",
                        to="runtime.runtimejob",
                    ),
                ),
            ],
            options={"ordering": ["name"]},
        ),
    ]
