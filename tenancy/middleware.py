from __future__ import annotations

from django.http import HttpResponseBadRequest

from tenancy.connection import ensure_tenant_connection
from tenancy.context import clear_current_tenant, set_current_tenant
from tenancy.models import Domain


class TenantMiddleware:
    """Resolve tenant from request Host and bind the tenant DB connection."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        clear_current_tenant()
        host = request.get_host().split(":")[0].lower()
        # Allow health/static on bare host without tenant in DEBUG only via skip paths
        skip_prefixes = getattr(
            request,
            "tenant_skip_prefixes",
            (
                "/static/",
                "/media/",
                "/health/",
                "/healthz",
                # Token-auth SDK; views bind tenant from X-Causality-Tenant
                "/api/warpdrive/",
            ),
        )
        path = request.path or "/"
        if any(path.startswith(p) for p in skip_prefixes):
            response = self.get_response(request)
            clear_current_tenant()
            return response

        domain = (
            Domain.objects.using("shared")
            .select_related("tenant")
            .filter(domain=host)
            .first()
        )
        if domain is None:
            # Fallback: first label as slug for *.localhost style without Domain row yet
            clear_current_tenant()
            return HttpResponseBadRequest(
                f"Unknown tenant domain: {host}. "
                "Use a provisioned domain (e.g. demo.localhost)."
            )

        tenant = domain.tenant
        if tenant.status != tenant.Status.ACTIVE:
            clear_current_tenant()
            return HttpResponseBadRequest(f"Tenant '{tenant.slug}' is not active.")

        ensure_tenant_connection(tenant)
        set_current_tenant(tenant)
        request.tenant = tenant
        try:
            response = self.get_response(request)
        finally:
            clear_current_tenant()
        return response
