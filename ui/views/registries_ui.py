from __future__ import annotations

import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from common.exceptions import ValidationFailedError
from registries.models import DataAsset, ModelAsset
from ui.helpers import handle_domain_error, parse_json_field


@login_required
@require_GET
def data_registry_list(request):
    return render(
        request,
        "ui/registries/data_list.html",
        {"assets": DataAsset.objects.all(), "nav": "data"},
    )


@login_required
@require_http_methods(["GET", "POST"])
def data_registry_create(request):
    if request.method == "POST":
        try:
            key = (request.POST.get("key") or "").strip()
            name = (request.POST.get("name") or "").strip()
            if not key or not name:
                raise ValidationFailedError("Key and name are required")
            schema = parse_json_field(request.POST.get("schema_json") or "{}", "schema")
            if not isinstance(schema, dict):
                raise ValidationFailedError("Schema must be a JSON object")
            tags_raw = (request.POST.get("tags") or "").strip()
            tags = [t.strip() for t in tags_raw.split(",") if t.strip()]
            DataAsset.objects.create(
                key=key,
                name=name,
                description=request.POST.get("description") or "",
                media_type=request.POST.get("media_type") or "table",
                schema=schema,
                location=request.POST.get("location") or "",
                tags=tags,
                created_by=request.user,
            )
            messages.success(request, "Data asset registered")
            return redirect("ui:data_registry_list")
        except Exception as exc:  # noqa: BLE001
            handle_domain_error(request, exc)
    return render(
        request,
        "ui/registries/data_form.html",
        {
            "mode": "create",
            "asset": None,
            "schema_json": "{\n  \"fields\": []\n}",
            "nav": "data",
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def data_registry_detail(request, asset_id):
    asset = get_object_or_404(DataAsset, pk=asset_id)
    if request.method == "POST":
        try:
            key = (request.POST.get("key") or "").strip()
            name = (request.POST.get("name") or "").strip()
            if not key or not name:
                raise ValidationFailedError("Key and name are required")
            schema = parse_json_field(request.POST.get("schema_json") or "{}", "schema")
            if not isinstance(schema, dict):
                raise ValidationFailedError("Schema must be a JSON object")
            tags_raw = (request.POST.get("tags") or "").strip()
            asset.key = key
            asset.name = name
            asset.description = request.POST.get("description") or ""
            asset.media_type = request.POST.get("media_type") or "table"
            asset.schema = schema
            asset.location = request.POST.get("location") or ""
            asset.tags = [t.strip() for t in tags_raw.split(",") if t.strip()]
            asset.save()
            messages.success(request, "Data asset saved")
            return redirect("ui:data_registry_detail", asset_id=asset.id)
        except Exception as exc:  # noqa: BLE001
            handle_domain_error(request, exc)
    return render(
        request,
        "ui/registries/data_form.html",
        {
            "mode": "edit",
            "asset": asset,
            "schema_json": json.dumps(asset.schema or {}, indent=2),
            "nav": "data",
        },
    )


@login_required
@require_POST
def data_registry_delete(request, asset_id):
    asset = get_object_or_404(DataAsset, pk=asset_id)
    asset.delete()
    messages.success(request, "Data asset removed")
    return redirect("ui:data_registry_list")


@login_required
@require_GET
def model_registry_list(request):
    return render(
        request,
        "ui/registries/model_list.html",
        {"assets": ModelAsset.objects.all(), "nav": "models"},
    )


@login_required
@require_http_methods(["GET", "POST"])
def model_registry_create(request):
    if request.method == "POST":
        try:
            key = (request.POST.get("key") or "").strip()
            name = (request.POST.get("name") or "").strip()
            if not key or not name:
                raise ValidationFailedError("Key and name are required")
            metrics = parse_json_field(
                request.POST.get("metrics_json") or "{}", "metrics"
            )
            if not isinstance(metrics, dict):
                raise ValidationFailedError("Metrics must be a JSON object")
            tags_raw = (request.POST.get("tags") or "").strip()
            ModelAsset.objects.create(
                key=key,
                name=name,
                description=request.POST.get("description") or "",
                framework=request.POST.get("framework") or "",
                version=request.POST.get("version") or "1.0",
                stage=request.POST.get("stage") or "draft",
                artifact_uri=request.POST.get("artifact_uri") or "",
                metrics=metrics,
                tags=[t.strip() for t in tags_raw.split(",") if t.strip()],
                created_by=request.user,
            )
            messages.success(request, "Model registered")
            return redirect("ui:model_registry_list")
        except Exception as exc:  # noqa: BLE001
            handle_domain_error(request, exc)
    return render(
        request,
        "ui/registries/model_form.html",
        {
            "mode": "create",
            "asset": None,
            "metrics_json": "{\n  \"auc\": 0.0\n}",
            "nav": "models",
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def model_registry_detail(request, asset_id):
    asset = get_object_or_404(ModelAsset, pk=asset_id)
    if request.method == "POST":
        try:
            key = (request.POST.get("key") or "").strip()
            name = (request.POST.get("name") or "").strip()
            if not key or not name:
                raise ValidationFailedError("Key and name are required")
            metrics = parse_json_field(
                request.POST.get("metrics_json") or "{}", "metrics"
            )
            if not isinstance(metrics, dict):
                raise ValidationFailedError("Metrics must be a JSON object")
            tags_raw = (request.POST.get("tags") or "").strip()
            asset.key = key
            asset.name = name
            asset.description = request.POST.get("description") or ""
            asset.framework = request.POST.get("framework") or ""
            asset.version = request.POST.get("version") or "1.0"
            asset.stage = request.POST.get("stage") or "draft"
            asset.artifact_uri = request.POST.get("artifact_uri") or ""
            asset.metrics = metrics
            asset.tags = [t.strip() for t in tags_raw.split(",") if t.strip()]
            asset.save()
            messages.success(request, "Model saved")
            return redirect("ui:model_registry_detail", asset_id=asset.id)
        except Exception as exc:  # noqa: BLE001
            handle_domain_error(request, exc)
    return render(
        request,
        "ui/registries/model_form.html",
        {
            "mode": "edit",
            "asset": asset,
            "metrics_json": json.dumps(asset.metrics or {}, indent=2),
            "nav": "models",
        },
    )


@login_required
@require_POST
def model_registry_delete(request, asset_id):
    asset = get_object_or_404(ModelAsset, pk=asset_id)
    asset.delete()
    messages.success(request, "Model removed")
    return redirect("ui:model_registry_list")
