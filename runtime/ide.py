"""Spawn one code-server per UDF; routes via configurable-http-proxy (host routing)."""

from __future__ import annotations

import logging
import re
import secrets
import time
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse

from django.conf import settings
from django.utils import timezone

from runtime import chp
from runtime.gitops import (
    clone_or_update_workspace,
    ensure_package_repo,
    ensure_workspace_writable,
    tenant_slug_or_default,
    workspace_path,
)
from runtime.models import IdeSession, UdfPackage
from tenancy.db import tenant_atomic

logger = logging.getLogger(__name__)


def _docker_client():
    import docker

    return docker.from_env()


def _safe_dns_label(value: str) -> str:
    value = re.sub(r"[^a-z0-9-]", "-", value.lower())
    value = re.sub(r"-+", "-", value).strip("-")
    return value[:40] or "x"


def host_workspace_bind(tenant_slug: str, package_key: str) -> str:
    host_root = getattr(settings, "CODE_SERVER_WORKSPACES_HOST_PATH", "") or ""
    if host_root:
        return str(Path(host_root) / tenant_slug / package_key)
    return str(workspace_path(tenant_slug, package_key).resolve())


def ide_hostname(tenant_slug: str, package_key: str) -> str:
    """Host label registered with CHP, e.g. ide-demo-model-assessment.localhost"""
    label = f"{_safe_dns_label(tenant_slug)}-{_safe_dns_label(package_key)}"
    return f"ide-{label}.localhost"


def public_ide_url(hostname: str, *, public_base: str | None = None) -> str:
    """
    Browser URL for the IDE iframe.

    Same public port as Causality (edge nginx), different Host → CHP → code-server.
    Example: http://ide-demo-pkg.localhost:8000/
    """
    base = (public_base or getattr(settings, "CODE_SERVER_PUBLIC_HOST", "") or "").strip()
    if not base:
        base = "http://localhost:8000"
    if "://" not in base:
        base = f"http://{base}"
    parsed = urlparse(base)
    port = parsed.port or int(getattr(settings, "NIMBUS_PUBLIC_PORT", 8000))
    scheme = parsed.scheme or "http"
    return f"{scheme}://{hostname}:{port}/"


def _active_count() -> int:
    return IdeSession.objects.filter(
        status__in=[IdeSession.Status.PENDING, IdeSession.Status.RUNNING]
    ).count()


def _remove_container(client, name: str) -> None:
    try:
        client.containers.get(name).remove(force=True)
    except Exception:  # noqa: BLE001
        pass


def _container_running(client, name: str) -> bool:
    try:
        be = client.containers.get(name)
        be.reload()
        return be.status == "running"
    except Exception:  # noqa: BLE001
        return False


def _http_ready_inside(client, backend_name: str) -> bool:
    """True only when code-server accepts HTTP (not merely an open TCP port)."""
    try:
        be = client.containers.get(backend_name)
        be.reload()
        if be.status != "running":
            return False
        code, _ = be.exec_run(
            [
                "bash",
                "-lc",
                "curl -sf -o /dev/null -m 2 http://127.0.0.1:8080/ "
                "|| wget -q -O /dev/null -T 2 http://127.0.0.1:8080/",
            ]
        )
        return code == 0
    except Exception:  # noqa: BLE001
        return False


def _wait_backend_listening(client, backend_name: str, *, attempts: int = 90) -> None:
    for _ in range(attempts):
        if _http_ready_inside(client, backend_name):
            # Brief settle so the first proxied request does not race bind().
            time.sleep(0.4)
            if _http_ready_inside(client, backend_name):
                return
        time.sleep(0.5)
    raise RuntimeError(f"code-server backend {backend_name} did not become ready")


def _ensure_chp_route(hostname: str, backend_name: str) -> None:
    chp.add_host_route(hostname, f"http://{backend_name}:8080")


def _wait_for_running_session(
    *,
    tenant_slug: str,
    package_key: str,
    public_base: str | None,
    hostname: str,
    timeout_sec: float = 90.0,
) -> IdeSession | None:
    """Another request is already spawning; wait for RUNNING instead of double-start."""
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        session = (
            IdeSession.objects.filter(
                tenant_slug=tenant_slug,
                package_key=package_key,
                status=IdeSession.Status.RUNNING,
            )
            .order_by("-updated_at")
            .first()
        )
        if session and session.public_url:
            session.public_url = public_ide_url(hostname, public_base=public_base)
            session.host_label = hostname
            session.last_active_at = timezone.now()
            session.save(
                update_fields=["public_url", "host_label", "last_active_at", "updated_at"]
            )
            if session.container_name:
                try:
                    _ensure_chp_route(hostname, session.container_name)
                except Exception:  # noqa: BLE001
                    pass
            return session
        failed = (
            IdeSession.objects.filter(
                tenant_slug=tenant_slug,
                package_key=package_key,
                status=IdeSession.Status.ERROR,
            )
            .order_by("-updated_at")
            .first()
        )
        if failed and failed.updated_at and failed.updated_at >= timezone.now() - timedelta(
            seconds=timeout_sec
        ):
            raise RuntimeError(failed.error or "IDE start failed")
        time.sleep(0.75)
    return None


def start_ide_session(
    package: UdfPackage,
    *,
    tenant_slug: str | None = None,
    public_base: str | None = None,
) -> IdeSession:
    if not getattr(settings, "CODE_SERVER_ENABLED", True):
        raise RuntimeError("CODE_SERVER_ENABLED is off")

    tenant_slug = tenant_slug or tenant_slug_or_default()
    hostname = ide_hostname(tenant_slug, package.key)
    label = f"{_safe_dns_label(tenant_slug)}-{_safe_dns_label(package.key)}"
    backend_name = f"causality-ide-{label}"
    client = _docker_client()

    with tenant_atomic():
        existing = (
            IdeSession.objects.select_for_update()
            .filter(
                tenant_slug=tenant_slug,
                package_key=package.key,
                status__in=[IdeSession.Status.PENDING, IdeSession.Status.RUNNING],
            )
            .first()
        )
        if (
            existing
            and existing.status == IdeSession.Status.RUNNING
            and existing.public_url
            and existing.container_name
            and _container_running(client, existing.container_name)
            and _http_ready_inside(client, existing.container_name)
        ):
            existing.public_url = public_ide_url(hostname, public_base=public_base)
            existing.host_label = hostname
            existing.last_active_at = timezone.now()
            existing.save(
                update_fields=["public_url", "host_label", "last_active_at", "updated_at"]
            )
            try:
                _ensure_chp_route(hostname, existing.container_name)
            except Exception as exc:  # noqa: BLE001
                logger.warning("CHP re-register failed for %s: %s", hostname, exc)
            return existing

        # Another start is in flight — join it instead of killing its container.
        if (
            existing
            and existing.status == IdeSession.Status.PENDING
            and existing.updated_at
            and existing.updated_at >= timezone.now() - timedelta(minutes=2)
        ):
            join_existing = True
            session_id = existing.id
        else:
            join_existing = False
            max_sessions = int(getattr(settings, "CODE_SERVER_MAX_SESSIONS", 20))
            if _active_count() >= max_sessions and not existing:
                raise RuntimeError(f"IDE session limit reached ({max_sessions})")

            session = existing or IdeSession(
                package=package,
                package_key=package.key,
                tenant_slug=tenant_slug,
            )
            session.status = IdeSession.Status.PENDING
            session.error = ""
            session.last_active_at = timezone.now()
            session.save()
            session_id = session.id

    if join_existing:
        waited = _wait_for_running_session(
            tenant_slug=tenant_slug,
            package_key=package.key,
            public_base=public_base,
            hostname=hostname,
        )
        if waited:
            return waited
        # Stale pending — fall through and take over spawn.

    ensure_package_repo(package, tenant_slug=tenant_slug)
    ws = clone_or_update_workspace(package, tenant_slug=tenant_slug)
    ensure_workspace_writable(ws)

    auth_mode = (getattr(settings, "CODE_SERVER_AUTH", "none") or "none").lower()
    password = (
        getattr(settings, "CODE_SERVER_DEFAULT_PASSWORD", "causality")
        or secrets.token_urlsafe(8)
    )
    bind_src = host_workspace_bind(tenant_slug, package.key)
    network = getattr(settings, "CODE_SERVER_DOCKER_NETWORK", "unifiedworkflow_default")
    image = getattr(
        settings, "CODE_SERVER_IMAGE", "causality-code-server:4.96.4-py"
    )

    _remove_container(client, backend_name)
    _remove_container(client, f"causality-ide-be-{label}")
    # Legacy names from pre-rebrand
    _remove_container(client, f"nimbus-ide-{label}")
    _remove_container(client, f"nimbus-ide-be-{label}")

    try:
        cs_env = {
            "SUDO_PASSWORD": password,
            "WARPDRIVE_MODE": "ide",
            "WARPDRIVE_TENANT": tenant_slug,
            "WARPDRIVE_PACKAGE_KEY": package.key,
            "WARPDRIVE_WORKSPACE": "/home/coder/project",
            "NIMBUS_API_URL": getattr(settings, "NIMBUS_API_URL", "http://web:8000"),
            "WARPDRIVE_TOKEN": getattr(settings, "WARPDRIVE_TOKEN", "causality-warpdrive-dev"),
            "PYTHONPATH": "/opt/causality/warpdrive",
        }
        if auth_mode == "password":
            cs_env["PASSWORD"] = password

        volumes = {bind_src: {"bind": "/home/coder/project", "mode": "rw"}}
        # Host path for Docker Engine bind (Compose sets WARPDRIVE_HOST_PATH=${PWD}/warpdrive)
        wd_host = (getattr(settings, "WARPDRIVE_HOST_PATH", "") or "").strip()
        if not wd_host:
            candidate = Path(
                getattr(settings, "WARPDRIVE_ROOT", Path.cwd() / "warpdrive")
            ).resolve()
            if candidate.is_dir():
                wd_host = str(candidate)
        if wd_host:
            volumes[wd_host] = {"bind": "/opt/causality/warpdrive", "mode": "ro"}

        container = client.containers.run(
            image,
            name=backend_name,
            detach=True,
            environment=cs_env,
            volumes=volumes,
            working_dir="/home/coder/project",
            # Run as root so the image entrypoint can chown the bind-mounted
            # workspace to coder (uid 1000), then drop privileges.
            user="0:0",
            entrypoint=["/bin/bash", "-lc"],
            command=[
                "chown -R coder:coder /home/coder/project 2>/dev/null || "
                "chmod -R a+rwX /home/coder/project; "
                "exec /usr/bin/entrypoint.sh --bind-addr 0.0.0.0:8080 "
                f"--auth {'password' if auth_mode == 'password' else 'none'} "
                "--disable-workspace-trust /home/coder/project",
            ],
            labels={
                "causality.ide": "1",
                "causality.tenant": tenant_slug,
                "causality.package": package.key,
                "causality.ide.host": hostname,
            },
            network=network,
            restart_policy={"Name": "unless-stopped"},
        )
        _wait_backend_listening(client, backend_name)
        _ensure_chp_route(hostname, backend_name)
        url = public_ide_url(hostname, public_base=public_base)
    except Exception as exc:  # noqa: BLE001
        try:
            chp.delete_host_route(hostname)
        except Exception:  # noqa: BLE001
            pass
        _remove_container(client, backend_name)
        with tenant_atomic():
            session = IdeSession.objects.get(pk=session_id)
            session.status = IdeSession.Status.ERROR
            session.error = str(exc)
            session.save(update_fields=["status", "error", "updated_at"])
        raise

    with tenant_atomic():
        session = IdeSession.objects.select_for_update().get(pk=session_id)
        session.container_id = container.id
        session.container_name = backend_name
        session.host_label = hostname
        session.public_url = url
        session.password_hint = (
            password if auth_mode == "password" else "(auth disabled)"
        )
        session.status = IdeSession.Status.RUNNING
        session.last_active_at = timezone.now()
        session.save()

    return session


def stop_ide_session(session: IdeSession) -> IdeSession:
    with tenant_atomic():
        session = IdeSession.objects.select_for_update().get(pk=session.pk)
        session.status = IdeSession.Status.STOPPING
        session.save(update_fields=["status", "updated_at"])
        container_id = session.container_id
        container_name = session.container_name
        hostname = session.host_label or ide_hostname(
            session.tenant_slug, session.package_key
        )

    try:
        chp.delete_host_route(hostname)
    except Exception:  # noqa: BLE001
        pass

    try:
        client = _docker_client()
        if container_id:
            try:
                client.containers.get(container_id).remove(force=True)
            except Exception:  # noqa: BLE001
                pass
        if container_name:
            _remove_container(client, container_name)
        label = (
            f"{_safe_dns_label(session.tenant_slug)}-"
            f"{_safe_dns_label(session.package_key)}"
        )
        _remove_container(client, f"causality-ide-{label}")
        _remove_container(client, f"causality-ide-be-{label}")
        _remove_container(client, f"nimbus-ide-{label}")
        _remove_container(client, f"nimbus-ide-be-{label}")
        error = ""
    except Exception as exc:  # noqa: BLE001
        error = str(exc)

    with tenant_atomic():
        session = IdeSession.objects.select_for_update().get(pk=session.pk)
        session.status = IdeSession.Status.STOPPED
        session.container_id = ""
        session.public_url = ""
        session.error = error
        session.save(
            update_fields=["status", "container_id", "public_url", "error", "updated_at"]
        )
    return session


def get_active_session(
    package: UdfPackage, *, tenant_slug: str | None = None
) -> IdeSession | None:
    tenant_slug = tenant_slug or tenant_slug_or_default()
    return (
        IdeSession.objects.filter(
            tenant_slug=tenant_slug,
            package_key=package.key,
            status=IdeSession.Status.RUNNING,
        )
        .order_by("-created_at")
        .first()
    )


def reap_idle_sessions(*, idle_minutes: int | None = None) -> int:
    idle_minutes = idle_minutes or int(getattr(settings, "CODE_SERVER_IDLE_MINUTES", 60))
    cutoff = timezone.now() - timedelta(minutes=idle_minutes)
    qs = list(
        IdeSession.objects.filter(
            status=IdeSession.Status.RUNNING, last_active_at__lt=cutoff
        )
    )
    n = 0
    for session in qs:
        stop_ide_session(session)
        n += 1
    return n
