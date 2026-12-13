# Causality Governance Engine
## Functional Architecture Specification

**Version:** 0.2  
**Status:** Architecture Baseline – Draft  
**Scope:** Functional architecture and system behavior

---

# 1. Overview

The Causality Governance Engine is a configurable, state-driven task management and governance system.

It allows users to define reusable Task Templates, associate multiple Governance Flows with those templates, and create independent Task Instances governed by selected flows.

The system integrates with Causality's existing pipeline execution engine, which executes User Defined Functions (UDFs) and produces actionable outputs.

The Governance Engine consumes these outputs, validates them, evaluates configured business conditions, and determines whether a task should:

- Transition automatically to another state.
- Be sent for human review.
- Remain in its current state.
- Be manually transitioned by an authorized user.

The system also supports external events that can trigger pipeline execution or governance transitions.

The primary objective is to automate governance processes while retaining human oversight, traceability and control.

# 2. Architectural Principles

The architecture follows these principles:

1. **Separation of responsibilities:** Task management, governance orchestration and pipeline execution remain independent capabilities.
2. **Configuration over implementation:** Governance behavior should be configurable without changing UDFs or pipeline code.
3. **Reusable definitions:** Task Templates and Governance Flows should be reusable.
4. **Independent execution:** Every Task Instance maintains its own execution and governance history.
5. **Evidence-driven governance:** Decisions are based on validated pipeline outputs and configured conditions.
6. **Human oversight:** Authorized users retain the ability to review and manually intervene.
7. **Complete traceability:** Every execution, output, validation, decision and transition must be auditable.
8. **Immutable history:** Previous executions and governance decisions must never be overwritten.
9. **Controlled concurrency:** Concurrent operations must not result in inconsistent task states.
10. **Versioned configuration:** Published Task Templates and Governance Flows are immutable.

# 3. Core Domain Concepts

## 3.1 Task Template

A Task Template defines the structure of a task.

It describes the information that needs to be collected and what constitutes a valid task.

Potential configurations include:

- Name and description.
- Input fields and data types.
- Required and optional fields.
- Field-level validation rules.
- Attachments and supporting documents.
- Default values and metadata.

A template does not define the task's execution lifecycle. That responsibility belongs to the Governance Flow.

## 3.2 Governance Flow

A Governance Flow defines how a task progresses through its lifecycle.

It consists of:

- States.
- Transitions between states.
- State-level pipeline configurations.
- Transition conditions.
- Human intervention requirements.
- Reviewer assignment configurations.
- External event definitions.
- State-level event subscriptions.

A Governance Flow is represented as a directed graph.

A state can have multiple outgoing transitions, each with independent conditions.

## 3.3 Task Instance

A Task Instance represents an actual task created using a Task Template and a selected Governance Flow.

It maintains:

- Task data.
- Selected Task Template version.
- Selected Governance Flow version.
- Current state.
- State revision/version for concurrency control.
- Pipeline execution records.
- Generated outputs and evidence.
- Validation results.
- Governance Actions.
- Event processing history.
- Transition history.

Multiple independent Task Instances can use the same template-flow combination.

## 3.4 Pipeline

A Pipeline represents an executable unit in the existing Causality execution engine.

It executes UDFs and produces actionable outputs.

The Governance Engine does not execute UDFs itself. It orchestrates pipeline execution and consumes the resulting execution records.

Each governance state can have one associated pipeline.

## 3.5 Governance Action

A Governance Action represents an intervention required from a human.

Examples:

- Approve an assessment.
- Reject a submission.
- Review generated evidence.
- Provide additional information.
- Request rework.
- Manually authorize a transition.

Each Governance Action has one assigned reviewer at a time.

## 3.6 Pipeline Execution Record

Every pipeline execution creates an independent execution record.

It maintains:

- Execution identifier.
- Pipeline reference and version.
- Task Instance reference.
- Associated state.
- Execution inputs.
- Execution timestamps.
- Execution status.
- Generated outputs.
- Validation results.
- Trigger source.
- Error information, where applicable.

Previous execution records must never be overwritten.

## 3.7 External Event

An External Event represents an occurrence originating outside the Governance Engine that can trigger configured governance behavior.

Examples:

- Document uploaded.
- External approval received.
- Payment confirmed.
- Assessment completed by an external system.

An event may trigger pipeline execution, transition evaluation, or both.

# 4. Domain Relationships

| Relationship | Cardinality |
|---|---|
| Task Template → Governance Flow | Many-to-many |
| Task Template → Task Instance | One-to-many |
| Governance Flow → Task Instance | One-to-many |
| Governance Flow → State | One-to-many |
| State → Pipeline | One-to-one |
| State → Outgoing Transitions | One-to-many |
| Task Instance → Pipeline Executions | One-to-many |
| Task Instance → Governance Actions | One-to-many |
| Task Instance → Transition History | One-to-many |
| Task Instance → Event History | One-to-many |
| Pipeline Execution → Outputs | One-to-many |
| Governance Flow → Event Definitions | One-to-many |
| State → Event Subscriptions | One-to-many |

A Task Instance references specific published versions of both its Task Template and Governance Flow.

# 5. Task Creation Lifecycle

The user journey is:

1. User selects a Task Template.
2. System retrieves Governance Flows associated with the template.
3. User selects a Governance Flow.
4. System presents the task fields defined by the template.
5. User provides the required information.
6. System validates the task data.
7. System creates a Task Instance.
8. The Task Instance automatically enters the initial state defined by the selected Governance Flow version.
9. The initial state's pipeline follows its configured execution mode.

The Task Instance retains references to the selected template and governance flow versions.

# 6. Governance Flow Configuration

## 6.1 State Configuration

Each state supports:

| Property | Description |
|---|---|
| Name | State name |
| Description | State purpose |
| Pipeline | Associated pipeline |
| Execution Mode | Automatic, Manual or Event-triggered |
| Input Mapping | Maps task information and previous outputs to pipeline inputs |
| Output Contract | Defines expected outputs |
| Validation Rules | Validates generated outputs |
| Failure Policy | Defines failure handling |
| Transition Rules | Defines possible outgoing transitions |
| Review Configuration | Defines human intervention requirements |
| Event Subscriptions | Defines accepted external events |

Each state can have at most one associated pipeline.

## 6.2 Execution Modes

Pipeline execution is independently configurable for each state.

**Automatic**

The pipeline executes automatically when the task enters the state.

**Manual**

An authorized user explicitly initiates pipeline execution.

**Event-triggered**

An external event triggers pipeline execution.

Entering a state and executing its pipeline are separate operations. A task may remain in a state while its pipeline is pending, running or failed.

## 6.3 Transition Configuration

A state can have multiple outgoing transitions.

Each transition defines:

- Source state.
- Destination state.
- Transition conditions.
- Execution behavior.
- Human review requirements.
- Applicable permissions.

Example:

A task in `Under Review` may transition to:

- Approved.
- Rejected.
- Rework Required.

Each transition has independent evaluation conditions.

# 7. Pipeline Execution Lifecycle

The Governance Engine orchestrates the following lifecycle:

1. A task enters a state.
2. The configured execution mode determines whether a pipeline should execute.
3. The Governance Engine initiates pipeline execution when appropriate.
4. The existing Causality execution engine executes the pipeline.
5. The pipeline generates actionable outputs.
6. The Governance Engine receives execution results.
7. Outputs are validated against the state's output contract and validation rules.
8. Valid outputs are attached to the Task Instance.
9. Governance conditions are evaluated.
10. The system determines the appropriate next action.

Pipeline outputs are associated with their originating execution record and remain accessible through the Task Instance.

# 8. Output Validation and Management

Pipeline execution success and output validity are separate concepts.

For example, a pipeline may execute successfully but generate an incomplete assessment report.

The Governance Engine validates outputs before using them for governance decisions.

Validation should cover:

- Output existence.
- Expected output structure.
- Required fields.
- Data types.
- Completeness.
- Configured business validation rules.

Execution outcomes must distinguish between:

| Status | Meaning |
|---|---|
| PENDING | Execution has not started |
| RUNNING | Pipeline is executing |
| COMPLETED | Pipeline completed successfully |
| FAILED | Pipeline execution failed |
| VALIDATION_FAILED | Pipeline completed, but outputs failed validation |

## 8.1 Output Retention

Generated outputs are retained historically.

When a task re-enters a state:

- The pipeline executes again by default.
- Previous outputs remain accessible.
- An explicitly configured reuse option may use previous outputs.
- Reused outputs retain their original execution references.
- New executions never overwrite previous outputs.

# 9. Governance Decision Engine

The Governance Engine evaluates validated outputs against configured transition conditions.

The decision engine operates independently of pipeline execution.

It supports three primary outcomes.

## 9.1 Automatic Transition

When configured conditions are satisfied, the system automatically executes the corresponding transition.

## 9.2 Human Review

When human intervention is required, the system creates a Governance Action.

The task remains in its current state until the required action is completed and the transition is authorized.

## 9.3 Blocked

When required conditions are not satisfied, the system does not execute the transition.

The task remains in its current state.

The reason for blocking is recorded.

## 9.4 Transition Conflict Resolution

A state can have multiple outgoing transitions.

The system must prevent ambiguous automatic transitions.

Configuration validation must detect overlapping automatic transition conditions.

At runtime:

- Exactly one matching transition: proceed according to its configured behavior.
- Multiple matching transitions: block the transition and record a conflict.
- No matching transitions: retain the current state.
- Human review required: create the configured Governance Action.

No arbitrary transition selection or implicit priority-based resolution is permitted.

Human-review transitions may coexist with automatic transitions, provided their interaction is explicitly configured.

## 9.5 No Matching Transition

When no transition condition matches:

- The task remains in its current state.
- No automatic transition occurs.
- The condition evaluation result is recorded.
- An optional Governance Action may be created if configured.
- Evaluation can occur again when new outputs, events or manual inputs become available.

# 10. Human-in-the-Loop (HITL)

Human intervention is a first-class capability.

## 10.1 Reviewer Assignment

Two assignment mechanisms are supported.

**Explicit Assignment**

- Assign to a specific user.
- Assign to a predefined group.

**Dynamic Assignment**

- Based on roles.
- Based on departments.
- Based on organizational hierarchy.
- Based on task attributes.
- Based on configurable assignment rules.

Only one reviewer is assigned to a Governance Action at a time.

## 10.2 Reviewer Actions

Depending on the configured action, a reviewer may:

- Approve.
- Reject.
- Request rework.
- Provide additional information.

Authorized users may reassign Governance Actions.

## 10.3 Auditability

Every human intervention records:

- Assigned reviewer.
- Actual acting user.
- Action performed.
- Timestamp.
- Comments.
- Supporting evidence, where applicable.

Multi-reviewer approvals, quorum requirements and sequential approval chains are outside the initial scope.

# 11. Manual State Transitions

The system supports manual state transitions independently of automated pipeline execution.

Authorized users can initiate manual transitions.

Manual transitions must respect:

- Transition definitions.
- User permissions.
- Configured governance restrictions.
- Required validations and approval controls.

Manual overrides must be explicitly identifiable in governance history.

# 12. External Event Architecture

External events can independently trigger pipeline execution and governance transitions.

## 12.1 Event Definitions

Event definitions are configured at the Governance Flow level.

They specify:

- Event identifier and type.
- Description.
- Expected payload structure.
- Source requirements.
- Validation rules.

Examples:

- DOCUMENT_UPLOADED
- EXTERNAL_APPROVAL_RECEIVED
- ASSESSMENT_COMPLETED
- PAYMENT_CONFIRMED

## 12.2 Event Subscriptions

Individual states subscribe to relevant flow-level events.

A state subscription defines what happens when an event arrives.

An event may trigger:

1. Pipeline execution.
2. Transition evaluation.
3. Both pipeline execution and transition evaluation.

Example:

| Event | State | Action |
|---|---|---|
| DOCUMENT_UPLOADED | Pending Documents | Execute pipeline |
| EXTERNAL_APPROVAL_RECEIVED | Pending Approval | Evaluate transition |
| ASSESSMENT_COMPLETED | Assessment | Evaluate transition |

## 12.3 Event Applicability

Events are applicable only when the Task Instance's current state has a matching event subscription.

When an event arrives:

1. Identify the Task Instance.
2. Validate the event type and payload.
3. Authenticate and authorize the source.
4. Check the current state.
5. Verify the event subscription.
6. Execute the configured action if applicable.
7. Record the processing result.

If the task is no longer in a state subscribed to that event:

- Mark the event as INAPPLICABLE.
- Record the event in history.
- Do not execute a pipeline or transition.

## 12.4 Event Processing Statuses

| Status | Meaning |
|---|---|
| RECEIVED | Event received |
| PROCESSING | Event being evaluated |
| PROCESSED | Event successfully handled |
| INAPPLICABLE | Current state does not subscribe to the event |
| REJECTED | Event is invalid or unauthorized |
| FAILED | Event processing failed |

Duplicate event delivery must not trigger duplicate business actions.

The system must support idempotency using a unique event identifier or equivalent idempotency key.

# 13. Concurrency and State Consistency

The Governance Engine must support concurrent operations originating from:

- Automated pipeline evaluation.
- External event processing.
- Human reviewer actions.
- Manual state transitions.

Multiple operations may attempt to modify the same Task Instance simultaneously.

The system must prevent conflicting operations from producing inconsistent states.

## 13.1 Optimistic Concurrency Control

The system will use optimistic concurrency control to manage concurrent state transitions.

Each Task Instance maintains a monotonically increasing state revision/version.

Every transition operation must identify the state revision against which it was initiated.

A transition can be committed only if the Task Instance still has the expected revision.

Conceptually:

1. An operation reads the current task state and revision.
2. It evaluates the transition conditions and authorization requirements.
3. It prepares the transition using the observed revision.
4. The system attempts an atomic state update.
5. The update succeeds only if the current revision still matches the expected revision.
6. On successful commit, the state and revision are updated together.

If another operation has already modified the task, the revision no longer matches.

The operation is rejected as stale.

## 13.2 Concurrent Transition Example

Consider the following scenario:

A Task Instance is in `Pending Approval`, with state revision 12.

Two operations occur almost simultaneously:

**Operation A – External Event**

An external approval callback arrives and attempts to transition the task to `Approved`.

**Operation B – Human Action**

A reviewer manually rejects the task and attempts to transition it to `Rejected`.

Both operations initially read revision 12.

The following sequence occurs:

1. Both operations evaluate their respective transition requirements.
2. Operation A successfully commits the transition to `Approved`.
3. The Task Instance revision becomes 13.
4. Operation B attempts to commit against revision 12.
5. The conditional update fails because the current revision is 13.
6. Operation B is rejected as a stale operation.

The task remains `Approved`.

The system must not silently overwrite the successful transition with the rejected operation.

## 13.3 Concurrency Rules

The following rules are mandatory:

- Only one competing state transition can successfully commit against a given state revision.
- Every successful transition increments the state revision.
- State changes must be atomic.
- A stale operation must not modify the Task Instance.
- Losing operations must be recorded for audit.
- The system must identify the operation's origin.
- A stale operation must not be automatically replayed against the new state without fresh applicability and authorization checks.
- A reviewer or external system may need to submit a new operation if the previous one becomes inapplicable.

## 13.4 Atomicity Requirements

The following changes must be committed consistently:

- Current state update.
- State revision increment.
- Transition history record.

If the transition commit fails, none of these changes should be partially persisted.

Associated notifications, pipeline triggers and external side effects should be dispatched only after successful transition commitment.

The architecture should use a reliable post-commit dispatch mechanism so that a successful state transition is not lost if the system fails before notifying downstream components.

## 13.5 Concurrency Beyond State Transitions

The same principle applies to other task-level operations where concurrent changes could affect correctness.

Examples include:

- Processing an event while a task is being migrated.
- Executing a pipeline while the task changes state.
- Updating task inputs while a pipeline is consuming them.
- Reassigning a Governance Action while a reviewer is submitting a decision.

These operations must validate their applicability against the relevant task or action revision before committing.

# 14. Pipeline Failure Handling

Pipeline failures must not automatically change the business state of a task.

The agreed failure policy is:

1. Task remains in its current governance state.
2. Execution record is marked FAILED.
3. Error information is retained.
4. Authorized users can retry execution.
5. A Governance Action can optionally be created for manual intervention.
6. Each retry creates a new execution record.

Infrastructure failures and business validation failures must remain distinguishable.

# 15. Historical Records and Auditability

The system maintains four independent histories.

## 15.1 Task History

Tracks changes to task information and metadata.

## 15.2 Execution History

Tracks pipeline executions, generated outputs, validation results and failures.

## 15.3 Governance History

Tracks state transitions, condition evaluations, reviewer decisions and manual interventions.

## 15.4 Event History

Tracks external events, their sources, payload references, processing results and applicability.

Together, these histories provide end-to-end traceability.

# 16. Configuration Versioning

Both Task Templates and Governance Flows use immutable published versions.

## 16.1 Task Template Versioning

- Publishing creates a new immutable version.
- New tasks use the latest published version.
- Existing tasks remain pinned to their original version.
- Changes require publishing a new version.
- Existing tasks are migrated explicitly.

## 16.2 Governance Flow Versioning

- Publishing creates a new immutable version.
- New tasks use the latest published version.
- Existing tasks remain pinned to their original version.
- Changes require publishing a new version.
- Existing tasks are migrated explicitly.

## 16.3 Task Migration

Migration is an administrator-controlled operation.

Two modes are supported.

**Preserve Lifecycle**

- Keep the task's current state.
- Explicitly map the old state to a state in the new flow.
- Validate task data and pipeline compatibility.
- Continue under the new configuration.

**Restart Lifecycle**

- Move the task to the new flow's initial state.
- Retain all previous execution and governance history.
- Start a new lifecycle using the new configuration.

Migration requirements:

- Authorized administrator.
- Validation before migration.
- Explicit state mapping where required.
- Compatibility checks.
- Audit record.
- Preservation of historical records.

Template and Governance Flow migrations can be independently supported, with compatibility validation when both change.

# 17. Initial State and Terminal States

## 17.1 Initial State

Every published Governance Flow must define exactly one initial state.

When a Task Instance is created:

- It automatically enters the initial state.
- Its initial state's pipeline follows the configured execution mode.
- The initial state cannot be changed by simply modifying the flow definition later.

## 17.2 Terminal States

Terminal state behavior must be explicitly configured.

Examples include:

- Approved.
- Rejected.
- Cancelled.
- Completed.

Whether terminal states permit reopening or administrative overrides remains a separate configuration decision.

# 18. End-to-End Example

Consider a model validation request.

A user creates a task using the `Model Validation Request` template and selects the `Standard Model Governance` flow.

Example states:

| State | Pipeline | Purpose |
|---|---|---|
| Submitted | Document Validation | Validate submitted documents |
| Assessment | Model Assessment | Generate assessment results |
| Review | Review Evidence Generation | Prepare review evidence |
| Approved | Downstream Execution | Initiate downstream processing |
| Rework | Rework Assessment | Generate updated assessment results |
| Rejected | None | Terminal state |

Example lifecycle:

1. User submits the request.
2. Document Validation executes.
3. Outputs are validated and attached.
4. Task transitions automatically to Assessment.
5. Model Assessment executes.
6. Assessment results are validated.
7. Based on configured conditions, the task moves to Review or requires intervention.
8. A reviewer receives a Governance Action.
9. Reviewer approves or requests rework.
10. If approved, the task transitions to Approved.
11. If rework is requested, the task enters Rework.
12. Re-entering Assessment triggers another pipeline execution by default.
13. All previous outputs and decisions remain accessible.
14. An external approval callback may also trigger a configured transition, subject to current state applicability and concurrency checks.

# 19. Initial Functional Scope

The initial functional baseline includes:

- Task Template management.
- Governance Flow management.
- Template-to-flow association.
- Task Instance creation and management.
- State configuration.
- Multiple outgoing transitions.
- One pipeline per state.
- Configurable pipeline execution.
- Pipeline input mapping.
- Output contracts and validation.
- Output attachment and historical retention.
- Condition-based transition evaluation.
- Automated state transitions.
- Human-in-the-loop Governance Actions.
- Explicit and dynamic reviewer assignment.
- Manual state transitions.
- External event definitions.
- State-level event subscriptions.
- Event applicability and idempotency.
- Pipeline failure handling and retries.
- Configuration versioning.
- Controlled task migration.
- Optimistic concurrency control.
- Task, execution, governance and event audit histories.

# 20. Remaining Architectural Decisions

The following areas still require discussion before technical architecture and database design.

1. **Transition conflicts:** How should human-review transitions interact with matching automatic transitions?
2. **Condition evaluation:** What capabilities should the condition evaluator support?
3. **Event model:** Which external event delivery mechanisms and integrations are required?
4. **Output contracts:** Should contracts be defined at pipeline level, state level, or both?
5. **Task data mutation:** Can task fields be modified after creation, and what validations apply?
6. **Pipeline inputs:** How should task data, previous outputs and external event payloads be mapped into pipeline inputs?
7. **Terminal states:** Can terminal tasks be reopened?
8. **Execution permissions:** Who can manually execute or retry pipelines?
9. **Migration compatibility:** What happens when a new template version changes fields required by an existing pipeline?
10. **Notifications:** Which task, execution and review events should generate notifications?

---

# 21. Architectural Direction

The Governance Engine acts as an orchestration and decision-making layer around Causality's existing execution infrastructure.

It is not another pipeline execution engine.

Its primary responsibilities are:

- Manage Task Instance lifecycles.
- Orchestrate state-specific pipeline execution.
- Validate generated evidence.
- Evaluate governance conditions.
- Manage human intervention.
- Process external events.
- Authorize and commit state transitions.
- Maintain configuration and execution history.
- Ensure consistency under concurrent operations.

The separation of task management, governance orchestration and pipeline execution allows each capability to evolve independently while providing a unified governance framework for different business processes.