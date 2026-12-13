from __future__ import annotations

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from common.exceptions import ConflictError, StaleRevisionError, ValidationFailedError
from config.models import (
    GovernanceFlow,
    GovernanceFlowVersion,
    TaskTemplate,
    TaskTemplateVersion,
)
from executions.models import PipelineExecution
from executions.services import flow_state_udf_key, retry_execution, start_pipeline_execution
from pipelines.models import UserDefinedFunction
from tasks.bindings import (
    OPERATORS,
    binding_source_options,
    declared_output_names,
    get_state_binding,
    parse_binding_from_post,
    set_state_binding,
)
from tasks.models import TaskInstance
from tasks.services import assign_task, create_task, manual_transition, patch_task_data
from ui.forms import TransitionForm
from ui.helpers import handle_domain_error
from ui.schema_forms import (
    build_task_field_form,
    extract_task_data,
    flow_diagram_mermaid,
    template_fields,
)

User = get_user_model()


def _assignable_users():
    return User.objects.filter(is_active=True).order_by("username")


def _published_templates():
    items = []
    for template in TaskTemplate.objects.all().order_by("name"):
        tv = template.versions.order_by("-version").first()
        if tv:
            items.append(
                {
                    "template_version_id": str(tv.id),
                    "label": f"{template.name} (v{tv.version})",
                    "fields": template_fields(tv.snapshot),
                }
            )
    return items


def _published_flows():
    items = []
    for flow in GovernanceFlow.objects.all().order_by("name"):
        fv = flow.versions.order_by("-version").first()
        if fv:
            items.append(
                {
                    "flow_version_id": str(fv.id),
                    "label": f"{flow.name} (v{fv.version})",
                }
            )
    return items


def _render_task_list(request, *, scope: str):
    qs = TaskInstance.objects.select_related(
        "template_version__template",
        "flow_version__flow",
        "created_by",
        "assignee",
    ).all()
    if scope == "mine":
        qs = qs.filter(Q(assignee=request.user) | Q(created_by=request.user))
    state = request.GET.get("state", "").strip()
    if state:
        qs = qs.filter(current_state_key=state)
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(display_id__icontains=q) | Q(title__icontains=q))
    states = (
        TaskInstance.objects.order_by("current_state_key")
        .values_list("current_state_key", flat=True)
        .distinct()
    )
    return render(
        request,
        "ui/tasks/list.html",
        {
            "tasks": qs[:100],
            "states": states,
            "selected_state": state,
            "q": q,
            "scope": scope,
            "nav": "my-tasks" if scope == "mine" else "tasks",
            "page_title": "My tasks" if scope == "mine" else "All tasks",
        },
    )


@login_required
@require_GET
def task_list(request):
    scope = request.GET.get("scope", "all").strip() or "all"
    if scope not in ("all", "mine"):
        scope = "all"
    return _render_task_list(request, scope=scope)


@login_required
@require_GET
def my_task_list(request):
    return _render_task_list(request, scope="mine")


@login_required
@require_http_methods(["GET", "POST"])
def task_create(request):
    templates = _published_templates()
    flows = _published_flows()
    users = _assignable_users()
    selected_tv = request.POST.get("template_version_id") or (
        templates[0]["template_version_id"] if templates else ""
    )
    selected_fv = request.POST.get("flow_version_id") or (
        flows[0]["flow_version_id"] if flows else ""
    )
    title = (request.POST.get("title") or "").strip()
    selected_assignee = request.POST.get("assignee_id") or str(request.user.id)
    field_defs = []
    for opt in templates:
        if opt["template_version_id"] == selected_tv:
            field_defs = opt["fields"]
            break

    field_form = build_task_field_form(
        field_defs, data=request.POST if request.method == "POST" else None
    )

    if request.method == "POST":
        if not selected_tv or not selected_fv:
            messages.error(request, "Select a published template and flow")
        elif not title:
            messages.error(request, "Title is required")
        elif field_form.is_valid():
            try:
                data = extract_task_data(field_defs, field_form)
                tv = TaskTemplateVersion.objects.get(pk=selected_tv)
                fv = GovernanceFlowVersion.objects.get(pk=selected_fv)
                assignee = None
                if selected_assignee:
                    assignee = User.objects.filter(
                        pk=selected_assignee, is_active=True
                    ).first()
                    if not assignee:
                        raise ValidationFailedError("Invalid assignee")
                task = create_task(
                    template_version=tv,
                    flow_version=fv,
                    data=data,
                    user=request.user,
                    title=title,
                    assignee=assignee,
                )
                messages.success(
                    request,
                    f"{task.display_id} created in {task.current_state_key}",
                )
                return redirect("ui:task_detail", task_id=task.id)
            except (
                ValidationFailedError,
                StaleRevisionError,
                ConflictError,
                TaskTemplateVersion.DoesNotExist,
                GovernanceFlowVersion.DoesNotExist,
            ) as exc:
                handle_domain_error(request, exc)

    return render(
        request,
        "ui/tasks/create.html",
        {
            "templates": templates,
            "flows": flows,
            "users": users,
            "selected_tv": selected_tv,
            "selected_fv": selected_fv,
            "selected_assignee": selected_assignee,
            "title": title,
            "field_form": field_form,
            "field_defs": field_defs,
            "nav": "my-tasks",
        },
    )


@login_required
@require_GET
def task_fields_partial(request):
    """HTMX: reload field inputs when pair changes."""
    tv_id = request.GET.get("template_version_id", "")
    field_defs = []
    try:
        tv = TaskTemplateVersion.objects.get(pk=tv_id)
        field_defs = template_fields(tv.snapshot)
    except (TaskTemplateVersion.DoesNotExist, ValueError):
        pass
    field_form = build_task_field_form(field_defs)
    return render(
        request,
        "ui/partials/task_fields.html",
        {"field_form": field_form, "field_defs": field_defs},
    )


@login_required
@require_http_methods(["GET", "POST"])
def task_detail(request, task_id):
    task = get_object_or_404(
        TaskInstance.objects.select_related(
            "template_version__template",
            "flow_version__flow",
            "created_by",
            "assignee",
        ),
        pk=task_id,
    )
    field_defs = template_fields(task.template_version.snapshot)
    if request.method == "POST" and request.POST.get("form") == "data":
        field_form = build_task_field_form(field_defs, data=request.POST)
        if field_form.is_valid():
            try:
                data = extract_task_data(field_defs, field_form)
                patch_task_data(task, data, user=request.user)
                messages.success(request, "Task data updated")
                return redirect("ui:task_detail", task_id=task.id)
            except (ValidationFailedError, StaleRevisionError, ConflictError) as exc:
                handle_domain_error(request, exc)
    elif request.method == "POST" and request.POST.get("form") == "assignee":
        assignee_id = (request.POST.get("assignee_id") or "").strip()
        try:
            assignee = None
            if assignee_id:
                assignee = User.objects.filter(pk=assignee_id, is_active=True).first()
                if not assignee:
                    raise ValidationFailedError("Invalid assignee")
            assign_task(task, assignee=assignee, user=request.user)
            messages.success(request, "Assignee updated")
            return redirect("ui:task_detail", task_id=task.id)
        except (ValidationFailedError, StaleRevisionError, ConflictError) as exc:
            handle_domain_error(request, exc)
        field_form = build_task_field_form(field_defs, initial=task.data or {})
    elif request.method == "POST" and request.POST.get("form") == "binding":
        try:
            binding = parse_binding_from_post(request.POST)
            set_state_binding(
                task, task.current_state_key, binding, actor=request.user
            )
            messages.success(
                request,
                f"UDF binding saved for state {task.current_state_key}",
            )
            return redirect("ui:task_detail", task_id=task.id)
        except (ValidationFailedError, StaleRevisionError, ConflictError) as exc:
            handle_domain_error(request, exc)
        field_form = build_task_field_form(field_defs, initial=task.data or {})
    else:
        field_form = build_task_field_form(field_defs, initial=task.data or {})

    outgoing = task.flow_version.outgoing_transitions(task.current_state_key)
    manual_edges = list(outgoing)
    executions = task.executions.all()[:20]
    latest_execution = executions[0] if executions else None
    actions = task.governance_actions.filter(status="OPEN")
    diagram = flow_diagram_mermaid(
        task.flow_version.snapshot, current_state=task.current_state_key
    )
    binding = get_state_binding(task)
    state_cfg = task.flow_version.get_state(task.current_state_key) or {}
    udf_key = binding.get("udf_key") or flow_state_udf_key(state_cfg)
    output_names = declared_output_names(udf_key)
    field_names = [f.get("name") for f in field_defs if f.get("name")]
    to_states = sorted(
        {t.get("to_state") for t in outgoing if t.get("to_state")}
    )
    source_options = binding_source_options(task, field_names=field_names)
    input_rows = [
        {"name": k, "source": v}
        for k, v in (binding.get("input_mapping") or {}).items()
    ]
    map_rows = [
        {"output": k, "field": v}
        for k, v in (binding.get("output_field_map") or {}).items()
    ]
    if not map_rows and output_names:
        map_rows = [{"output": output_names[0], "field": field_names[0] if field_names else ""}]
    auto_rows = list(binding.get("auto_transitions") or [])
    if not auto_rows:
        auto_rows = [
            {
                "output_key": output_names[0] if output_names else "",
                "operator": "eq",
                "value": "",
                "to_state": to_states[0] if to_states else "",
            }
        ]

    return render(
        request,
        "ui/tasks/detail.html",
        {
            "task": task,
            "manual_edges": manual_edges,
            "executions": executions,
            "latest_execution": latest_execution,
            "open_actions": actions,
            "field_form": field_form,
            "field_defs": field_defs,
            "diagram": diagram,
            "history_kind": request.GET.get("history", "governance"),
            "udfs": UserDefinedFunction.objects.all(),
            "binding": binding,
            "udf_key": udf_key,
            "flow_udf": flow_state_udf_key(state_cfg),
            "output_names": output_names,
            "field_names": field_names,
            "source_options": source_options,
            "input_rows": input_rows,
            "map_rows": map_rows,
            "auto_rows": auto_rows,
            "operators": OPERATORS,
            "to_states": to_states,
            "users": _assignable_users(),
            "nav": "tasks",
        },
    )


@login_required
@require_GET
def task_binding_outputs(request, task_id):
    """HTMX: refresh mapping options when UDF selection changes."""
    task = get_object_or_404(TaskInstance, pk=task_id)
    udf_key = request.GET.get("udf_key", "")
    field_names = [
        f.get("name")
        for f in template_fields(task.template_version.snapshot)
        if f.get("name")
    ]
    output_names = declared_output_names(udf_key)
    outgoing = task.flow_version.outgoing_transitions(task.current_state_key)
    to_states = sorted({t.get("to_state") for t in outgoing if t.get("to_state")})
    source_options = binding_source_options(task, field_names=field_names)
    input_rows = [{"name": "", "source": ""}]
    map_rows = [
        {"output": o, "field": field_names[0] if field_names else ""}
        for o in output_names[:3]
    ] or [{"output": "", "field": ""}]
    auto_rows = [
        {
            "output_key": output_names[0] if output_names else "",
            "operator": "eq",
            "value": "",
            "to_state": to_states[0] if to_states else "",
        }
    ]
    return render(
        request,
        "ui/partials/task_binding_maps.html",
        {
            "task": task,
            "output_names": output_names,
            "field_names": field_names,
            "source_options": source_options,
            "input_rows": input_rows,
            "map_rows": map_rows,
            "auto_rows": auto_rows,
            "operators": OPERATORS,
            "to_states": to_states,
        },
    )


@login_required
@require_POST
def task_patch_data(request, task_id):
    return task_detail(request, task_id)


@login_required
@require_POST
def task_transition(request, task_id):
    task = get_object_or_404(TaskInstance, pk=task_id)
    form = TransitionForm(request.POST)
    if form.is_valid():
        try:
            manual_transition(
                task,
                to_state=form.cleaned_data["to_state"],
                expected_revision=form.cleaned_data["expected_revision"],
                user=request.user,
                note=form.cleaned_data.get("note") or "",
            )
            messages.success(request, f"Transitioned to {form.cleaned_data['to_state']}")
        except (ValidationFailedError, StaleRevisionError, ConflictError) as exc:
            handle_domain_error(request, exc)
    else:
        messages.error(request, "Invalid transition form")
    return redirect("ui:task_detail", task_id=task_id)


@login_required
@require_POST
def task_pipeline(request, task_id):
    task = get_object_or_404(TaskInstance, pk=task_id)
    action = request.POST.get("action", "trigger")
    try:
        if action == "retry":
            execution = retry_execution(task, actor=request.user)
            messages.success(request, f"Retry started ({execution.status})")
        else:
            execution = start_pipeline_execution(
                task,
                trigger_source=PipelineExecution.TriggerSource.MANUAL,
                actor=request.user,
                evaluate_after=True,
            )
            messages.success(request, f"UDF run {execution.status}")
    except (ValidationFailedError, StaleRevisionError, ConflictError) as exc:
        handle_domain_error(request, exc)
    return redirect("ui:task_detail", task_id=task_id)


@login_required
@require_GET
def task_history_partial(request, task_id):
    task = get_object_or_404(TaskInstance, pk=task_id)
    kind = request.GET.get("kind", "governance")
    context = {"task": task, "kind": kind}
    if kind == "task":
        context["rows"] = task.task_history.all()[:50]
    elif kind == "execution":
        context["rows"] = task.execution_history.all()[:50]
    elif kind == "event":
        context["rows"] = task.event_history.all()[:50]
    else:
        kind = "governance"
        context["kind"] = kind
        context["rows"] = task.governance_history.all()[:50]
    return render(request, "ui/partials/history.html", context)
