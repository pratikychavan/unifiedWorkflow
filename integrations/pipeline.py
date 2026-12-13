from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any, Protocol

from django.conf import settings


@dataclass
class PipelineResult:
    success: bool
    outputs: dict[str, Any]
    error: str = ""


class PipelineClient(Protocol):
    def execute(
        self,
        pipeline_ref: str,
        inputs: dict[str, Any],
        *,
        context: dict[str, Any] | None = None,
    ) -> PipelineResult: ...


class StubPipelineClient:
    """Test/dev stub — materializes optional declared outputs on a UdfPackage."""

    def execute(
        self,
        pipeline_ref: str,
        inputs: dict[str, Any],
        *,
        context: dict[str, Any] | None = None,
    ) -> PipelineResult:
        stub = (inputs or {}).get("_stub") or (context or {}).get("_stub") or {}
        if stub.get("fail"):
            return PipelineResult(
                success=False, outputs={}, error=stub.get("error", "stub failure")
            )

        from runtime.models import UdfPackage
        from runtime.stub_outputs import build_package_outputs

        udf_ref = pipeline_ref or ""
        package = UdfPackage.objects.filter(key=udf_ref).first()
        outputs = build_package_outputs(package, udf_ref, stub=stub)

        if package is None and stub.get("outputs") is None:
            outputs.setdefault(
                "echo", {k: v for k, v in (inputs or {}).items() if k != "_stub"}
            )
            outputs.setdefault("udf", udf_ref)
            outputs.setdefault("documents_valid", stub.get("documents_valid", True))
            outputs.setdefault("score", stub.get("score", 0.9))

        return PipelineResult(success=True, outputs=outputs)


def get_pipeline_client() -> PipelineClient:
    path = getattr(settings, "PIPELINE_CLIENT", "integrations.pipeline.StubPipelineClient")
    module_path, class_name = path.rsplit(".", 1)
    module = importlib.import_module(module_path)
    cls = getattr(module, class_name)
    return cls()
