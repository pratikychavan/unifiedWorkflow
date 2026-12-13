from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from common.exceptions import ValidationFailedError
from common.rbac import require_perm, user_can_manage_automations
from pipelines.models import OutputMediaType, UserDefinedFunction
from pipelines.services import parse_output_rows
from ui.helpers import handle_domain_error


MEDIA_CHOICES = list(OutputMediaType.choices)


@login_required
@require_perm(user_can_manage_automations)
@require_GET
def udf_list(request):
    return render(
        request,
        "ui/udfs/list.html",
        {
            "udfs": UserDefinedFunction.objects.all(),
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
            udf = UserDefinedFunction.objects.create(
                key=key,
                name=name,
                description=request.POST.get("description") or "",
                language=request.POST.get("language") or "python",
                placeholder_code=request.POST.get("placeholder_code") or "",
                outputs=parse_output_rows(request.POST, "out"),
                created_by=request.user,
            )
            messages.success(request, "UDF created")
            return redirect("ui:udf_detail", udf_id=udf.id)
        except Exception as exc:  # noqa: BLE001
            handle_domain_error(request, exc)
    return render(
        request,
        "ui/udfs/form.html",
        {
            "mode": "create",
            "udf": None,
            "outputs": [],
            "media_choices": MEDIA_CHOICES,
            "nav": "udfs",
        },
    )


@login_required
@require_perm(user_can_manage_automations)
@require_http_methods(["GET", "POST"])
def udf_detail(request, udf_id):
    udf = get_object_or_404(UserDefinedFunction, pk=udf_id)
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
            udf.placeholder_code = request.POST.get("placeholder_code") or ""
            udf.outputs = parse_output_rows(request.POST, "out")
            udf.save()
            messages.success(request, "UDF saved")
            return redirect("ui:udf_detail", udf_id=udf.id)
        except Exception as exc:  # noqa: BLE001
            handle_domain_error(request, exc)
    return render(
        request,
        "ui/udfs/form.html",
        {
            "mode": "edit",
            "udf": udf,
            "outputs": udf.outputs or [],
            "media_choices": MEDIA_CHOICES,
            "nav": "udfs",
        },
    )


@login_required
@require_perm(user_can_manage_automations)
@require_POST
def udf_delete(request, udf_id):
    udf = get_object_or_404(UserDefinedFunction, pk=udf_id)
    udf.delete()
    messages.success(request, "UDF deleted")
    return redirect("ui:udf_list")
