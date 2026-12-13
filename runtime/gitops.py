"""Causality-owned bare git repos — source of truth for UDF packages."""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
from pathlib import Path

from django.conf import settings

from runtime.models import UdfPackage
from tenancy.context import get_current_tenant

logger = logging.getLogger(__name__)

def _run(cmd: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )


def tenant_slug_or_default() -> str:
    tenant = get_current_tenant()
    return tenant.slug if tenant else "default"


def git_repos_root() -> Path:
    root = Path(getattr(settings, "GIT_REPOS_ROOT", settings.MEDIA_ROOT / "git"))
    root.mkdir(parents=True, exist_ok=True)
    return root


def bare_repo_path(tenant_slug: str, package_key: str) -> Path:
    if not re.match(r"^[a-z0-9-]+$", tenant_slug):
        raise ValueError(f"Invalid tenant slug: {tenant_slug}")
    if not re.match(r"^[a-z0-9_-]+$", package_key):
        raise ValueError(f"Invalid package key: {package_key}")
    return git_repos_root() / tenant_slug / f"{package_key}.git"


def workspace_path(tenant_slug: str, package_key: str) -> Path:
    root = Path(
        getattr(
            settings,
            "CODE_SERVER_WORKSPACES_ROOT",
            settings.MEDIA_ROOT / "workspaces",
        )
    )
    path = root / tenant_slug / package_key
    path.mkdir(parents=True, exist_ok=True)
    return path


def ensure_workspace_writable(
    path: Path, *, uid: int = 1000, gid: int = 1000
) -> None:
    """
    Make a workspace writable by code-server (uid 1000).

    Git clones from the web container often leave root-owned files; coder cannot save.
    Prefer chown; fall back to chmod a+rwX when chown is unavailable/noop.
    """
    path = Path(path)
    if not path.exists():
        return
    entries = [path, *path.rglob("*")]
    if hasattr(os, "chown"):
        try:
            for p in entries:
                os.chown(p, uid, gid)
            return
        except (OSError, PermissionError) as exc:
            logger.info("chown %s failed (%s); falling back to chmod", path, exc)
    for p in entries:
        try:
            mode = p.stat().st_mode
            p.chmod((mode | 0o777) if p.is_dir() else (mode | 0o666))
        except OSError:
            continue


def file_remote_url(bare: Path) -> str:
    """Local file:// remote for clones on the same volume."""
    return bare.resolve().as_uri()


def _entrypoint_at_head(bare: Path, entry: str) -> str | None:
    """Return entrypoint contents at bare HEAD, or None if missing."""
    try:
        return _run(
            ["git", "--git-dir", str(bare), "show", f"HEAD:{entry}"]
        ).stdout
    except subprocess.CalledProcessError:
        return None


def ensure_package_repo(
    package: UdfPackage,
    *,
    tenant_slug: str | None = None,
    force_sync: bool = False,
) -> str:
    """
    Create bare repo and keep HEAD entrypoint aligned with package.source_code.

    Returns remote URL. Re-seeds / commits when the repo is empty or the stored
    source_code differs from what's on main (so seed updates are not stuck on
    stale stub checkouts).
    """
    if not getattr(settings, "GITSERVER_ENABLED", True):
        return package.git_url or ""

    tenant_slug = tenant_slug or tenant_slug_or_default()
    bare = bare_repo_path(tenant_slug, package.key)
    bare.parent.mkdir(parents=True, exist_ok=True)
    entry = package.entrypoint or "main.py"
    desired = package.source_code or ""

    if not (bare / "HEAD").exists():
        _run(["git", "init", "--bare", str(bare)])
        _run(["git", "symbolic-ref", "HEAD", "refs/heads/main"], cwd=bare)

    remote = file_remote_url(bare)
    empty = True
    try:
        _run(["git", "--git-dir", str(bare), "rev-parse", "HEAD"])
        empty = False
    except subprocess.CalledProcessError:
        empty = True

    head_src = None if empty else _entrypoint_at_head(bare, entry)
    needs_push = empty or force_sync or (head_src is None) or (head_src != desired)

    if needs_push:
        staging = bare.parent / f".seed_{package.key}"
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir(parents=True)
        try:
            if empty:
                _run(["git", "init", "-b", "main"], cwd=staging)
                _run(["git", "remote", "add", "origin", remote], cwd=staging)
            else:
                _run(["git", "clone", remote, str(staging)])
            _run(["git", "config", "user.email", "causality@local"], cwd=staging)
            _run(["git", "config", "user.name", "Causality"], cwd=staging)
            (staging / entry).write_text(desired, encoding="utf-8")
            readme = staging / "README.md"
            if not readme.exists():
                readme.write_text(
                    f"# {package.name}\n\nUDF package `{package.key}`\n",
                    encoding="utf-8",
                )
            _run(["git", "add", "-A"], cwd=staging)
            status = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=str(staging),
                capture_output=True,
                text=True,
                check=True,
            )
            if status.stdout.strip():
                msg = "Initial UDF package" if empty else "Sync UDF source from Causality"
                _run(["git", "commit", "-m", msg], cwd=staging)
                _run(["git", "push", "-u", "origin", "HEAD:main"], cwd=staging)
        finally:
            shutil.rmtree(staging, ignore_errors=True)

        # IDE / durable workspace should pick up the new commit next clone/update.
        ws = workspace_path(tenant_slug, package.key)
        git_dir = ws / ".git"
        if git_dir.exists():
            try:
                subprocess.run(
                    ["git", "config", "--global", "--add", "safe.directory", str(ws)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                _run(["git", "fetch", "origin"], cwd=ws)
                _run(["git", "reset", "--hard", "origin/main"], cwd=ws)
                ensure_workspace_writable(ws)
            except subprocess.CalledProcessError as exc:
                logger.warning("workspace reset after sync failed: %s", exc.stderr)

    package.git_url = remote
    package.git_ref = package.git_ref or "main"
    package.source_kind = UdfPackage.SourceKind.GIT
    package.save(update_fields=["git_url", "git_ref", "source_kind", "updated_at"])
    return remote


def clone_or_update_workspace(
    package: UdfPackage, *, tenant_slug: str | None = None
) -> Path:
    tenant_slug = tenant_slug or tenant_slug_or_default()
    if not package.git_url:
        ensure_package_repo(package, tenant_slug=tenant_slug)
        package.refresh_from_db()

    dest = workspace_path(tenant_slug, package.key)
    git_dir = dest / ".git"
    ref = (package.git_ref or "main").strip()

    if git_dir.exists():
        try:
            _run(["git", "fetch", "origin"], cwd=dest)
            _run(["git", "checkout", ref], cwd=dest)
            _run(["git", "reset", "--hard", f"origin/{ref}"], cwd=dest)
        except subprocess.CalledProcessError as exc:
            logger.warning("workspace update failed, recloning: %s", exc.stderr)
            shutil.rmtree(dest)
            dest.mkdir(parents=True)
            _run(
                [
                    "git",
                    "clone",
                    "--branch",
                    ref,
                    package.git_url,
                    str(dest),
                ]
            )
    else:
        if any(dest.iterdir()):
            shutil.rmtree(dest)
            dest.mkdir(parents=True)
        _run(
            ["git", "clone", "--branch", ref, package.git_url, str(dest)]
        )
        _run(["git", "config", "user.email", "causality@local"], cwd=dest)
        _run(["git", "config", "user.name", "Causality"], cwd=dest)

    ensure_workspace_writable(dest)
    return dest


def publish_workspace(
    package: UdfPackage,
    *,
    tenant_slug: str | None = None,
    message: str = "Publish from Causality IDE",
) -> str:
    """Commit + push workspace; refresh source_code cache from entrypoint. Returns sha."""
    tenant_slug = tenant_slug or tenant_slug_or_default()
    dest = clone_or_update_workspace(package, tenant_slug=tenant_slug)
    _run(["git", "add", "-A"], cwd=dest)
    # Commit only if there are changes
    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=str(dest),
        capture_output=True,
        text=True,
        check=True,
    )
    if status.stdout.strip():
        _run(["git", "commit", "-m", message], cwd=dest)
        _run(["git", "push", "origin", "HEAD"], cwd=dest)

    sha = _run(["git", "rev-parse", "HEAD"], cwd=dest).stdout.strip()
    entry = dest / (package.entrypoint or "main.py")
    if entry.exists():
        package.source_code = entry.read_text(encoding="utf-8")
        package.save(update_fields=["source_code", "updated_at"])
    return sha


def head_sha(package: UdfPackage) -> str:
    if not package.git_url:
        return ""
    try:
        # git_url is file://… — use bare path if local
        bare = Path(package.git_url.replace("file:///", "").replace("file://", ""))
        # Windows file:///C:/...
        if package.git_url.startswith("file:///"):
            bare = Path(package.git_url[8:])
        elif package.git_url.startswith("file://"):
            bare = Path(package.git_url[7:])
        if not bare.exists():
            bare = bare_repo_path(tenant_slug_or_default(), package.key)
        return _run(
            ["git", "--git-dir", str(bare), "rev-parse", "HEAD"]
        ).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


def materialize_for_job(
    package: UdfPackage, job_dir: Path, *, tenant_slug: str | None = None
) -> Path:
    """Populate job_dir from git (preferred) or inline source."""
    job_dir.mkdir(parents=True, exist_ok=True)
    tenant_slug = tenant_slug or tenant_slug_or_default()

    if (
        getattr(settings, "GITSERVER_ENABLED", True)
        and package.source_kind == UdfPackage.SourceKind.GIT
        and package.git_url
    ):
        ref = (package.git_ref or "main").strip()
        # Clone into job_dir directly
        for child in job_dir.iterdir():
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
        _run(
            [
                "git",
                "clone",
                "--depth",
                "1",
                "--branch",
                ref,
                package.git_url,
                str(job_dir),
            ]
        )
        return job_dir

    # Prefer durable workspace if present
    ws = workspace_path(tenant_slug, package.key)
    entry = ws / (package.entrypoint or "main.py")
    if entry.exists():
        shutil.copytree(ws, job_dir, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git"))
        return job_dir

    # Inline fallback
    (job_dir / (package.entrypoint or "main.py")).write_text(
        package.source_code or "", encoding="utf-8"
    )
    return job_dir
