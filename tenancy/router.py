from __future__ import annotations

from django.conf import settings

from tenancy.context import get_current_tenant_alias


def _shared_labels() -> set[str]:
    return set(getattr(settings, "SHARED_APPS_LABELS", {"tenancy"}))


def _multi_tenant() -> bool:
    return getattr(settings, "MULTI_TENANT", True)


class TenantDatabaseRouter:
    """Route shared apps to `shared`; tenant apps to the active tenant alias."""

    def db_for_read(self, model, **hints):
        if not _multi_tenant():
            return "default"
        if model._meta.app_label in _shared_labels():
            return "shared"
        return get_current_tenant_alias() or "default"

    def db_for_write(self, model, **hints):
        return self.db_for_read(model, **hints)

    def allow_relation(self, obj1, obj2, **hints):
        if not _multi_tenant():
            return True
        shared = _shared_labels()
        a1 = obj1._meta.app_label
        a2 = obj2._meta.app_label
        if a1 in shared and a2 in shared:
            return True
        if a1 not in shared and a2 not in shared:
            return True
        return False

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if not _multi_tenant():
            return db == "default"
        shared = _shared_labels()
        if app_label in shared:
            return db == "shared"
        if db == "shared":
            return False
        if db == "default":
            return False
        if db.startswith("tenant_"):
            return app_label not in shared
        return None
