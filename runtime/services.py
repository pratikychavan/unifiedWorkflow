from __future__ import annotations

import secrets
import uuid
from pathlib import Path
from typing import Any

from django.conf import settings
from django.utils import timezone

from runtime.backends import get_workspace_backend
from runtime.models import RuntimeJob, UdfPackage
from tenancy.context import get_current_tenant
from tenancy.db import tenant_atomic


def _workspace_root(tenant_slug: str, job_id: uuid.UUID) -> Path:
    return Path(settings.MEDIA_ROOT) / "runtime" / tenant_slug / str(job_id)


def enqueue_runtime_job(
    *,
    execution_id: uuid.UUID,
    package_key: str,
    inputs: dict[str, Any],
) -> RuntimeJob:
    package = UdfPackage.objects.filter(key=package_key).first()
    tenant = get_current_tenant()
    tenant_slug = tenant.slug if tenant else "unknown"
    job = RuntimeJob.objects.create(
        execution_id=execution_id,
        package=package,
        package_key=package_key,
        status=RuntimeJob.Status.PENDING,
        correlation_token=secrets.token_urlsafe(24),
        input_snapshot=inputs or {},
        tenant_slug=tenant_slug,
    )
    return job


def refresh_output_schema(package: UdfPackage | None, outputs: dict[str, Any]) -> None:
    if package is None or not outputs:
        return
    schema = dict(package.output_schema or {})
    for key, value in outputs.items():
        schema[key] = {
            "type": type(value).__name__,
            "seen_at": timezone.now().isoformat(),
        }
    package.output_schema = schema
    # Keep optional declared hints in sync with observed keys when empty list
    package.save(update_fields=["output_schema", "updated_at"])


def claim_next_job() -> RuntimeJob | None:
    with tenant_atomic():
        qs = (
            RuntimeJob.objects.select_for_update(skip_locked=True)
            .filter(status=RuntimeJob.Status.PENDING)
            .order_by("created_at")
        )
        try:
            job = qs.first()
        except Exception:  # noqa: BLE001
            job = (
                RuntimeJob.objects.filter(status=RuntimeJob.Status.PENDING)
                .order_by("created_at")
                .first()
            )
        if job is None:
            return None
        job.status = RuntimeJob.Status.RUNNING
        job.started_at = timezone.now()
        job.save(update_fields=["status", "started_at", "updated_at"])
        return job


def execute_job(job: RuntimeJob) -> RuntimeJob:
    from executions.services import complete_pipeline_execution

    package = job.package or UdfPackage.objects.filter(key=job.package_key).first()
    tenant_slug = job.tenant_slug or "unknown"
    workspace = _workspace_root(tenant_slug, job.id)
    job.workspace_path = str(workspace)
    job.save(update_fields=["workspace_path", "updated_at"])

    if package is None:
        job.status = RuntimeJob.Status.FAILED
        job.error = f"Unknown UDF package: {job.package_key}"
        job.completed_at = timezone.now()
        job.save(update_fields=["status", "error", "completed_at", "updated_at"])
        complete_pipeline_execution(
            job.execution_id,
            outputs={},
            error=job.error,
            success=False,
        )
        return job

    backend = get_workspace_backend()
    timeout = int(getattr(settings, "RUNTIME_JOB_TIMEOUT_SEC", 60))
    result = backend.run(
        workspace_dir=str(workspace),
        package=package,
        inputs=job.input_snapshot or {},
        timeout_sec=timeout,
    )

    job.source_snapshot = getattr(result, "source_snapshot", "") or ""
    job.source_entrypoint = (
        getattr(result, "source_entrypoint", "") or package.entrypoint or "main.py"
    )
    job.source_git_sha = getattr(result, "source_git_sha", "") or ""
    audit_fields = [
        "source_snapshot",
        "source_entrypoint",
        "source_git_sha",
        "updated_at",
    ]

    if not result.success:
        job.status = RuntimeJob.Status.FAILED
        job.error = result.error
        job.completed_at = timezone.now()
        job.save(
            update_fields=[
                "status",
                "error",
                "completed_at",
                *audit_fields,
            ]
        )
        complete_pipeline_execution(
            job.execution_id,
            outputs={},
            error=result.error,
            success=False,
        )
        return job

    job.status = RuntimeJob.Status.COMPLETED
    job.outputs = result.outputs
    job.completed_at = timezone.now()
    job.save(
        update_fields=[
            "status",
            "outputs",
            "completed_at",
            *audit_fields,
        ]
    )
    refresh_output_schema(package, result.outputs)
    complete_pipeline_execution(
        job.execution_id,
        outputs=result.outputs,
        error="",
        success=True,
    )
    return job


def process_pending_jobs(limit: int = 10) -> int:
    processed = 0
    for _ in range(limit):
        job = claim_next_job()
        if job is None:
            break
        execute_job(job)
        processed += 1
    return processed


def declared_udf_output_names(udf_key: str) -> list[str]:
    """Optional declared + observed output names for UI pickers."""
    pkg = UdfPackage.objects.filter(key=udf_key).first()
    if pkg is None:
        return []
    names: list[str] = []
    for row in pkg.outputs or []:
        if isinstance(row, dict) and row.get("name"):
            names.append(str(row["name"]))
    for key in (pkg.output_schema or {}).keys():
        if key not in names:
            names.append(key)
    return names


def parse_output_rows(post, prefix: str = "out") -> list[dict]:
    """Parse optional output hint rows from HTML form posts."""
    from runtime.models import OutputMediaType

    names = post.getlist(f"{prefix}_name")
    types = post.getlist(f"{prefix}_type")
    descs = post.getlist(f"{prefix}_description")
    placeholders = post.getlist(f"{prefix}_placeholder")
    filenames = post.getlist(f"{prefix}_filename")
    mimes = post.getlist(f"{prefix}_mime")
    rows = []
    valid_types = {c.value for c in OutputMediaType}
    for i, name in enumerate(names):
        name = (name or "").strip()
        if not name:
            continue
        media_type = types[i] if i < len(types) else OutputMediaType.STRING
        if media_type not in valid_types:
            media_type = OutputMediaType.STRING
        rows.append(
            {
                "name": name,
                "media_type": media_type,
                "description": (descs[i] if i < len(descs) else "") or "",
                "placeholder": (placeholders[i] if i < len(placeholders) else "") or "",
                "filename": (filenames[i] if i < len(filenames) else "") or "",
                "mime_type": (mimes[i] if i < len(mimes) else "") or "",
            }
        )
    return rows
