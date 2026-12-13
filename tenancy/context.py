from __future__ import annotations

import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from tenancy.models import Tenant

_local = threading.local()


def set_current_tenant(tenant: Tenant | None) -> None:
    _local.tenant = tenant


def get_current_tenant() -> Tenant | None:
    return getattr(_local, "tenant", None)


def get_current_tenant_alias() -> str | None:
    tenant = get_current_tenant()
    if tenant is None:
        return None
    return tenant_alias(tenant.slug)


def tenant_alias(slug: str) -> str:
    return f"tenant_{slug}"


def clear_current_tenant() -> None:
    _local.tenant = None
