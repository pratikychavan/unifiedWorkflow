from __future__ import annotations

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from common.exceptions import ValidationFailedError
from common.rbac import require_perm, user_can_manage_automations
from runtime.gitops import (
    ensure_package_repo,
    head_sha,
    publish_workspace,
    tenant_slug_or_default,
)
from runtime.ide import get_active_session, start_ide_session, stop_ide_session
from runtime.models import IdeSession, UdfPackage
from ui.helpers import handle_domain_error


DEFAULT_SOURCE = (
    "from warpdrive import load_inputs, save_outputs\n"
    "\n"
    "def run(inputs):\n"
    "    return {\"status\": \"ok\", \"echo\": inputs}\n"
    "\n"
    "if __name__ == \"__main__\":\n"
    "    save_outputs(run(load_inputs()))\n"
)


def _ide_context(udf: UdfPackage, request=None) -> dict:
    from runtime.ide import public_ide_url

    tenant = tenant_slug_or_default()
    session = get_active_session(udf, tenant_slug=tenant)
    sha = ""
    try:
        sha = head_sha(udf)[:12] if udf.git_url else ""
    except Exception:  # noqa: BLE001
        sha = ""
    ide_url = ""
    if session and session.host_label and request is not None:
        ide_url = public_ide_url(
            session.host_label, public_base=_ide_public_base(request)
        )
    elif session:
        ide_url = session.public_url or ""
    preview_outputs_json = ""
    try:
        from runtime.gitops import workspace_path
        import json as _json

        out_file = workspace_path(tenant, udf.key) / ".causality" / "outputs.json"
        if not out_file.is_file():
            out_file = workspace_path(tenant, udf.key) / ".nimbus" / "outputs.json"
        if out_file.is_file():
            data = _json.loads(out_file.read_text(encoding="utf-8"))
            preview_outputs_json = _json.dumps(data, indent=2, default=str)
    except Exception:  # noqa: BLE001
        preview_outputs_json = ""
    return {
        "ide_enabled": getattr(settings, "CODE_SERVER_ENABLED", True),
        "git_enabled": getattr(settings, "GITSERVER_ENABLED", True),
        "ide_session": session,
        "ide_url": ide_url,
        "ide_password": (session.password_hint if session else ""),
        "git_head": sha,
        "ide_preview_outputs": preview_outputs_json,
    }


@login_required
@require_perm(user_can_manage_automations)
@require_GET
def udf_list(request):
    from ui.runs import run_counts_by_package_key

    udfs = list(UdfPackage.objects.all())
    counts = run_counts_by_package_key([u.key for u in udfs])
    for u in udfs:
        u.run_count = counts.get(u.key, 0)
    return render(
        request,
        "ui/udfs/list.html",
        {
            "udfs": udfs,
            "nav": "udfs",
            "can_manage": True,
        },
    )


@login_required
@require_perm(user_can_manage_automations)
@require_http_methods(["GET", "POST"])
def udf_create(request):
    if request.method == "POST":
        try:
            key = (request.POST.get("key") or "").strip()
            name = (request.POST.get("name") or "").strip()
            if not key or not name:
                raise ValidationFailedError("Key and name are required")
            udf = UdfPackage.objects.create(
                key=key,
                name=name,
                description=request.POST.get("description") or "",
                language=request.POST.get("language") or "python",
                entrypoint=request.POST.get("entrypoint") or "main.py",
                source_kind=UdfPackage.SourceKind.GIT,
                source_code=request.POST.get("source_code") or DEFAULT_SOURCE,
                git_ref=request.POST.get("git_ref") or "main",
                outputs=[],
                created_by=request.user,
            )
            if getattr(settings, "GITSERVER_ENABLED", True):
                ensure_package_repo(udf)
            messages.success(request, "UDF package created")
            return redirect("ui:udf_detail", udf_id=udf.id)
        except Exception as exc:  # noqa: BLE001
            handle_domain_error(request, exc)
    return render(
        request,
        "ui/udfs/form.html",
        {
            "mode": "create",
            "udf": None,
            "default_source": DEFAULT_SOURCE,
            "nav": "udfs",
            "ide_enabled": False,
        },
    )


@login_required
@require_perm(user_can_manage_automations)
@require_http_methods(["GET", "POST"])
def udf_detail(request, udf_id):
    udf = get_object_or_404(UdfPackage, pk=udf_id)
    if request.method == "POST":
        try:
            key = (request.POST.get("key") or "").strip()
            name = (request.POST.get("name") or "").strip()
            if not key or not name:
                raise ValidationFailedError("Key and name are required")
            udf.key = key
            udf.name = name
            udf.description = request.POST.get("description") or ""
            udf.language = request.POST.get("language") or "python"
            udf.entrypoint = request.POST.get("entrypoint") or "main.py"
            udf.source_code = request.POST.get("source_code") or udf.source_code
            udf.git_ref = request.POST.get("git_ref") or "main"
            udf.save()
            if getattr(settings, "GITSERVER_ENABLED", True):
                ensure_package_repo(udf)
            messages.success(request, "UDF package saved")
            return redirect("ui:udf_detail", udf_id=udf.id)
        except Exception as exc:  # noqa: BLE001
            handle_domain_error(request, exc)
    from ui.runs import runs_for_udf

    ctx = {
        "mode": "edit",
        "udf": udf,
        "nav": "udfs",
        "udf_runs": runs_for_udf(udf, limit=40),
        **_ide_context(udf, request),
    }
    return render(request, "ui/udfs/form.html", ctx)


@login_required
@require_perm(user_can_manage_automations)
@require_GET
def udf_run_detail(request, udf_id, execution_id):
    import json

    from ui.runs import get_run_for_execution, registry_rows_from_outputs

    udf = get_object_or_404(UdfPackage, pk=udf_id)
    run = get_run_for_execution(execution_id)
    if run is None or run.package_key != udf.key:
        from django.http import Http404

        raise Http404("Run not found for this UDF")
    return render(
        request,
        "ui/runs/detail.html",
        {
            "run": run,
            "udf": udf,
            "back_url": f"/ui/udfs/{udf.id}/",
            "run_inputs_json": json.dumps(run.inputs, indent=2, default=str),
            "run_outputs_json": json.dumps(run.outputs, indent=2, default=str),
            "registry_rows": registry_rows_from_outputs(run.outputs),
            "package_source": udf.source_code or "",
            "package_entrypoint": udf.entrypoint or "main.py",
            "nav": "udfs",
        },
    )


@login_required
@require_perm(user_can_manage_automations)
@require_POST
def udf_delete(request, udf_id):
    udf = get_object_or_404(UdfPackage, pk=udf_id)
    session = get_active_session(udf)
    if session:
        try:
            stop_ide_session(session)
        except Exception:  # noqa: BLE001
            pass
    udf.delete()
    messages.success(request, "UDF package deleted")
    return redirect("ui:udf_list")


def _ide_public_base(request) -> str:
    """UI origin (host:port) so IDE URLs share the edge port with Causality."""
    scheme = "https" if request.is_secure() else "http"
    return f"{scheme}://{request.get_host()}"


@login_required
@require_perm(user_can_manage_automations)
@require_POST
def udf_ide_start(request, udf_id):
    udf = get_object_or_404(UdfPackage, pk=udf_id)
    try:
        if getattr(settings, "GITSERVER_ENABLED", True):
            ensure_package_repo(udf)
        session = start_ide_session(udf, public_base=_ide_public_base(request))
        if session.password_hint and session.password_hint != "(auth disabled)":
            messages.success(request, f"IDE started. Password: {session.password_hint}")
        else:
            messages.success(request, "IDE started")
    except Exception as exc:  # noqa: BLE001
        handle_domain_error(request, exc)
    return redirect("ui:udf_detail", udf_id=udf.id)


@login_required
@require_perm(user_can_manage_automations)
@require_POST
def udf_ide_stop(request, udf_id):
    udf = get_object_or_404(UdfPackage, pk=udf_id)
    session = get_active_session(udf)
    if session:
        try:
            stop_ide_session(session)
            messages.success(request, "IDE stopped")
        except Exception as exc:  # noqa: BLE001
            handle_domain_error(request, exc)
    return redirect("ui:udf_detail", udf_id=udf.id)


@login_required
@require_perm(user_can_manage_automations)
@require_POST
def udf_ide_publish(request, udf_id):
    udf = get_object_or_404(UdfPackage, pk=udf_id)
    try:
        sha = publish_workspace(udf, message="Publish from Causality IDE")
        messages.success(request, f"Published to git ({sha[:12]})")
    except Exception as exc:  # noqa: BLE001
        handle_domain_error(request, exc)
    return redirect("ui:udf_detail", udf_id=udf.id)


@login_required
@require_perm(user_can_manage_automations)
@require_GET
def udf_ide_status(request, udf_id):
    udf = get_object_or_404(UdfPackage, pk=udf_id)
    session = get_active_session(udf)
    return JsonResponse(
        {
            "status": session.status if session else IdeSession.Status.STOPPED,
            "url": session.public_url if session else "",
            "password": session.password_hint if session else "",
            "error": session.error if session else "",
        }
    )
