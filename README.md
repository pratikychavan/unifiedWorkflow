# Nimbus Governance Engine (MVP)

Configurable, state-driven task governance on **Django + DRF + Postgres**, with a **Django + HTMX** operator UI.

## Quick start (PowerShell)

```powershell
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

- UI: http://localhost:8000/ui/  (sign in `admin` / `admin`)
- API: http://localhost:8000/api/
- Health: http://localhost:8000/health/

Docker:

```powershell
docker compose up --build
```

The `web` and `worker` services bind-mount the project at `/app`, so local edits are picked up by Django’s runserver without rebuilding. Recreate after compose changes:

```powershell
docker compose up --build
```

Then in another terminal:

```powershell
docker compose exec web python manage.py seed_demo
```

## UI surfaces

| Area | Path |
|---|---|
| Tasks | `/ui/tasks/` |
| HITL Inbox | `/ui/actions/` |
| Templates | `/ui/templates/` |
| Flows | `/ui/flows/` |
| UDFs | `/ui/udfs/` |
| Template–Flow links | `/ui/links/` |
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
| POST | `/api/template-flow-links/` | Associate template ↔ flow |
| POST | `/api/tasks/` | Create task instance |
| PATCH | `/api/tasks/{id}/` | Update task data |
| POST | `/api/tasks/{id}/transitions/` | Manual transition (`expected_revision`) |
| POST | `/api/executions/trigger/` | Manual pipeline run |
| POST | `/api/executions/retry/` | Retry failed run |
| GET/POST | `/api/actions/`, `.../submit/` | HITL actions |
| POST | `/api/events/` | Event webhook (`X-Event-Token`) |

Default event token: `dev-event-token` (env `EVENT_WEBHOOK_TOKEN`).

## Docs

- Functional spec: [instructions/inital.md](instructions/inital.md)
- Locked Section 20 decisions: [instructions/locked-decisions.md](instructions/locked-decisions.md)
