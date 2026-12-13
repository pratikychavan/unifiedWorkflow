"""File artifacts that accompany save_outputs."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import BinaryIO

from warpdrive.context import ensure_causality_dir, get_context


def save_artifact(
    name: str,
    source: str | Path | bytes | BinaryIO,
    *,
    media_type: str = "application/octet-stream",
) -> Path:
    """
    Copy/write a file under `.causality/artifacts/<name>`.

    Returns the absolute path written. Call `save_outputs` separately to
    reference the artifact in the result payload (e.g. outputs["report"] = path).
    """
    ctx = get_context()
    ensure_causality_dir(ctx)
    safe = Path(name).name
    dest = ctx.artifacts_dir / safe

    if isinstance(source, (bytes, bytearray)):
        dest.write_bytes(source)
    elif hasattr(source, "read"):
        dest.write_bytes(source.read())  # type: ignore[union-attr]
    else:
        src = Path(source)
        if not src.is_file():
            raise FileNotFoundError(src)
        shutil.copy2(src, dest)

    meta = ctx.artifacts_dir / f"{safe}.meta.json"
    meta.write_text(
        f'{{"name": "{safe}", "media_type": "{media_type}", "path": "{dest.as_posix()}"}}\n',
        encoding="utf-8",
    )
    return dest.resolve()
