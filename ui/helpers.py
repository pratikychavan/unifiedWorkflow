from __future__ import annotations

import json

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import render

from common.exceptions import ConflictError, StaleRevisionError, ValidationFailedError


def parse_json_field(raw: str, field_name: str = "JSON") -> dict | list:
    raw = (raw or "").strip()
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValidationFailedError(f"Invalid {field_name}: {exc}") from exc
    if not isinstance(value, (dict, list)):
        raise ValidationFailedError(f"{field_name} must be an object or array")
    return value


def handle_domain_error(request, exc: Exception) -> None:
    if isinstance(exc, StaleRevisionError):
        messages.error(
            request,
            f"Stale revision: task is now in {exc.current_state} @ r{exc.current_revision}. Refresh and retry.",
        )
    elif isinstance(exc, (ValidationFailedError, ConflictError)):
        details = getattr(exc, "details", None) or {}
        suffix = f" ({details})" if details else ""
        messages.error(request, f"{exc}{suffix}")
    else:
        messages.error(request, str(exc))


def htmx_redirect(url: str) -> HttpResponse:
    response = HttpResponse(status=204)
    response["HX-Redirect"] = url
    return response


def render_flash(request) -> HttpResponse:
    return render(request, "ui/partials/flash.html")
