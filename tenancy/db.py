"""Helpers so transactions target the active tenant DB (not `default`)."""

from __future__ import annotations

import functools
from contextlib import contextmanager
from typing import Callable, Iterator, TypeVar

from django.conf import settings
from django.db import transaction

from tenancy.context import get_current_tenant_alias

F = TypeVar("F", bound=Callable)


def tenant_db_alias() -> str:
    if not getattr(settings, "MULTI_TENANT", False):
        return "default"
    return get_current_tenant_alias() or "default"


@contextmanager
def tenant_atomic() -> Iterator[None]:
    with transaction.atomic(using=tenant_db_alias()):
        yield


def tenant_atomic_decorator(func: F) -> F:
    """Drop-in replacement for `@transaction.atomic` under multi-tenant DBs."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        with tenant_atomic():
            return func(*args, **kwargs)

    return wrapper  # type: ignore[return-value]

