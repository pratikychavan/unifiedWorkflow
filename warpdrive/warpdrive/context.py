"""Runtime / IDE context from environment and workspace files."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class WarpdriveContext:
    mode: str = "local"  # job | ide | local
    api_url: str = ""
    token: str = ""
    tenant: str = ""
    package_key: str = ""
    job_id: str = ""
    correlation_token: str = ""
    workspace: Path = field(default_factory=lambda: Path.cwd())
    extras: dict[str, Any] = field(default_factory=dict)

    @property
    def nimbus_dir(self) -> Path:
        return self.workspace / ".nimbus"

    @property
    def inputs_path(self) -> Path:
        override = os.environ.get("WARPDRIVE_INPUTS_PATH", "").strip()
        if override:
            return Path(override)
        return self.nimbus_dir / "inputs.json"

    @property
    def outputs_path(self) -> Path:
        override = os.environ.get("WARPDRIVE_OUTPUTS_PATH", "").strip()
        if override:
            return Path(override)
        return self.nimbus_dir / "outputs.json"

    @property
    def artifacts_dir(self) -> Path:
        override = os.environ.get("WARPDRIVE_ARTIFACTS_DIR", "").strip()
        if override:
            return Path(override)
        return self.nimbus_dir / "artifacts"


def get_context() -> WarpdriveContext:
    workspace = Path(
        os.environ.get("WARPDRIVE_WORKSPACE")
        or os.environ.get("PWD")
        or Path.cwd()
    ).resolve()
    mode = (os.environ.get("WARPDRIVE_MODE") or "").strip().lower()
    if not mode:
        if os.environ.get("WARPDRIVE_JOB_ID"):
            mode = "job"
        elif os.environ.get("WARPDRIVE_PACKAGE_KEY"):
            mode = "ide"
        else:
            mode = "local"
    return WarpdriveContext(
        mode=mode,
        api_url=(
            os.environ.get("NIMBUS_API_URL")
            or os.environ.get("WARPDRIVE_API_URL")
            or "http://web:8000"
        ).rstrip("/"),
        token=os.environ.get("WARPDRIVE_TOKEN", "").strip(),
        tenant=os.environ.get("WARPDRIVE_TENANT", "").strip(),
        package_key=os.environ.get("WARPDRIVE_PACKAGE_KEY", "").strip(),
        job_id=os.environ.get("WARPDRIVE_JOB_ID", "").strip(),
        correlation_token=os.environ.get("WARPDRIVE_CORRELATION_TOKEN", "").strip(),
        workspace=workspace,
    )


def ensure_nimbus_dir(ctx: WarpdriveContext | None = None) -> Path:
    ctx = ctx or get_context()
    ctx.nimbus_dir.mkdir(parents=True, exist_ok=True)
    ctx.artifacts_dir.mkdir(parents=True, exist_ok=True)
    return ctx.nimbus_dir


def read_json_file(path: Path) -> Any:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def write_json_file(path: Path, data: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, default=str) + "\n", encoding="utf-8")
    return path
