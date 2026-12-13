"""Dropdown + optional free-text pickers for registry / UDF keys."""

from __future__ import annotations

from django import forms
from django.utils.html import format_html
from django.utils.safestring import mark_safe


KEY_FIELD_TYPES = frozenset({"data_key", "model_key", "udf_key"})

# Legacy / common template field names → key picker kind
_NAME_HINTS = {
    "dataset_key": "data_key",
    "data_registry_key": "data_key",
    "data_asset_key": "data_key",
    "model_registry_key": "model_key",
    "model_key": "model_key",
    "udf_key": "udf_key",
    "pipeline_key": "udf_key",
    "pipeline": "udf_key",
}


def resolve_key_kind(field: dict) -> str | None:
    """Return data_key|model_key|udf_key when this field should use a key picker."""
    ftype = (field.get("type") or "string").strip()
    if ftype in KEY_FIELD_TYPES:
        return ftype
    name = (field.get("name") or "").strip()
    if name in _NAME_HINTS:
        return _NAME_HINTS[name]
    if name.endswith("_dataset_key") or name.endswith("_data_key"):
        return "data_key"
    if name.endswith("_model_key") or name.endswith("_registry_key"):
        return "model_key"
    if name.endswith("_udf") or name.endswith("_udf_key"):
        return "udf_key"
    return None


def load_key_catalogs() -> dict[str, list[tuple[str, str]]]:
    """Return {data_key|model_key|udf_key: [(key, label), ...]} for the current tenant."""
    catalogs: dict[str, list[tuple[str, str]]] = {
        "data_key": [],
        "model_key": [],
        "udf_key": [],
    }
    try:
        from registries.models import DataAsset, ModelAsset

        catalogs["data_key"] = [
            (a.key, f"{a.key} — {a.name}" if a.name and a.name != a.key else a.key)
            for a in DataAsset.objects.order_by("key").only("key", "name")
        ]
        catalogs["model_key"] = [
            (a.key, f"{a.key} — {a.name}" if a.name and a.name != a.key else a.key)
            for a in ModelAsset.objects.order_by("key").only("key", "name")
        ]
    except Exception:  # noqa: BLE001
        pass
    try:
        from runtime.models import UdfPackage

        catalogs["udf_key"] = [
            (u.key, f"{u.name} ({u.key})" if u.name else u.key)
            for u in UdfPackage.objects.order_by("key").only("key", "name")
        ]
    except Exception:  # noqa: BLE001
        pass
    return catalogs


class KeyPickerWidget(forms.TextInput):
    """Select from known keys, with a toggle to type a custom key."""

    def __init__(
        self,
        *,
        choices: list[tuple[str, str]] | None = None,
        blank_label: str = "— select —",
        attrs: dict | None = None,
    ):
        self.choices = list(choices or [])
        self.blank_label = blank_label
        base = {"class": "mono key-picker-value"}
        if attrs:
            base.update(attrs)
        super().__init__(attrs=base)

    def render(self, name, value, attrs=None, renderer=None):
        value = "" if value is None else str(value)
        known = {k for k, _ in self.choices}
        is_custom = bool(value) and value not in known
        final_attrs = self.build_attrs(self.attrs, attrs)
        final_attrs.pop("type", None)
        input_id = final_attrs.get("id") or f"id_{name}"
        select_id = f"{input_id}_select"
        css = final_attrs.get("class", "mono key-picker-value")

        option_bits = [
            format_html(
                '<option value=""{}>{}</option>',
                mark_safe(" selected" if not value and not is_custom else ""),
                self.blank_label,
            )
        ]
        for key, label in self.choices:
            option_bits.append(
                format_html(
                    '<option value="{}"{}>{}</option>',
                    key,
                    mark_safe(" selected" if value == key and not is_custom else ""),
                    label,
                )
            )

        return format_html(
            '<div class="key-picker" data-mode="{mode}">'
            '<select id="{sid}" class="key-picker-select" aria-label="Choose key"{shidden}>'
            "{options}</select>"
            '<input type="text" name="{name}" id="{iid}" value="{val}" '
            'class="{css}" placeholder="custom key" autocomplete="off"{ihidden}>'
            '<button type="button" class="btn ghost key-picker-toggle">{toggle}</button>'
            "</div>",
            mode="custom" if is_custom else "select",
            sid=select_id,
            shidden=mark_safe(" hidden" if is_custom else ""),
            options=mark_safe("".join(option_bits)),
            name=name,
            iid=input_id,
            val=value,
            css=css,
            ihidden=mark_safe("" if is_custom else " hidden"),
            toggle="Pick from list" if is_custom else "Use custom key",
        )


def key_picker_markup(
    *,
    name: str,
    value: str = "",
    choices: list[tuple[str, str]],
    blank_label: str = "— none —",
    select_attrs: str = "",
    required: bool = False,
) -> str:
    """HTML for non-Django forms (flow editor, binding). Select posts `name` unless custom."""
    value = value or ""
    known = {k for k, _ in choices}
    is_custom = bool(value) and value not in known
    opts = [format_html('<option value="">{}</option>', blank_label)]
    for key, label in choices:
        opts.append(
            format_html(
                '<option value="{}" {}>{}</option>',
                key,
                mark_safe("selected" if value == key and not is_custom else ""),
                label,
            )
        )
    opts.append(
        format_html(
            '<option value="__custom__" {}>Custom key…</option>',
            mark_safe("selected" if is_custom else ""),
        )
    )
    select = format_html(
        '<select name="{}" class="key-picker-select" {} {}>{}</select>',
        name,
        mark_safe("required" if required else ""),
        mark_safe(select_attrs),
        mark_safe("".join(opts)),
    )
    custom = format_html(
        '<input type="text" class="mono key-picker-custom" value="{}" '
        'placeholder="custom key" autocomplete="off" {}>',
        value if is_custom else "",
        mark_safe("" if is_custom else "hidden"),
    )
    return format_html(
        '<div class="key-picker key-picker-named" data-mode="{}">{}{}</div>',
        "custom" if is_custom else "select",
        select,
        custom,
    )
