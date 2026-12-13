from __future__ import annotations

import base64
import html
from typing import Any

from pipelines.models import OutputMediaType, UserDefinedFunction


PLACEHOLDER_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360">
  <rect width="100%" height="100%" fill="#e8eef5"/>
  <text x="50%" y="46%" text-anchor="middle" fill="#1a4f8b" font-family="IBM Plex Sans, sans-serif" font-size="22">{title}</text>
  <text x="50%" y="58%" text-anchor="middle" fill="#5b6b7c" font-family="IBM Plex Mono, monospace" font-size="14">{subtitle}</text>
</svg>"""


def parse_output_rows(post, prefix: str = "out") -> list[dict]:
    names = post.getlist(f"{prefix}_name")
    types = post.getlist(f"{prefix}_type")
    descs = post.getlist(f"{prefix}_description")
    placeholders = post.getlist(f"{prefix}_placeholder")
    filenames = post.getlist(f"{prefix}_filename")
    mimes = post.getlist(f"{prefix}_mime")
    rows = []
    valid_types = {c.value for c in OutputMediaType}
    for i, name in enumerate(names):
        name = (name or "").strip()
        if not name:
            continue
        media_type = types[i] if i < len(types) else OutputMediaType.STRING
        if media_type not in valid_types:
            media_type = OutputMediaType.STRING
        rows.append(
            {
                "name": name,
                "media_type": media_type,
                "description": (descs[i] if i < len(descs) else "") or "",
                "placeholder": (placeholders[i] if i < len(placeholders) else "") or "",
                "filename": (filenames[i] if i < len(filenames) else "") or "",
                "mime_type": (mimes[i] if i < len(mimes) else "") or "",
            }
        )
    return rows


def materialize_output(spec: dict, *, udf_ref: str = "") -> Any:
    media = spec.get("media_type") or OutputMediaType.STRING
    name = spec.get("name") or "output"
    custom = (spec.get("placeholder") or "").strip()
    title = html.escape(name)
    subtitle = html.escape(udf_ref or "udf")

    if media == OutputMediaType.IMAGE:
        if custom.startswith("data:image") or custom.startswith("http"):
            return {
                "media_type": media,
                "url": custom,
                "alt": name,
                "description": spec.get("description", ""),
            }
        svg = custom or PLACEHOLDER_SVG.format(title=title, subtitle=subtitle)
        encoded = base64.b64encode(svg.encode("utf-8")).decode("ascii")
        return {
            "media_type": media,
            "url": f"data:image/svg+xml;base64,{encoded}",
            "alt": name,
            "description": spec.get("description", ""),
            "format": "svg",
        }

    if media == OutputMediaType.HTML:
        body = custom or (
            f"<section style='font-family:IBM Plex Sans,sans-serif;padding:1rem;"
            f"border:1px solid #c9d3df;background:#f3f6f9'>"
            f"<h2 style='margin:0 0 .5rem;color:#0f1c2e'>{title}</h2>"
            f"<p style='color:#5b6b7c;margin:0'>Placeholder HTML from "
            f"<code>{subtitle}</code></p></section>"
        )
        return {
            "media_type": media,
            "html": body,
            "description": spec.get("description", ""),
        }

    if media == OutputMediaType.FILE:
        filename = spec.get("filename") or f"{name}.txt"
        mime = spec.get("mime_type") or "text/plain"
        content = custom or f"Placeholder file for {name} from {udf_ref}\n"
        encoded = base64.b64encode(content.encode("utf-8")).decode("ascii")
        return {
            "media_type": media,
            "filename": filename,
            "mime_type": mime,
            "content_base64": encoded,
            "size_bytes": len(content.encode("utf-8")),
            "description": spec.get("description", ""),
        }

    if media == OutputMediaType.BOOLEAN:
        if custom.lower() in {"true", "1", "yes"}:
            return True
        if custom.lower() in {"false", "0", "no"}:
            return False
        return True

    if media == OutputMediaType.NUMBER:
        try:
            return float(custom) if custom else 0.9
        except ValueError:
            return 0.0

    if media == OutputMediaType.JSON:
        import json

        if custom:
            try:
                return json.loads(custom)
            except json.JSONDecodeError:
                return {"raw": custom}
        return {"status": "ok", "udf": udf_ref}

    return custom or f"placeholder:{name}"


def build_udf_outputs(
    udf: UserDefinedFunction | None, udf_ref: str, stub: dict | None = None
) -> dict:
    stub = stub or {}
    if stub.get("outputs") is not None:
        return stub["outputs"]

    outputs: dict[str, Any] = {}
    specs = list((udf.outputs if udf else None) or [])
    for spec in specs:
        name = spec.get("name")
        if not name or name in outputs:
            continue
        outputs[name] = materialize_output(spec, udf_ref=udf_ref)

    if "status" not in outputs:
        outputs["status"] = "ok"
    if "documents_valid" not in outputs and stub.get("documents_valid") is not None:
        outputs["documents_valid"] = stub["documents_valid"]
    if "score" not in outputs and stub.get("score") is not None:
        outputs["score"] = stub["score"]
    outputs["_meta"] = {
        "udf_ref": udf_ref,
        "placeholder": True,
        "output_count": len(specs),
    }
    return outputs


def declared_udf_output_names(udf_key: str) -> list[str]:
    if not udf_key:
        return []
    udf = UserDefinedFunction.objects.filter(key=udf_key).first()
    names: list[str] = []
    seen = set()
    for spec in (udf.outputs if udf else []) or []:
        name = spec.get("name")
        if name and name not in seen:
            seen.add(name)
            names.append(name)
    for extra in ("status", "score", "documents_valid"):
        if extra not in seen:
            names.append(extra)
    return names
