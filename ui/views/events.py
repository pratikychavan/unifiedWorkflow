from __future__ import annotations

import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from common.exceptions import ConflictError, StaleRevisionError, ValidationFailedError
from events.models import EventReceipt
from events.services import ingest_event
from tasks.models import TaskInstance
from ui.forms import EventIngestForm
from ui.helpers import handle_domain_error
from ui.schema_forms import parse_event_payload_from_post


@login_required
@require_http_methods(["GET", "POST"])
def event_console(request):
    form = EventIngestForm(
        request.POST or None,
        initial={"idempotency_key": str(uuid.uuid4())},
    )
    if request.method == "POST" and form.is_valid():
        try:
            payload = parse_event_payload_from_post(request.POST)
            receipt = ingest_event(
                idempotency_key=form.cleaned_data["idempotency_key"],
                event_type=form.cleaned_data["event_type"],
                task_id=form.cleaned_data["task_id"],
                payload=payload,
            )
            messages.success(request, f"Event {receipt.status}: {receipt.event_type}")
            return redirect("ui:event_console")
        except (ValidationFailedError, StaleRevisionError, ConflictError) as exc:
            handle_domain_error(request, exc)

    receipts = EventReceipt.objects.select_related("task").all()[:50]
    tasks = TaskInstance.objects.select_related(
        "flow_version__flow", "template_version__template"
    ).order_by("-created_at")[:50]
    event_types = set()
    for task in tasks:
        for edef in task.flow_version.snapshot.get("event_definitions", []):
            if edef.get("event_type"):
                event_types.add(edef["event_type"])

    default_payload_rows = [
        {"key": "approved", "value": "true", "type": "boolean"},
    ]
    return render(
        request,
        "ui/events/console.html",
        {
            "form": form,
            "receipts": receipts,
            "tasks": tasks,
            "event_types": sorted(event_types),
            "payload_rows": default_payload_rows,
            "nav": "events",
        },
    )


@login_required
@require_GET
def event_ingest_ui(request):
    return redirect("ui:event_console")
