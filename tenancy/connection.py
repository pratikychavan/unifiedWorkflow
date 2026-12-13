from __future__ import annotations

import copy
from typing import TYPE_CHECKING

from django.conf import settings
from django.db import connections

from tenancy.context import tenant_alias

if TYPE_CHECKING:
    from tenancy.models import Tenant


def shared_db_settings() -> dict:
    if "shared" in settings.DATABASES:
        return settings.DATABASES["shared"]
    return settings.DATABASES["default"]


def build_tenant_db_settings(db_name: str) -> dict:
    """Clone shared connection settings with a per-tenant database name."""
    cfg = copy.deepcopy(shared_db_settings())
    engine = cfg.get("ENGINE", "")
    if "sqlite" in engine:
        # Separate file next to the shared sqlite DB
        shared_name = str(cfg.get("NAME") or "db_shared.sqlite3")
        if shared_name.endswith(".sqlite3"):
            base = shared_name[: -len(".sqlite3")]
            cfg["NAME"] = f"{base}_{db_name}.sqlite3"
        else:
            cfg["NAME"] = f"{db_name}.sqlite3"
    else:
        cfg["NAME"] = db_name
    return cfg


def ensure_tenant_connection(tenant: Tenant) -> str:
    """Register a Django DB alias for the tenant if missing. Returns alias."""
    alias = tenant_alias(tenant.slug)
    if alias not in connections.databases:
        connections.databases[alias] = build_tenant_db_settings(tenant.db_name)
    return alias


def close_tenant_connection(alias: str) -> None:
    if alias in connections:
        connections[alias].close()
