from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from django.conf import settings

from runtime.backends import RunResult
from runtime.gitops import head_sha, materialize_for_job, tenant_slug_or_default
from runtime.models import UdfPackage


class LocalSubprocessBackend:
    """Materialize a package (prefer git) into a workspace and run it."""

    def run(
        self,
        *,
        workspace_dir: str,
        package: UdfPackage,
        inputs: dict[str, Any],
        timeout_sec: int,
    ) -> RunResult:
        root = Path(workspace_dir)
        root.mkdir(parents=True, exist_ok=True)
        entry_name = package.entrypoint or "main.py"
        git_sha = ""
        source_snapshot = ""
        try:
            materialize_for_job(
                package, root, tenant_slug=tenant_slug_or_default()
            )
            entry = root / entry_name
            if not entry.exists():
                return RunResult(success=False, error=f"Entrypoint not found: {entry}")

            try:
                source_snapshot = entry.read_text(encoding="utf-8")
            except OSError:
                source_snapshot = package.source_code or ""
            try:
                git_sha = head_sha(package) or ""
            except Exception:  # noqa: BLE001
                git_sha = ""

            if (package.language or "python").lower() not in {"python", "py", ""}:
                return RunResult(
                    success=False,
                    error=f"Unsupported language for v1 backend: {package.language}",
                    source_snapshot=source_snapshot,
                    source_entrypoint=entry_name,
                    source_git_sha=git_sha,
                )

            wd_root = str(
                getattr(settings, "WARPDRIVE_ROOT", "")
                or Path(__file__).resolve().parents[2] / "warpdrive"
            )
            meta_dir = root / ".causality"
            meta_dir.mkdir(parents=True, exist_ok=True)
            inputs_path = meta_dir / "inputs.json"
            inputs_path.write_text(
                json.dumps(inputs or {}, indent=2), encoding="utf-8"
            )

            env = {
                **os.environ,
                "PYTHONUNBUFFERED": "1",
                "WARPDRIVE_MODE": "job",
                "WARPDRIVE_WORKSPACE": str(root),
                "WARPDRIVE_INPUTS_PATH": str(inputs_path),
                "NIMBUS_API_URL": getattr(settings, "NIMBUS_API_URL", "http://web:8000"),
                "WARPDRIVE_TOKEN": getattr(settings, "WARPDRIVE_TOKEN", ""),
                "WARPDRIVE_TENANT": tenant_slug_or_default(),
                "WARPDRIVE_PACKAGE_KEY": package.key,
            }
            env["PYTHONPATH"] = (
                wd_root + os.pathsep + env["PYTHONPATH"]
                if env.get("PYTHONPATH")
                else wd_root
            )

            proc = subprocess.run(
                [sys.executable, str(entry)],
                input=json.dumps(inputs or {}),
                capture_output=True,
                text=True,
                timeout=timeout_sec,
                cwd=str(root),
                env=env,
                check=False,
            )
            audit = {
                "source_snapshot": source_snapshot,
                "source_entrypoint": entry_name,
                "source_git_sha": git_sha,
            }
            if proc.returncode != 0:
                err = (proc.stderr or proc.stdout or "").strip() or f"exit {proc.returncode}"
                return RunResult(success=False, error=err[:4000], **audit)

            outputs = self._parse_outputs(proc.stdout or "", meta_dir / "outputs.json")
            if outputs is None:
                return RunResult(
                    success=False,
                    error=f"UDF produced no JSON outputs; stdout={(proc.stdout or '')[:500]}",
                    **audit,
                )
            if not isinstance(outputs, dict):
                return RunResult(
                    success=False,
                    error="UDF must produce a JSON object as outputs",
                    **audit,
                )
            return RunResult(success=True, outputs=outputs, **audit)
        except subprocess.TimeoutExpired:
            return RunResult(
                success=False,
                error=f"Timed out after {timeout_sec}s",
                source_snapshot=source_snapshot,
                source_entrypoint=entry_name,
                source_git_sha=git_sha,
            )
        except Exception as exc:  # noqa: BLE001
            return RunResult(
                success=False,
                error=str(exc),
                source_snapshot=source_snapshot,
                source_entrypoint=entry_name,
                source_git_sha=git_sha,
            )

    @staticmethod
    def _parse_outputs(stdout: str, outputs_file: Path) -> dict[str, Any] | None:
        raw = (stdout or "").strip()
        if raw:
            try:
                data = json.loads(raw)
                if isinstance(data, dict):
                    return data
            except json.JSONDecodeError:
                last = raw.splitlines()[-1]
                try:
                    data = json.loads(last)
                    if isinstance(data, dict):
                        return data
                except json.JSONDecodeError:
                    pass
        if outputs_file.is_file():
            try:
                data = json.loads(outputs_file.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except json.JSONDecodeError:
                pass
        if not raw:
            return {}
        return None
