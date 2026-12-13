"""Load inputs / registry data from the platform into the UDF runtime."""

from __future__ import annotations

import json
import sys
from typing import Any

from warpdrive.context import get_context, read_json_file


def load_inputs(*, allow_empty: bool = True) -> dict[str, Any]:
    """
    Resolve job/IDE inputs in order:

    1. WARPDRIVE_INPUTS_PATH / `.causality/inputs.json` if present
    2. JSON on stdin (job mode — platform pipes the input snapshot)
    3. Empty dict (IDE / local) unless allow_empty is False
    """
    ctx = get_context()
    file_data = read_json_file(ctx.inputs_path)
    if isinstance(file_data, dict):
        return file_data

    if not sys.stdin.isatty():
        raw = sys.stdin.read()
        if raw.strip():
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise TypeError("stdin inputs must be a JSON object")
            return data

    if ctx.mode != "job" and ctx.token:
        try:
            from warpdrive.client import client

            remote = client().get_inputs()
            if isinstance(remote, dict) and remote:
                return remote
        except Exception:  # noqa: BLE001
            pass

    if allow_empty:
        return {}
    raise FileNotFoundError(
        f"No inputs found (looked at {ctx.inputs_path} and stdin)"
    )


def load_data_asset(key: str) -> dict[str, Any]:
    """Fetch a Data Registry asset descriptor from Causality."""
    from warpdrive.client import client

    return client().get_data_asset(key)


def load_model_asset(key: str) -> dict[str, Any]:
    """Fetch a Model Registry asset descriptor from Causality."""
    from warpdrive.client import client

    return client().get_model_asset(key)
