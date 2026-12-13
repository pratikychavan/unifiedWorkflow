from __future__ import annotations

import logging
import re

from django.conf import settings
from django.core.management import call_command
from django.db import connections

from tenancy.connection import (
    build_tenant_db_settings,
    ensure_tenant_connection,
    shared_db_settings,
)
from tenancy.context import set_current_tenant, clear_current_tenant, tenant_alias
from tenancy.models import Domain, Tenant

logger = logging.getLogger(__name__)

_SLUG_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,62}[a-z0-9])?$")


def validate_slug(slug: str) -> str:
    slug = (slug or "").strip().lower()
    if not _SLUG_RE.match(slug):
        raise ValueError(
            "Slug must be lowercase alphanumeric / hyphens, 1-64 chars, "
            "and not start/end with a hyphen."
        )
    return slug


def create_physical_database(db_name: str) -> None:
    """CREATE DATABASE on Postgres, or ensure SQLite file path is ready."""
    shared = shared_db_settings()
    engine = shared.get("ENGINE", "")
    if "sqlite" in engine:
        # File is created on first connect
        return

    # Connect to maintenance DB (postgres) to create the tenant database
    maint = dict(shared)
    maint_name = "postgres"
    alias = "_tenant_provision_maint"
    connections.databases[alias] = {**maint, "NAME": maint_name}
    try:
        conn = connections[alias]
        conn.ensure_connection()
        conn.set_autocommit(True)
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_database WHERE datname = %s", [db_name])
            exists = cursor.fetchone()
            if not exists:
                # DB names can't be parameterized as identifiers safely — validate
                if not re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", db_name):
                    raise ValueError(f"Invalid database name: {db_name}")
                cursor.execute(f'CREATE DATABASE "{db_name}"')
                logger.info("Created database %s", db_name)
    finally:
        connections[alias].close()
        connections.databases.pop(alias, None)


def migrate_tenant_database(tenant: Tenant) -> None:
    alias = ensure_tenant_connection(tenant)
    # Bind tenant so historical RunPython migrations hit the tenant DB via the router.
    set_current_tenant(tenant)
    try:
        call_command("migrate", database=alias, interactive=False, verbosity=1)
    finally:
        clear_current_tenant()


def provision_tenant(
    *,
    slug: str,
    name: str = "",
    domain: str = "",
    seed: bool = False,
) -> Tenant:
    slug = validate_slug(slug)
    db_name = f"tenant_{slug.replace('-', '_')}"
    name = name or slug.replace("-", " ").title()
    domain = (domain or f"{slug}.localhost").strip().lower()

    tenant, created = Tenant.objects.using("shared").get_or_create(
        slug=slug,
        defaults={
            "name": name,
            "db_name": db_name,
            "status": Tenant.Status.PROVISIONING,
        },
    )
    if not created:
        db_name = tenant.db_name

    Domain.objects.using("shared").update_or_create(
        domain=domain,
        defaults={"tenant": tenant, "is_primary": True},
    )

    create_physical_database(db_name)
    # Ensure connection settings exist before migrate
    connections.databases[tenant_alias(slug)] = build_tenant_db_settings(db_name)
    migrate_tenant_database(tenant)

    tenant.status = Tenant.Status.ACTIVE
    tenant.name = name
    tenant.save(using="shared", update_fields=["status", "name", "updated_at"])

    if seed:
        ensure_tenant_connection(tenant)
        set_current_tenant(tenant)
        try:
            call_command("seed_demo", verbosity=1)
        finally:
            clear_current_tenant()

    return tenant


def iter_active_tenants():
    return Tenant.objects.using("shared").filter(status=Tenant.Status.ACTIVE)
