from __future__ import annotations

from typing import Any

from integrations.pipeline import PipelineResult


class RuntimePipelineClient:
    """
    Sync-shaped client kept for tests/compat.

    Production orchestration should call runtime.services.enqueue_runtime_job
    directly (async). This client runs the local backend inline for unit tests.
    """

    def execute(
        self,
        pipeline_ref: str,
        inputs: dict[str, Any],
        *,
        context: dict[str, Any] | None = None,
    ) -> PipelineResult:
        from runtime.backends import get_workspace_backend
        from runtime.models import UdfPackage
        from django.conf import settings
        from pathlib import Path
        import uuid

        package = UdfPackage.objects.filter(key=pipeline_ref).first()
        if package is None:
            return PipelineResult(
                success=False, outputs={}, error=f"Unknown UDF package: {pipeline_ref}"
            )
        backend = get_workspace_backend()
        workspace = (
            Path(settings.MEDIA_ROOT) / "runtime" / "_inline" / str(uuid.uuid4())
        )
        result = backend.run(
            workspace_dir=str(workspace),
            package=package,
            inputs=inputs or {},
            timeout_sec=int(getattr(settings, "RUNTIME_JOB_TIMEOUT_SEC", 60)),
        )
        return PipelineResult(
            success=result.success, outputs=result.outputs, error=result.error
        )
