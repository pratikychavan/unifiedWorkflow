from __future__ import annotations

import importlib
from typing import Any, Protocol

from django.conf import settings


class RunResult:
    def __init__(
        self,
        *,
        success: bool,
        outputs: dict[str, Any] | None = None,
        error: str = "",
        source_snapshot: str = "",
        source_entrypoint: str = "",
        source_git_sha: str = "",
    ):
        self.success = success
        self.outputs = outputs or {}
        self.error = error
        self.source_snapshot = source_snapshot or ""
        self.source_entrypoint = source_entrypoint or ""
        self.source_git_sha = source_git_sha or ""


class WorkspaceBackend(Protocol):
    def run(
        self,
        *,
        workspace_dir: str,
        package,
        inputs: dict[str, Any],
        timeout_sec: int,
    ) -> RunResult: ...


def get_workspace_backend() -> WorkspaceBackend:
    path = getattr(
        settings,
        "RUNTIME_BACKEND",
        "runtime.backends.local.LocalSubprocessBackend",
    )
    module_path, class_name = path.rsplit(".", 1)
    module = importlib.import_module(module_path)
    return getattr(module, class_name)()
