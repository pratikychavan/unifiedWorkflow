"""Persist UDF outputs for the runtime worker and/or IDE preview."""

from __future__ import annotations

import json
import sys
from typing import Any

from warpdrive.context import ensure_causality_dir, get_context, write_json_file


def save_outputs(outputs: dict[str, Any], *, also_stdout: bool | None = None) -> dict[str, Any]:
    """
    Save outputs for the platform.

    - Always writes `.causality/outputs.json` (IDE preview + debugging).
    - In job mode (or when also_stdout=True), prints a single JSON object to stdout
      so the local runtime backend can capture it.
    - When a WARPDRIVE_TOKEN is set, also POSTs to `/api/warpdrive/outputs/`.
    """
    if not isinstance(outputs, dict):
        raise TypeError("outputs must be a dict")

    ctx = get_context()
    ensure_causality_dir(ctx)
    write_json_file(ctx.outputs_path, outputs)

    if also_stdout is None:
        also_stdout = ctx.mode == "job"
    if also_stdout:
        # Single line JSON object — runtime backend parses stdout
        sys.stdout.write(json.dumps(outputs, default=str))
        sys.stdout.flush()

    # Push preview to the web app from IDE only (jobs use stdout / outputs.json)
    if ctx.mode == "ide" and ctx.token and ctx.api_url:
        try:
            from warpdrive.client import client

            client().post_outputs(outputs)
        except Exception:  # noqa: BLE001
            pass

    return outputs
