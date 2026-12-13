from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from common.exceptions import ConflictError, StaleRevisionError, ValidationFailedError
from hitl.models import GovernanceAction
from hitl.services import submit_decision
from ui.forms import ActionSubmitForm
from ui.helpers import handle_domain_error


@login_required
@require_GET
def action_list(request):
    qs = GovernanceAction.objects.select_related(
        "task", "task__flow_version__flow", "assignee"
    ).all()
    status = request.GET.get("status", "OPEN")
    mine = request.GET.get("mine") in {"1", "true", "yes"}
    if status:
        qs = qs.filter(status=status)
    if mine:
        qs = qs.filter(assignee=request.user)
    return render(
        request,
        "ui/actions/list.html",
        {"actions": qs[:100], "status": status, "mine": mine, "nav": "actions"},
    )


@login_required
@require_GET
def action_detail(request, action_id):
    action = get_object_or_404(
        GovernanceAction.objects.select_related("task", "assignee"),
        pk=action_id,
    )
    outgoing = action.task.flow_version.outgoing_transitions(action.state_key)
    form = ActionSubmitForm(
        initial={
            "expected_action_revision": action.action_revision,
            "expected_task_revision": action.task.state_revision,
            "to_state": next(
                (t.get("to_state") for t in outgoing if t.get("key") == action.transition_key),
                "",
            ),
            "decision_type": "approve",
        }
    )
    return render(
        request,
        "ui/actions/detail.html",
        {"action": action, "form": form, "outgoing": outgoing, "nav": "actions"},
    )


@login_required
@require_POST
def action_submit(request, action_id):
    action = get_object_or_404(GovernanceAction, pk=action_id)
    form = ActionSubmitForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Invalid decision form")
        return redirect("ui:action_detail", action_id=action_id)

    decision_type = form.cleaned_data["decision_type"]
    to_state = form.cleaned_data.get("to_state") or ""
    decision = {"type": decision_type}
    if to_state:
        decision["to_state"] = to_state
        if decision_type == "reject":
            decision["reject_state"] = to_state

    try:
        result = submit_decision(
            action,
            decision=decision,
            expected_action_revision=form.cleaned_data["expected_action_revision"],
            expected_task_revision=form.cleaned_data["expected_task_revision"],
            user=request.user,
            comments=form.cleaned_data.get("comments") or "",
        )
        messages.success(request, f"Decision recorded: {result['outcome']}")
        return redirect("ui:task_detail", task_id=action.task_id)
    except (ValidationFailedError, StaleRevisionError, ConflictError) as exc:
        handle_domain_error(request, exc)
        return redirect("ui:action_detail", action_id=action_id)
