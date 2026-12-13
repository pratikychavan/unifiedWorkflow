# Causality Governance Engine (MVP)

Configurable, state-driven task governance on **Django + DRF + Postgres**, with a **Django + HTMX** operator UI.

**Multi-tenant:** separate databases per tenant on one Postgres instance (subdomain routing).  
**UDF runtime:** greenfield in-repo workspace runner (`runtime` app) with async jobs — declared outputs are optional.

## Quick start (Docker)

```powershell
docker compose up --build
```

Open **http://demo.localhost:8000/ui/** (sign in `admin` / `admin`).

Compose bootstraps:

1. Migrates the shared registry DB (`governance_shared`)
2. Provisions tenant `demo` → database `tenant_demo`, domain `demo.localhost`
3. Seeds demo data + bare git repos for sample UDFs
4. Runs `web`, outbox `worker`, `runtime_worker`, edge nginx (:8000), configurable-http-proxy (CHP), and `ide_reaper`

Most browsers resolve `*.localhost` to `127.0.0.1` automatically.

### Model Validation showcase

`seed_demo` (also run by Compose on boot) publishes:

1. **Template** `Model Validation Request` — model metadata + registry keys + docs URI  
2. **Flow** `Standard Model Governance` — fully automatic: document check → assessment → sign-off UDFs → Approved (optional one-shot rework on low score)  
3. **UDFs** `document_validation`, `model_assessment`, `rework_assessment` (warpdrive + HTML evidence)  
4. **Registries** data + model assets used by those UDFs  
5. **Sample task** `Showcase: Risk Score Model validation` (auto-runs through UDFs to **Approved**)

Log in as `developer` / `developer` or `validator` / `validator` at http://demo.localhost:8000/

### UDF IDE (per-package code-server)

On a UDF detail page: **Start IDE** spawns a per-UDF code-server and registers it with JupyterHub-style **configurable-http-proxy** (host routing). The edge proxy on `:8000` serves both Causality (`demo.localhost`) and IDEs (`ide-<tenant>-<pkg>.localhost`) so the iframe stays same-site. **Expand** opens a full-viewport modal. **Publish to git** commits into `media/git/`. Auth defaults to **none** (no password) for iframe use; set `CODE_SERVER_AUTH=password` and `CODE_SERVER_DEFAULT_PASSWORD` if you want a login.

Build the Python-enabled IDE image once (or after Dockerfile changes):

```powershell
docker compose --profile build-ide build ide-base
```

Then **Stop → Start IDE** on a UDF so new sessions use `causality-code-server:4.96.4-py` (Python 3 + Python extension).

### warpdrive (UDF SDK)

The `warpdrive/` package is bind-mounted into each IDE at `/opt/causality/warpdrive` (`PYTHONPATH` set) and injected into runtime jobs. Use it to talk to Causality, load inputs/registry data, and `save_outputs`:

```python
from warpdrive import load_inputs, save_outputs, client

inputs = load_inputs()
save_outputs({"status": "ok", "score": 0.91})
print(client().health())
```

## Local (single-DB / tests)

Unit tests and simple local runs use `MULTI_TENANT=0` (default when running `manage.py test`):

```powershell
$env:MULTI_TENANT="0"
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

## Provision another tenant

```powershell
docker compose exec web python manage.py provision_tenant --slug acme --domain acme.localhost --seed
```

Then open http://acme.localhost:8000/ui/

## UI surfaces

| Area | Path |
|---|---|
| Tasks | `/ui/tasks/` |
| HITL Inbox | `/ui/actions/` |
| Templates | `/ui/templates/` |
| Flows | `/ui/flows/` |
| UDF packages | `/ui/udfs/` |
| Registries | `/ui/registries/` |
| Event console | `/ui/events/` |

## Tests

```powershell
python manage.py test
```

## Key APIs

| Method | Path | Purpose |
|---|---|---|
| CRUD | `/api/templates/` | Task template drafts |
| POST | `/api/templates/{id}/publish/` | Publish immutable version |
| CRUD | `/api/flows/` | Governance flow drafts |
| POST | `/api/flows/{id}/publish/` | Publish immutable version |
| POST | `/api/tasks/` | Create task instance |
| POST | `/api/tasks/{id}/transitions/` | Manual transition (`expected_revision`) |
| POST | `/api/executions/trigger/` | Manual UDF run |
| POST | `/api/executions/retry/` | Retry failed run |
| GET/POST | `/api/actions/`, `.../submit/` | HITL actions |
| POST | `/api/events/` | Event webhook (`X-Event-Token`) |

Default event token: `dev-event-token` (env `EVENT_WEBHOOK_TOKEN`).

## Docs

- Functional spec: [instructions/inital.md](instructions/inital.md)
- Locked Section 20 decisions: [instructions/locked-decisions.md](instructions/locked-decisions.md)
