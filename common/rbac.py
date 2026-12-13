"""Role-based access for Admin / Developer / Validator duties."""

from __future__ import annotations

from functools import wraps

from django.contrib.auth import get_user_model
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied

PERM_MANAGE_TEMPLATES = "config.manage_task_templates"
PERM_MANAGE_FLOWS = "config.manage_governance_flows"

ROLE_ADMIN = "Admin"
ROLE_DEVELOPER = "Developer"
ROLE_VALIDATOR = "Validator"

ALL_ROLES = (ROLE_ADMIN, ROLE_DEVELOPER, ROLE_VALIDATOR)


def user_in_role(user, role: str) -> bool:
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False) and role == ROLE_ADMIN:
        return True
    return user.groups.filter(name=role).exists()


def user_roles(user) -> list[str]:
    if not user or not getattr(user, "is_authenticated", False):
        return []
    names = set(user.groups.values_list("name", flat=True))
    roles = [r for r in ALL_ROLES if r in names]
    if getattr(user, "is_superuser", False) and ROLE_ADMIN not in roles:
        roles.insert(0, ROLE_ADMIN)
    return roles


def user_can_manage_templates(user) -> bool:
    """Only Admin (or superuser) manages task templates."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False):
        return True
    return user_in_role(user, ROLE_ADMIN) or user.has_perm(PERM_MANAGE_TEMPLATES)


def user_can_manage_flows(user) -> bool:
    """Validators create/manage governance flows."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False):
        return True
    return user_in_role(user, ROLE_VALIDATOR) or user.has_perm(PERM_MANAGE_FLOWS)


def user_can_manage_automations(user) -> bool:
    """Validators create/manage UDFs and automations."""
    return user_can_manage_flows(user)


def users_in_role(role: str):
    User = get_user_model()
    return User.objects.filter(groups__name=role, is_active=True).order_by("username")


def resolve_role_assignee(role: str, *, current_assignee=None, reporter=None):
    """
    Pick an active user for a role.
    Prefer keeping current assignee / reporter when they already hold the role.
    """
    role = (role or "").strip()
    if not role:
        return None
    members = list(users_in_role(role))
    if not members:
        return None
    member_ids = {u.id for u in members}
    if current_assignee and current_assignee.id in member_ids:
        return current_assignee
    if reporter and reporter.id in member_ids:
        return reporter
    # Prefer someone other than the reporter when handing off roles
    if reporter:
        for user in members:
            if user.id != reporter.id:
                return user
    return members[0]


def require_perm(check, *, message: str = "You do not have permission for this action."):
    """Decorator: require login + permission check callable(user) -> bool."""

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            user = request.user
            if not getattr(user, "is_authenticated", False):
                return redirect_to_login(request.get_full_path())
            if not check(user):
                raise PermissionDenied(message)
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator
