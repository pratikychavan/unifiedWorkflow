"""Django settings for the Causality Governance Engine."""

import copy
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "django-insecure-dev-only")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get(
    "DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,.localhost,.causality.local"
).split(",")
# Required for POST via edge (Origin: http://demo.localhost:8000).
CSRF_TRUSTED_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "DJANGO_CSRF_TRUSTED_ORIGINS",
        "http://localhost:8000,http://127.0.0.1:8000,"
        "http://demo.localhost:8000,http://*.localhost:8000",
    ).split(",")
    if o.strip()
]

# Multi-tenant DB-per-tenant. Unit tests always run single-DB unless
# MULTI_TENANT_TEST=1 (avoids leftover MULTI_TENANT=1 env breaking CI).
_running_tests = "test" in sys.argv or os.environ.get("DJANGO_TEST", "") == "1"
if _running_tests:
    MULTI_TENANT = os.environ.get("MULTI_TENANT_TEST", "0") == "1"
else:
    MULTI_TENANT = os.environ.get("MULTI_TENANT", "1") == "1"

# --- App split: shared registry vs per-tenant domain data ---
SHARED_APPS = [
    "tenancy",
]

TENANT_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "common",
    "config",
    "tasks",
    "executions",
    "decisions",
    "hitl",
    "events",
    "integrations",
    "pipelines",
    "registries",
    "runtime",
    "ui",
]

INSTALLED_APPS = list(dict.fromkeys([*SHARED_APPS, *TENANT_APPS]))

SHARED_APPS_LABELS = {"tenancy"}

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    *(
        ["tenancy.middleware.TenantMiddleware"]
        if MULTI_TENANT
        else []
    ),
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "governance_engine.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "ui.context_processors.rbac",
            ],
        },
    },
]

WSGI_APPLICATION = "governance_engine.wsgi.application"

POSTGRES_HOST = os.environ.get("POSTGRES_HOST")
if POSTGRES_HOST:
    _base_db = {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("POSTGRES_DB", "governance_shared"),
        "USER": os.environ.get("POSTGRES_USER", "governance"),
        "PASSWORD": os.environ.get("POSTGRES_PASSWORD", "governance"),
        "HOST": POSTGRES_HOST,
        "PORT": os.environ.get("POSTGRES_PORT", "5432"),
    }
else:
    _base_db = {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": str(BASE_DIR / "db_shared.sqlite3"),
    }

if MULTI_TENANT:
    DATABASES = {
        "shared": copy.deepcopy(_base_db),
        # Django requires `default`; mirrors shared. Tenant apps never migrate here.
        "default": copy.deepcopy(_base_db),
    }
    DATABASE_ROUTERS = ["tenancy.router.TenantDatabaseRouter"]
else:
    # Single-DB mode (unit tests / local without tenancy)
    DATABASES = {"default": copy.deepcopy(_base_db)}
    DATABASE_ROUTERS = []

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "/ui/login/"
LOGIN_REDIRECT_URL = "/ui/tasks/mine/"
LOGOUT_REDIRECT_URL = "/ui/login/"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.BasicAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    "EXCEPTION_HANDLER": "common.exceptions.custom_exception_handler",
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "console": {"class": "logging.StreamHandler"},
    },
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
}

# Execution: prefer greenfield runtime enqueue (stub only for tests)
if _running_tests:
    PIPELINE_CLIENT = os.environ.get(
        "PIPELINE_CLIENT", "integrations.pipeline.StubPipelineClient"
    )
    USE_RUNTIME_QUEUE = False
else:
    PIPELINE_CLIENT = os.environ.get(
        "PIPELINE_CLIENT", "runtime.client.RuntimePipelineClient"
    )
    USE_RUNTIME_QUEUE = os.environ.get("USE_RUNTIME_QUEUE", "1") == "1"
EVENT_WEBHOOK_TOKEN = os.environ.get("EVENT_WEBHOOK_TOKEN", "dev-event-token")
RUNTIME_JOB_TIMEOUT_SEC = int(os.environ.get("RUNTIME_JOB_TIMEOUT_SEC", "60"))
RUNTIME_BACKEND = os.environ.get(
    "RUNTIME_BACKEND", "runtime.backends.local.LocalSubprocessBackend"
)

# --- Internal git (bare repos) + per-UDF code-server ---
if _running_tests:
    GITSERVER_ENABLED = os.environ.get("GITSERVER_ENABLED", "0") == "1"
    CODE_SERVER_ENABLED = False
else:
    GITSERVER_ENABLED = os.environ.get("GITSERVER_ENABLED", "1") == "1"
    CODE_SERVER_ENABLED = os.environ.get("CODE_SERVER_ENABLED", "1") == "1"
GIT_REPOS_ROOT = Path(os.environ.get("GIT_REPOS_ROOT", str(MEDIA_ROOT / "git")))
CODE_SERVER_IMAGE = os.environ.get(
    "CODE_SERVER_IMAGE", "causality-code-server:4.96.4-py"
)
CODE_SERVER_DOCKER_NETWORK = os.environ.get(
    "CODE_SERVER_DOCKER_NETWORK", "unifiedworkflow_default"
)
CODE_SERVER_MAX_SESSIONS = int(os.environ.get("CODE_SERVER_MAX_SESSIONS", "20"))
CODE_SERVER_IDLE_MINUTES = int(os.environ.get("CODE_SERVER_IDLE_MINUTES", "60"))
CODE_SERVER_WORKSPACES_ROOT = Path(
    os.environ.get("CODE_SERVER_WORKSPACES_ROOT", str(MEDIA_ROOT / "workspaces"))
)
# Host paths for Docker bind mounts when Causality runs inside Compose
CODE_SERVER_WORKSPACES_HOST_PATH = os.environ.get(
    "CODE_SERVER_WORKSPACES_HOST_PATH", ""
)
GIT_REPOS_HOST_PATH = os.environ.get("GIT_REPOS_HOST_PATH", "")
CODE_SERVER_PUBLIC_HOST = os.environ.get(
    "CODE_SERVER_PUBLIC_HOST", "http://localhost:8000"
)
NIMBUS_PUBLIC_PORT = int(os.environ.get("NIMBUS_PUBLIC_PORT", "8000"))
# JupyterHub-style configurable-http-proxy (host routing)
CHP_API_URL = os.environ.get("CHP_API_URL", "http://ide-proxy:8001")
CHP_API_TOKEN = os.environ.get("CHP_API_TOKEN", "causality-chp-token")
# "none" = no login (best for iframe); "password" uses CODE_SERVER_DEFAULT_PASSWORD
CODE_SERVER_AUTH = os.environ.get("CODE_SERVER_AUTH", "none")
CODE_SERVER_DEFAULT_PASSWORD = os.environ.get(
    "CODE_SERVER_DEFAULT_PASSWORD", "causality"
)
# Mountable UDF SDK (code-server + runtime PYTHONPATH)
WARPDRIVE_TOKEN = os.environ.get("WARPDRIVE_TOKEN", "causality-warpdrive-dev")
WARPDRIVE_ROOT = Path(
    os.environ.get("WARPDRIVE_ROOT", str(BASE_DIR / "warpdrive"))
)
# Host path for Docker bind into code-server (Compose: ${PWD}/warpdrive)
WARPDRIVE_HOST_PATH = os.environ.get("WARPDRIVE_HOST_PATH", "")
NIMBUS_API_URL = os.environ.get("NIMBUS_API_URL", "http://web:8000")
