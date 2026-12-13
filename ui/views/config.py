from __future__ import annotations

import json

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from common.exceptions import ConflictError, ValidationFailedError
from common.rbac import (
    ALL_ROLES,
    require_perm,
    user_can_manage_flows,
    user_can_manage_templates,
)
from config.models import GovernanceFlow, TaskTemplate, TemplateFlowLink
from config.services import publish_flow, publish_template, validate_flow_draft, validate_template_draft
from runtime.models import UdfPackage
from ui.forms import FlowMetaForm, LinkForm, TemplateMetaForm
from ui.helpers import handle_domain_error
from ui.schema_forms import (
    EXECUTION_MODE_CHOICES,
    FIELD_TYPE_CHOICES,
    TRANSITION_MODE_CHOICES,
    condition_display,
    flatten_state_input_mappings,
    flow_diagram_mermaid,
    parse_flow_draft_from_post,
    parse_template_fields_from_post,
)


@login_required
@require_perm(user_can_manage_templates)
@require_GET
def template_list(request):
    templates = TaskTemplate.objects.all().order_by("name")
    return render(
        request,
        "ui/config/template_list.html",
        {
            "templates": templates,
            "nav": "templates",
            "can_manage": True,
        },
    )


def _save_template_from_post(request, template: TaskTemplate | None = None):
    meta = TemplateMetaForm(request.POST)
    if not meta.is_valid():
        raise ValidationFailedError("Name is required")
    fields = parse_template_fields_from_post(request.POST)
    draft = validate_template_draft(
        {
            "fields": fields,
            "validations": (template.draft or {}).get("validations", {}) if template else {},
            "metadata": (template.draft or {}).get("metadata", {}) if template else {},
        }
    )
    if template is None:
        template = TaskTemplate(created_by=request.user)
    template.name = meta.cleaned_data["name"]
    template.description = meta.cleaned_data.get("description") or ""
    template.draft = draft
    template.save()
    return template


@login_required
@require_perm(user_can_manage_templates)
@require_http_methods(["GET", "POST"])
def template_create(request):
    if request.method == "POST":
        try:
            template = _save_template_from_post(request)
            messages.success(request, "Template created")
            return redirect("ui:template_detail", template_id=template.id)
        except (ValidationFailedError, ConflictError) as exc:
            handle_domain_error(request, exc)
            fields = parse_template_fields_from_post(request.POST)
            meta = TemplateMetaForm(request.POST)
    else:
        meta = TemplateMetaForm()
        fields = [
            {"name": "model_name", "type": "string", "required": True},
            {"name": "model_version", "type": "string", "required": True},
        ]
    return render(
        request,
        "ui/config/template_form.html",
        {
            "meta": meta,
            "fields": fields,
            "field_types": FIELD_TYPE_CHOICES,
            "mode": "create",
            "nav": "templates",
            "can_manage": True,
        },
    )


@login_required
@require_perm(user_can_manage_templates)
@require_http_methods(["GET", "POST"])
def template_detail(request, template_id):
    template = get_object_or_404(TaskTemplate, pk=template_id)
    can_manage = True
    if request.method == "POST":
        try:
            template = _save_template_from_post(request, template)
            messages.success(request, "Template draft saved")
            return redirect("ui:template_detail", template_id=template.id)
        except (ValidationFailedError, ConflictError) as exc:
            handle_domain_error(request, exc)
            fields = parse_template_fields_from_post(request.POST)
            meta = TemplateMetaForm(request.POST)
    else:
        meta = TemplateMetaForm(
            initial={"name": template.name, "description": template.description}
        )
        fields = list((template.draft or {}).get("fields") or [])
    versions = template.versions.all()[:20]
    return render(
        request,
        "ui/config/template_detail.html",
        {
            "template": template,
            "meta": meta,
            "fields": fields,
            "field_types": FIELD_TYPE_CHOICES,
            "versions": versions,
            "nav": "templates",
            "can_manage": can_manage,
        },
    )


@login_required
@require_perm(user_can_manage_templates)
@require_POST
def template_publish(request, template_id):
    template = get_object_or_404(TaskTemplate, pk=template_id)
    try:
        version = publish_template(template, user=request.user)
        messages.success(request, f"Published template v{version.version}")
    except (ValidationFailedError, ConflictError) as exc:
        handle_domain_error(request, exc)
    return redirect("ui:template_detail", template_id=template.id)


@login_required
@require_perm(user_can_manage_flows)
@require_GET
def flow_list(request):
    flows = GovernanceFlow.objects.all().order_by("name")
    return render(
        request,
        "ui/config/flow_list.html",
        {
            "flows": flows,
            "nav": "flows",
            "can_manage": True,
        },
    )


def _save_flow_from_post(request, flow: GovernanceFlow | None = None):
    meta = FlowMetaForm(request.POST)
    if not meta.is_valid():
        raise ValidationFailedError("Name is required")
    draft = parse_flow_draft_from_post(request.POST)
    if not draft.get("initial_state") and draft.get("states"):
        draft["initial_state"] = draft["states"][0]["key"]
    draft = validate_flow_draft(draft)
    if flow is None:
        flow = GovernanceFlow(created_by=request.user)
    flow.name = meta.cleaned_data["name"]
    flow.description = meta.cleaned_data.get("description") or ""
    flow.draft = draft
    flow.save()
    return flow


@login_required
@require_perm(user_can_manage_flows)
@require_http_methods(["GET", "POST"])
def flow_create(request):
    if request.method == "POST":
        try:
            flow = _save_flow_from_post(request)
            messages.success(request, "Flow created")
            return redirect("ui:flow_detail", flow_id=flow.id)
        except (ValidationFailedError, ConflictError) as exc:
            handle_domain_error(request, exc)
            draft = parse_flow_draft_from_post(request.POST)
            meta = FlowMetaForm(request.POST)
    else:
        meta = FlowMetaForm(initial={"initial_state": "Submitted"})
        draft = {
            "initial_state": "Submitted",
            "states": [
                {
                    "key": "Submitted",
                    "name": "Submitted",
                    "execution_mode": "MANUAL",
                    "pipeline": None,
                },
                {
                    "key": "Approved",
                    "name": "Approved",
                    "execution_mode": "MANUAL",
                    "pipeline": None,
                },
            ],
            "transitions": [
                {
                    "key": "Submitted->Approved",
                    "from_state": "Submitted",
                    "to_state": "Approved",
                    "mode": "MANUAL_ONLY",
                    "conditions": True,
                }
            ],
            "event_definitions": [],
        }
    return render(
        request,
        "ui/config/flow_form.html",
        {
            "meta": meta,
            "draft": draft,
            "diagram": flow_diagram_mermaid(draft),
            "condition_rows": [
                {**t, "condition_text": condition_display(t.get("conditions", True))}
                for t in draft.get("transitions", [])
            ],
            "state_input_rows": flatten_state_input_mappings(draft),
            "execution_modes": EXECUTION_MODE_CHOICES,
            "transition_modes": TRANSITION_MODE_CHOICES,
            "assign_roles": ALL_ROLES,
            "existing_states_json": json.dumps(draft.get("states", [])),
            "existing_transitions_json": json.dumps(draft.get("transitions", [])),
            "udfs": UdfPackage.objects.all(),
            "mode": "create",
            "nav": "flows",
            "can_manage": True,
        },
    )


@login_required
@require_perm(user_can_manage_flows)
@require_http_methods(["GET", "POST"])
def flow_detail(request, flow_id):
    flow = get_object_or_404(GovernanceFlow, pk=flow_id)
    can_manage = True
    if request.method == "POST":
        try:
            flow = _save_flow_from_post(request, flow)
            messages.success(request, "Flow draft saved")
            return redirect("ui:flow_detail", flow_id=flow.id)
        except (ValidationFailedError, ConflictError) as exc:
            handle_domain_error(request, exc)
            draft = parse_flow_draft_from_post(request.POST)
            meta = FlowMetaForm(request.POST)
    else:
        draft = flow.draft or {}
        meta = FlowMetaForm(
            initial={
                "name": flow.name,
                "description": flow.description,
                "initial_state": draft.get("initial_state", ""),
            }
        )
    versions = flow.versions.all()[:20]
    from ui.runs import flow_draft_udf_associations

    return render(
        request,
        "ui/config/flow_detail.html",
        {
            "flow": flow,
            "meta": meta,
            "draft": draft,
            "diagram": flow_diagram_mermaid(draft),
            "condition_rows": [
                {**t, "condition_text": condition_display(t.get("conditions", True))}
                for t in draft.get("transitions", [])
            ],
            "state_input_rows": flatten_state_input_mappings(draft),
            "execution_modes": EXECUTION_MODE_CHOICES,
            "transition_modes": TRANSITION_MODE_CHOICES,
            "assign_roles": ALL_ROLES,
            "existing_states_json": json.dumps(draft.get("states", [])),
            "existing_transitions_json": json.dumps(draft.get("transitions", [])),
            "udfs": UdfPackage.objects.all(),
            "flow_udfs": flow_draft_udf_associations(draft or {}),
            "versions": versions,
            "nav": "flows",
            "can_manage": can_manage,
        },
    )


@login_required
@require_perm(user_can_manage_flows)
@require_POST
def flow_publish(request, flow_id):
    flow = get_object_or_404(GovernanceFlow, pk=flow_id)
    try:
        version = publish_flow(flow, user=request.user)
        messages.success(request, f"Published flow v{version.version}")
    except (ValidationFailedError, ConflictError) as exc:
        handle_domain_error(request, exc)
    return redirect("ui:flow_detail", flow_id=flow.id)


@login_required
@require_GET
def link_list(request):
    links = TemplateFlowLink.objects.select_related("template", "flow").all()
    templates = TaskTemplate.objects.all().order_by("name")
    flows = GovernanceFlow.objects.all().order_by("name")
    form = LinkForm()
    return render(
        request,
        "ui/config/links.html",
        {
            "links": links,
            "templates": templates,
            "flows": flows,
            "form": form,
            "nav": "links",
        },
    )


@login_required
@require_POST
def link_create(request):
    form = LinkForm(request.POST)
    if form.is_valid():
        try:
            TemplateFlowLink.objects.get_or_create(
                template_id=form.cleaned_data["template_id"],
                flow_id=form.cleaned_data["flow_id"],
            )
            messages.success(request, "Link created")
        except Exception as exc:  # noqa: BLE001
            handle_domain_error(request, exc)
    else:
        messages.error(request, "Invalid link form")
    return redirect("ui:link_list")


@login_required
@require_POST
def link_delete(request, link_id):
    link = get_object_or_404(TemplateFlowLink, pk=link_id)
    link.delete()
    messages.success(request, "Link removed")
    return redirect("ui:link_list")
