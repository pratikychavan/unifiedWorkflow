"""Helpers to present UDF / pipeline runs on tasks and the UDF registry."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from django.urls import reverse

from executions.models import PipelineExecution
from runtime.models import RuntimeJob, UdfPackage
from tasks.models import TaskInstance


def registry_rows_from_outputs(outputs: dict | None) -> list[dict[str, Any]]:
    """Flatten UDF registry_sources / data_asset / model_asset for UI tables."""
    outputs = outputs or {}
    rows: list[dict[str, Any]] = []
    sources = outputs.get("registry_sources") or {}
    data_list = list(sources.get("data_assets") or [])
    model_list = list(sources.get("model_assets") or [])
    if not data_list and isinstance(outputs.get("data_asset"), dict):
        data_list = [outputs["data_asset"]]
    if not model_list and isinstance(outputs.get("model_asset"), dict):
        model_list = [outputs["model_asset"]]

    try:
        from registries.models import DataAsset, ModelAsset
    except Exception:  # noqa: BLE001
        DataAsset = ModelAsset = None  # type: ignore

    for item in data_list:
        if not isinstance(item, dict):
            continue
        key = (item.get("key") or "").strip()
        detail_url = ""
        if key and DataAsset is not None:
            asset = DataAsset.objects.filter(key=key).first()
            if asset:
                detail_url = reverse("ui:data_registry_detail", args=[asset.id])
        rows.append(
            {
                "registry": "data",
                "key": key or "—",
                "name": item.get("name") or "",
                "fetched": bool(item.get("fetched")),
                "via": item.get("via") or "warpdrive.load_data_asset",
                "location": item.get("location") or "",
                "metrics": "",
                "error": item.get("error") or "",
                "detail_url": detail_url,
            }
        )
    for item in model_list:
        if not isinstance(item, dict):
            continue
        key = (item.get("key") or "").strip()
        detail_url = ""
        if key and ModelAsset is not None:
            asset = ModelAsset.objects.filter(key=key).first()
            if asset:
                detail_url = reverse("ui:model_registry_detail", args=[asset.id])
        metrics = item.get("metrics") or {}
        metrics_s = ""
        if isinstance(metrics, dict) and metrics:
            metrics_s = ", ".join(f"{k}={v}" for k, v in metrics.items())
        rows.append(
            {
                "registry": "model",
                "key": key or "—",
                "name": item.get("name") or "",
                "fetched": bool(item.get("fetched")),
                "via": item.get("via") or "warpdrive.load_model_asset",
                "location": item.get("artifact_uri") or "",
                "metrics": metrics_s,
                "error": item.get("error") or "",
                "detail_url": detail_url,
            }
        )
    return rows


def task_registry_bindings(task: TaskInstance) -> list[dict[str, Any]]:
    """Task-field keys that point at Data / Model registry entries."""
    data = task.data or {}
    rows: list[dict[str, Any]] = []
    try:
        from registries.models import DataAsset, ModelAsset
    except Exception:  # noqa: BLE001
        return rows

    dataset_key = (data.get("dataset_key") or "").strip()
    if dataset_key:
        asset = DataAsset.objects.filter(key=dataset_key).first()
        rows.append(
            {
                "registry": "data",
                "field": "dataset_key",
                "key": dataset_key,
                "name": asset.name if asset else "",
                "found": bool(asset),
                "detail_url": (
                    reverse("ui:data_registry_detail", args=[asset.id]) if asset else ""
                ),
                "used_by": "document_validation ← load_data_asset",
            }
        )
    model_key = (data.get("model_registry_key") or "").strip()
    if model_key:
        asset = ModelAsset.objects.filter(key=model_key).first()
        rows.append(
            {
                "registry": "model",
                "field": "model_registry_key",
                "key": model_key,
                "name": asset.name if asset else "",
                "found": bool(asset),
                "detail_url": (
                    reverse("ui:model_registry_detail", args=[asset.id]) if asset else ""
                ),
                "used_by": "model_assessment / final_signoff ← load_model_asset",
            }
        )
    return rows


@dataclass
class UdfRunView:
    """Unified view of a pipeline execution + optional runtime job."""

    execution: PipelineExecution | None
    job: RuntimeJob | None
    task: TaskInstance | None = None

    @property
    def id(self) -> str:
        if self.execution:
            return str(self.execution.id)
        if self.job:
            return str(self.job.id)
        return ""

    @property
    def package_key(self) -> str:
        if self.execution and self.execution.pipeline_ref:
            return self.execution.pipeline_ref
        if self.job:
            return self.job.package_key or (
                self.job.package.key if self.job.package_id else ""
            )
        return ""

    @property
    def status(self) -> str:
        if self.execution:
            return self.execution.status
        if self.job:
            return self.job.status
        return ""

    @property
    def state_key(self) -> str:
        return self.execution.state_key if self.execution else ""

    @property
    def trigger_source(self) -> str:
        return self.execution.trigger_source if self.execution else "RUNTIME"

    @property
    def started_at(self):
        if self.execution and self.execution.started_at:
            return self.execution.started_at
        if self.job:
            return self.job.started_at
        return None

    @property
    def completed_at(self):
        if self.execution and self.execution.completed_at:
            return self.execution.completed_at
        if self.job:
            return self.job.completed_at
        return None

    @property
    def created_at(self):
        if self.execution:
            return self.execution.created_at
        if self.job:
            return self.job.created_at
        return None

    @property
    def inputs(self) -> dict[str, Any]:
        if self.job and self.job.input_snapshot:
            return self.job.input_snapshot
        if self.execution:
            return self.execution.input_snapshot or {}
        return {}

    @property
    def outputs(self) -> dict[str, Any]:
        if self.execution and self.execution.outputs:
            return self.execution.outputs
        if self.job and self.job.outputs:
            return self.job.outputs
        return {}

    @property
    def error(self) -> str:
        if self.execution and self.execution.error:
            return self.execution.error
        if self.job:
            return self.job.error or ""
        return ""

    @property
    def validation_result(self) -> dict:
        return (self.execution.validation_result if self.execution else None) or {}

    @property
    def source_snapshot(self) -> str:
        """Entrypoint source as executed (job audit), if captured."""
        if self.job and self.job.source_snapshot:
            return self.job.source_snapshot
        return ""

    @property
    def source_entrypoint(self) -> str:
        if self.job and self.job.source_entrypoint:
            return self.job.source_entrypoint
        return ""

    @property
    def source_git_sha(self) -> str:
        if self.job and self.job.source_git_sha:
            return self.job.source_git_sha
        return ""

    @property
    def has_source_audit(self) -> bool:
        return bool(self.source_snapshot)


def _jobs_by_execution_ids(execution_ids: list[UUID]) -> dict[str, RuntimeJob]:
    if not execution_ids:
        return {}
    jobs = RuntimeJob.objects.filter(execution_id__in=execution_ids).select_related(
        "package"
    )
    return {str(j.execution_id): j for j in jobs}


def runs_for_task(task: TaskInstance, *, limit: int = 40) -> list[UdfRunView]:
    executions = list(task.executions.all()[:limit])
    by_job = _jobs_by_execution_ids([e.id for e in executions])
    return [
        UdfRunView(
            execution=ex,
            job=by_job.get(str(ex.id)),
            task=task,
        )
        for ex in executions
    ]


def runs_for_udf(package: UdfPackage, *, limit: int = 40) -> list[UdfRunView]:
    """Runs for a UDF: pipeline executions by ref, plus orphan runtime jobs."""
    executions = list(
        PipelineExecution.objects.filter(pipeline_ref=package.key)
        .select_related("task")
        .order_by("-created_at")[:limit]
    )
    by_job = _jobs_by_execution_ids([e.id for e in executions])
    seen_job_ids: set = set()
    runs: list[UdfRunView] = []
    for ex in executions:
        job = by_job.get(str(ex.id))
        if job:
            seen_job_ids.add(job.id)
        runs.append(UdfRunView(execution=ex, job=job, task=ex.task))

    # Jobs not yet linked / failed before PE update, or PE missing pipeline_ref
    remaining = max(0, limit - len(runs))
    if remaining:
        qs = RuntimeJob.objects.filter(package_key=package.key).order_by("-created_at")
        if seen_job_ids:
            qs = qs.exclude(id__in=seen_job_ids)
        for job in qs[:remaining]:
            ex = None
            if job.execution_id:
                ex = (
                    PipelineExecution.objects.filter(pk=job.execution_id)
                    .select_related("task")
                    .first()
                )
            runs.append(
                UdfRunView(
                    execution=ex,
                    job=job,
                    task=ex.task if ex else None,
                )
            )

    def _sort_key(r: UdfRunView):
        return r.created_at or r.started_at or r.completed_at

    runs.sort(key=_sort_key, reverse=True)
    return runs[:limit]


def get_run_for_execution(execution_id: UUID) -> UdfRunView | None:
    ex = (
        PipelineExecution.objects.filter(pk=execution_id)
        .select_related("task")
        .first()
    )
    if ex is None:
        return None
    job = RuntimeJob.objects.filter(execution_id=ex.id).select_related("package").first()
    return UdfRunView(execution=ex, job=job, task=ex.task)


def run_counts_by_package_key(keys: list[str]) -> dict[str, int]:
    from django.db.models import Count

    if not keys:
        return {}
    rows = (
        PipelineExecution.objects.filter(pipeline_ref__in=keys)
        .values("pipeline_ref")
        .annotate(n=Count("id"))
    )
    return {r["pipeline_ref"]: r["n"] for r in rows}


def flow_udf_associations(task: TaskInstance) -> list[dict[str, Any]]:
    """
    Per-state UDF association for a task's flow version, plus latest run status.

    Includes flow-defined UDF (pipeline), optional task binding override,
    execution mode, and the most recent PipelineExecution for that state.
    """
    from executions.services import flow_state_udf_key
    from tasks.bindings import get_state_binding

    snapshot = task.flow_version.snapshot or {}
    states = list(snapshot.get("states") or [])
    # Latest execution + counts per state_key for this task
    latest_by_state: dict[str, PipelineExecution] = {}
    counts: dict[str, int] = {}
    for ex in task.executions.order_by("-created_at"):
        counts[ex.state_key] = counts.get(ex.state_key, 0) + 1
        if ex.state_key not in latest_by_state:
            latest_by_state[ex.state_key] = ex

    rows: list[dict[str, Any]] = []
    current = task.current_state_key
    needed_keys: set[str] = set()
    for state in states:
        if not isinstance(state, dict):
            continue
        key = (state.get("key") or "").strip()
        if not key:
            continue
        flow_udf = flow_state_udf_key(state)
        binding = get_state_binding(task, state_key=key)
        binding_udf = (binding.get("udf_key") or "").strip()
        effective = binding_udf or flow_udf
        if flow_udf:
            needed_keys.add(flow_udf)
        if binding_udf:
            needed_keys.add(binding_udf)
        if effective:
            needed_keys.add(effective)
        latest = latest_by_state.get(key)
        rows.append(
            {
                "state_key": key,
                "state_name": state.get("name") or key,
                "execution_mode": state.get("execution_mode") or "MANUAL",
                "flow_udf": flow_udf,
                "binding_udf": binding_udf,
                "effective_udf": effective,
                "is_current": key == current,
                "latest_status": latest.status if latest else "",
                "latest_execution_id": str(latest.id) if latest else "",
                "latest_pipeline_ref": (latest.pipeline_ref if latest else "") or "",
                "run_count": counts.get(key, 0),
            }
        )
    pkg_ids = {
        p.key: p.id for p in UdfPackage.objects.filter(key__in=needed_keys).only("id", "key")
    }
    for row in rows:
        eff = row["effective_udf"]
        row["udf_id"] = pkg_ids.get(eff)
    return rows


def flow_draft_udf_associations(draft: dict) -> list[dict[str, Any]]:
    """State → UDF map for a flow draft/snapshot (no task runs)."""
    from executions.services import flow_state_udf_key

    rows: list[dict[str, Any]] = []
    keys: list[str] = []
    for state in draft.get("states") or []:
        if not isinstance(state, dict):
            continue
        key = (state.get("key") or "").strip()
        if not key:
            continue
        udf = flow_state_udf_key(state)
        if udf:
            keys.append(udf)
        rows.append(
            {
                "state_key": key,
                "state_name": state.get("name") or key,
                "execution_mode": state.get("execution_mode") or "MANUAL",
                "udf": udf,
                "effective_udf": udf,
            }
        )
    pkg_ids = {
        p.key: p.id for p in UdfPackage.objects.filter(key__in=keys).only("id", "key")
    }
    for row in rows:
        row["udf_id"] = pkg_ids.get(row["udf"] or "")
    return rows
