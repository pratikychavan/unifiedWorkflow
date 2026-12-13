"""Token-authenticated API surface for the mounted warpdrive SDK."""

from __future__ import annotations

import json

from django.conf import settings
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from runtime.gitops import workspace_path
from runtime.models import IdeSession, RuntimeJob, UdfPackage
from tenancy.connection import ensure_tenant_connection
from tenancy.context import set_current_tenant
from tenancy.models import Tenant


def _token_ok(request) -> bool:
    expected = getattr(settings, "WARPDRIVE_TOKEN", "") or ""
    if not expected:
        return False
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth.split(" ", 1)[1].strip() == expected
    return request.headers.get("X-Warpdrive-Token", "").strip() == expected


def _unauthorized():
    return JsonResponse({"detail": "Invalid warpdrive token"}, status=401)


def _bind_tenant(request) -> Tenant | None:
    slug = (
        request.headers.get("X-Causality-Tenant")
        or request.headers.get("X-Nimbus-Tenant")  # legacy
        or request.GET.get("tenant")
        or ""
    ).strip()
    if not slug:
        return None
    tenant = Tenant.objects.using("shared").filter(slug=slug).first()
    if tenant is None:
        return None
    ensure_tenant_connection(tenant)
    set_current_tenant(tenant)
    request.tenant = tenant
    return tenant


def _package_key(request) -> str:
    return (
        request.headers.get("X-Causality-Package")
        or request.headers.get("X-Nimbus-Package")  # legacy
        or request.GET.get("package")
        or ""
    ).strip()


@csrf_exempt
@require_GET
def warpdrive_health(request):
    if not _token_ok(request):
        return _unauthorized()
    return JsonResponse(
        {
            "ok": True,
            "service": "causality",
            "warpdrive": True,
            "time": timezone.now().isoformat(),
        }
    )


@csrf_exempt
@require_GET
def warpdrive_context(request):
    if not _token_ok(request):
        return _unauthorized()
    tenant = _bind_tenant(request)
    pkg_key = _package_key(request)
    package = None
    session = None
    if tenant and pkg_key:
        package = UdfPackage.objects.filter(key=pkg_key).first()
        session = (
            IdeSession.objects.filter(
                tenant_slug=tenant.slug,
                package_key=pkg_key,
                status=IdeSession.Status.RUNNING,
            )
            .order_by("-created_at")
            .first()
        )
    return JsonResponse(
        {
            "tenant": tenant.slug if tenant else "",
            "package_key": pkg_key,
            "package_name": package.name if package else "",
            "ide_session_id": str(session.id) if session else "",
            "ide_status": session.status if session else "",
        }
    )


@csrf_exempt
@require_GET
def warpdrive_package(request, key: str):
    if not _token_ok(request):
        return _unauthorized()
    if _bind_tenant(request) is None:
        return JsonResponse({"detail": "X-Causality-Tenant required"}, status=400)
    package = UdfPackage.objects.filter(key=key).first()
    if package is None:
        return JsonResponse({"detail": "Package not found"}, status=404)
    return JsonResponse(
        {
            "key": package.key,
            "name": package.name,
            "description": package.description,
            "language": package.language,
            "entrypoint": package.entrypoint,
            "git_ref": package.git_ref,
            "outputs": package.outputs,
            "output_schema": package.output_schema,
        }
    )


@csrf_exempt
@require_GET
def warpdrive_inputs(request):
    if not _token_ok(request):
        return _unauthorized()
    tenant = _bind_tenant(request)
    if tenant is None:
        return JsonResponse({"detail": "X-Causality-Tenant required"}, status=400)
    pkg_key = _package_key(request)
    # Prefer last completed job inputs for this package
    job = None
    if pkg_key:
        job = (
            RuntimeJob.objects.filter(package_key=pkg_key)
            .exclude(input_snapshot={})
            .order_by("-created_at")
            .first()
        )
    if job and isinstance(job.input_snapshot, dict):
        return JsonResponse(job.input_snapshot)
    # Fallback: workspace .causality/inputs.json (or legacy .nimbus)
    if pkg_key:
        root = workspace_path(tenant.slug, pkg_key)
        for dirname in (".causality", ".nimbus"):
            path = root / dirname / "inputs.json"
            if path.is_file():
                try:
                    return JsonResponse(json.loads(path.read_text(encoding="utf-8")))
                except json.JSONDecodeError:
                    pass
    return JsonResponse({})


@csrf_exempt
@require_http_methods(["POST"])
def warpdrive_outputs(request):
    if not _token_ok(request):
        return _unauthorized()
    tenant = _bind_tenant(request)
    if tenant is None:
        return JsonResponse({"detail": "X-Causality-Tenant required"}, status=400)
    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"detail": "Invalid JSON"}, status=400)
    outputs = body.get("outputs")
    if not isinstance(outputs, dict):
        return JsonResponse({"detail": "outputs must be an object"}, status=400)
    pkg_key = (body.get("package_key") or _package_key(request)).strip()
    if not pkg_key:
        return JsonResponse({"detail": "package_key required"}, status=400)

    out_dir = workspace_path(tenant.slug, pkg_key) / ".causality"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "outputs.json"
    out_path.write_text(json.dumps(outputs, indent=2, default=str) + "\n", encoding="utf-8")

    session = (
        IdeSession.objects.filter(
            tenant_slug=tenant.slug,
            package_key=pkg_key,
            status=IdeSession.Status.RUNNING,
        )
        .order_by("-created_at")
        .first()
    )
    if session:
        session.last_active_at = timezone.now()
        session.save(update_fields=["last_active_at", "updated_at"])

    return JsonResponse(
        {
            "ok": True,
            "path": str(out_path),
            "package_key": pkg_key,
            "keys": list(outputs.keys()),
        }
    )


def _serialize_data_asset(asset) -> dict:
    return {
        "key": asset.key,
        "name": asset.name,
        "description": asset.description,
        "media_type": asset.media_type,
        "schema": asset.schema,
        "location": asset.location,
        "tags": asset.tags,
        "metadata": asset.metadata,
    }


def _serialize_model_asset(asset) -> dict:
    return {
        "key": asset.key,
        "name": asset.name,
        "description": asset.description,
        "framework": asset.framework,
        "version": asset.version,
        "stage": asset.stage,
        "artifact_uri": asset.artifact_uri,
        "metrics": asset.metrics,
        "tags": asset.tags,
        "metadata": asset.metadata,
    }


@csrf_exempt
@require_GET
def warpdrive_data_assets(request):
    if not _token_ok(request):
        return _unauthorized()
    if _bind_tenant(request) is None:
        return JsonResponse({"detail": "X-Causality-Tenant required"}, status=400)
    from registries.models import DataAsset

    items = [_serialize_data_asset(a) for a in DataAsset.objects.all()[:200]]
    return JsonResponse({"results": items})


@csrf_exempt
@require_GET
def warpdrive_data_asset(request, key: str):
    if not _token_ok(request):
        return _unauthorized()
    if _bind_tenant(request) is None:
        return JsonResponse({"detail": "X-Causality-Tenant required"}, status=400)
    from registries.models import DataAsset

    asset = DataAsset.objects.filter(key=key).first()
    if asset is None:
        return JsonResponse({"detail": "Not found"}, status=404)
    return JsonResponse(_serialize_data_asset(asset))


@csrf_exempt
@require_GET
def warpdrive_model_assets(request):
    if not _token_ok(request):
        return _unauthorized()
    if _bind_tenant(request) is None:
        return JsonResponse({"detail": "X-Causality-Tenant required"}, status=400)
    from registries.models import ModelAsset

    items = [_serialize_model_asset(a) for a in ModelAsset.objects.all()[:200]]
    return JsonResponse({"results": items})


@csrf_exempt
@require_GET
def warpdrive_model_asset(request, key: str):
    if not _token_ok(request):
        return _unauthorized()
    if _bind_tenant(request) is None:
        return JsonResponse({"detail": "X-Causality-Tenant required"}, status=400)
    from registries.models import ModelAsset

    asset = ModelAsset.objects.filter(key=key).first()
    if asset is None:
        return JsonResponse({"detail": "Not found"}, status=404)
    return JsonResponse(_serialize_model_asset(asset))
