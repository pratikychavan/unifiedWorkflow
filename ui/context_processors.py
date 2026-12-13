from common.rbac import (
    user_can_manage_automations,
    user_can_manage_flows,
    user_can_manage_templates,
    user_roles,
)


def rbac(request):
    user = getattr(request, "user", None)
    return {
        "can_manage_templates": user_can_manage_templates(user),
        "can_manage_flows": user_can_manage_flows(user),
        "can_manage_automations": user_can_manage_automations(user),
        "user_roles": user_roles(user) if user else [],
    }
