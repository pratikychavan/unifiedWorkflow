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
    """Stub executor that materializes outputs declared on a UDF.

    `pipeline_ref` is treated as a UDF key.
    """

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

        from pipelines.models import UserDefinedFunction
        from pipelines.services import build_udf_outputs

        udf_ref = pipeline_ref or ""
        udf = UserDefinedFunction.objects.filter(key=udf_ref).first()
        outputs = build_udf_outputs(udf, udf_ref, stub=stub)

        if udf is None and stub.get("outputs") is None:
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
