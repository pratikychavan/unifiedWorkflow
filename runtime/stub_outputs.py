from __future__ import annotations

from typing import Any

from pipelines.services import materialize_output
from runtime.models import UdfPackage


def build_package_outputs(
    package: UdfPackage | None, udf_ref: str, stub: dict | None = None
) -> dict:
    """Materialize optional declared output hints (test stub only)."""
    stub = stub or {}
    if stub.get("outputs") is not None:
        return stub["outputs"]

    outputs: dict[str, Any] = {}
    specs = list((package.outputs if package else None) or [])
    for spec in specs:
        name = spec.get("name")
        if not name or name in outputs:
            continue
        outputs[name] = materialize_output(spec, udf_ref=udf_ref)

    if "status" not in outputs:
        outputs["status"] = "ok"
    # Explicit stub keys always win (tests / forced demo paths)
    for key in ("documents_valid", "score", "status", "tier", "approved"):
        if key in stub:
            outputs[key] = stub[key]
    # Auto sign-off stubs: derive approved from score when not set
    if "approved" not in outputs:
        score = outputs.get("score", stub.get("score"))
        try:
            if score is not None:
                outputs["approved"] = float(score) >= 0.7
        except (TypeError, ValueError):
            pass
    if udf_ref == "final_signoff" and "approved" not in outputs:
        outputs["approved"] = True
    outputs["_meta"] = {
        "udf_ref": udf_ref,
        "placeholder": True,
        "output_count": len(specs),
    }
    return outputs
