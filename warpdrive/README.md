# warpdrive

SDK mounted into Causality code-server and runtime job workspaces.

## Purposes

1. **Talk to the web app** — `warpdrive.client.CausalityClient` (health, package, registries, jobs).
2. **Load platform data** — `load_inputs()`, `load_data_asset()`, job context from env/files.
3. **Save outputs** — `save_outputs(...)` back to the pipeline / IDE preview.

## Quick start (in the IDE)

```python
from warpdrive import load_inputs, save_outputs, client

inputs = load_inputs()          # stdin / .causality/inputs.json / last job
c = client.from_env()
print(c.health())
print(c.get_package())

save_outputs({"status": "ok", "score": 0.91})
```

## Job mode vs IDE mode

| | Job (runtime worker) | IDE (code-server) |
|---|---|---|
| Inputs | JSON on stdin + `WARPDRIVE_INPUTS_PATH` | `.causality/inputs.json` or API |
| Outputs | JSON on stdout (platform reads it) | `.causality/outputs.json` + optional API POST |
| Env | Set by runtime backend | Set when IDE container starts |

## Environment

| Variable | Meaning |
|---|---|
| `WARPDRIVE_MODE` | `job` \| `ide` \| `local` |
| `CAUSALITY_API_URL` / `NIMBUS_API_URL` | Base URL (e.g. `http://web:8000`) |
| `WARPDRIVE_TOKEN` | Shared bearer token for `/api/warpdrive/*` |
| `WARPDRIVE_TENANT` | Tenant slug |
| `WARPDRIVE_PACKAGE_KEY` | UDF package key |
| `WARPDRIVE_JOB_ID` | Runtime job id (job mode) |
| `WARPDRIVE_CORRELATION_TOKEN` | Job correlation token |
| `WARPDRIVE_WORKSPACE` | Workspace root (defaults to cwd) |
