# Locked Architectural Decisions (MVP)

These resolve Section 20 of `inital.md` for the initial implementation.

| Topic | Decision |
|---|---|
| Transition conflicts | Modes: `AUTOMATIC`, `HUMAN_REVIEW`, `MANUAL_ONLY`. Exactly one matching automatic → commit; multiple → conflict block; zero automatic + matching human-review → create Governance Action; `MANUAL_ONLY` never auto-fires. |
| Condition evaluator | JSONLogic over `task.data`, `outputs`, `event.payload`, `meta`. |
| External events | Authenticated REST webhook `POST /api/events/` with `X-Event-Token` and required `idempotency_key`. |
| Output contracts | State-level contracts are authoritative. |
| Task data mutation | Allowed while non-terminal; audited; pipeline uses `input_snapshot` at start. |
| Pipeline input mapping | Declarative path map on each state. |
| Terminal states | No reopen in MVP (no outgoing transitions). |
| Manual execute / retry | Authenticated users with `pipeline.execute` role semantics; retry creates a new execution record. |
| Migration | Version pin only; existing tasks stay on original published versions. |
| Notifications | Transactional outbox; log/no-op delivery sink. |

Stack: Python, Django, DRF, Postgres, Docker Compose.
