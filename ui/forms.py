from django import forms
from django.contrib.auth.forms import AuthenticationForm

from ui.schema_forms import (
    EXECUTION_MODE_CHOICES,
    FIELD_TYPE_CHOICES,
    TRANSITION_MODE_CHOICES,
)


class LoginForm(AuthenticationForm):
    username = forms.CharField(
        widget=forms.TextInput(attrs={"autocomplete": "username", "autofocus": True})
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"})
    )


class TransitionForm(forms.Form):
    to_state = forms.CharField()
    expected_revision = forms.IntegerField(min_value=1)
    note = forms.CharField(required=False, widget=forms.TextInput())


class ActionSubmitForm(forms.Form):
    decision_type = forms.ChoiceField(
        choices=[
            ("approve", "Approve / transition"),
            ("reject", "Reject"),
            ("record", "Record only"),
        ]
    )
    to_state = forms.CharField(required=False)
    expected_action_revision = forms.IntegerField(min_value=1)
    expected_task_revision = forms.IntegerField(min_value=1)
    comments = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))


class TemplateMetaForm(forms.Form):
    name = forms.CharField(max_length=255)
    description = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))


class FlowMetaForm(forms.Form):
    name = forms.CharField(max_length=255)
    description = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))
    initial_state = forms.CharField(max_length=128, required=False)


class LinkForm(forms.Form):
    template_id = forms.UUIDField()
    flow_id = forms.UUIDField()


class EventIngestForm(forms.Form):
    task_id = forms.UUIDField()
    event_type = forms.CharField(max_length=128)
    idempotency_key = forms.CharField(max_length=255)


# Re-export for templates
__all__ = [
    "LoginForm",
    "TransitionForm",
    "ActionSubmitForm",
    "TemplateMetaForm",
    "FlowMetaForm",
    "LinkForm",
    "EventIngestForm",
    "FIELD_TYPE_CHOICES",
    "EXECUTION_MODE_CHOICES",
    "TRANSITION_MODE_CHOICES",
]
