# Platform Modernisation Plan v2

Status: canonical execution plan
Last updated: 2026-12-01

## Purpose

This document is the source of truth for moving the current agent-assisted
commerce platform to a chat-first, dynamically orchestrated, safety-governed
system. It reconciles the existing agentification, UX, learning-loop, and
cleanup plans into one delivery sequence.

The repository is not being treated as a greenfield rewrite. Existing domain
logic, governed execution, policy, audit, belief, and memory capabilities are
assets to preserve. Static orchestration, duplicated chat models, oversized
product surfaces, and implicit lifecycle rules are the primary areas to evolve.

## North Star

Build an agentic commerce-optimisation platform where a user states an outcome
in chat; the system turns it into a governed, durable, dynamically composed
workflow; delegates bounded work to specialist agents; updates scoped beliefs
and memory from evidence; and exposes risk, approvals, provenance, performance,
and recovery through a structured control plane.

The product has two intentional interaction modes:

1. **Chat** is the default workspace for goals, explanations, progress,
   recommendations, results, and proposed actions.
2. **Control plane** is the structured source of truth for runs,
   interventions, insights, audit, administration, and recovery.

Lab remains an advanced compatibility surface during migration. It is not the
target product shell.

## Verified Starting Point

Baseline verified on 2026-08-03:

- Python source: 316 files, approximately 48,724 lines.
- Frontend source: 185 TypeScript/TSX/CSS files, approximately 48,966 lines.
- FastAPI surface: 153 route handlers.
- Frontend: 16 application page routes.
- Data history: 42 SQLite migrations.
- Agent registry: 14 executable capabilities and 7 static skill
  specifications.
- Backend verification: 281 tests passed, 1 skipped.
- Frontend verification: 45 test files and 107 tests passed.
- ESLint: no warnings or errors.
- TypeScript: strict no-emit check passed.
- Architecture checks: no cycles or complexity violations.
- Production Next.js build: passed.

This is a historical baseline, not the current test count. A whole-system
review on 2026-08-22 ran the then-current backend suite with 413 tests passed
and 1 skipped. The ratified planning checkpoint on 2026-08-25, after Phase 1
security-authority hardening, passed 440 tests with 1 skipped. Architecture,
safety, security, lint, bloat, entrypoint, and diff gates also passed for the
security-authority change.

The complete frontend gate is:

```bash
make web-verify
```

The backend and repository gate is:

```bash
make lint
make arch-check
make bloat-check
make script-entrypoint-check
make safety-traceability-check
make security-traceability-check
make test
```

## Current Capability Assessment

### Preserve and strengthen

- Pure domain logic under `domain/`.
- Application and infrastructure separation.
- Agent run, action, and immutable event persistence.
- Capability/tool contracts and registry fingerprints.
- Principal, profile, harness, policy, budget, and effect-class concepts.
- Approval, command preflight, retry, compensation, and receipt primitives.
- Run locks, action claims, heartbeat, and bounded worker ticks.
- Tenant-scoped world state, belief revisions, calibration, and memory
  artifacts.
- Inbox, Runs, Interventions, and Insights read-model concepts.
- Existing API and integration tests as compatibility protection.

### Evolve

- The static initial planner into a versioned workflow planner.
- The sequential action worker into a durable task scheduler.
- Static skill metadata into executable, versioned operational modules.
- Implicit status strings into central transition contracts.
- Separate Lab and operator chat implementations into one contextual
  conversation and command gateway.
- Page-owned data fetching into shared read models and workflow projections.
- SQLite deployment into either an explicitly constrained single-node beta or
  PostgreSQL plus a durable queue before concurrent multi-tenant execution.

### Retire only after parity

- Dashboard-first `/` experience.
- `New chat` routing into the advanced Lab.
- Canned-only operator chat.
- Legacy overview and lab workflows that become redundant after chat and
  control-plane parity.
- Compatibility fields and route shims after callers have migrated.

## Confirmed Architecture Gaps

### Chat

At the start of Phase 2 the repository had two different conversation models:

- product-discovery chat in Lab
- predefined operator prompts and command controls in Runs

Slice 2.1 established the first shared gateway increment in `/runs`, backed by
a server-built execution snapshot. Subsequent Phase 2 slices added exact
governed command proposals and separate human confirmations. Home (`/`) now
mounts the private conversation workspace for bounded objective review and
governed sequential-run creation; Lab retains its advanced discovery workflow.
The remaining gate is end-to-end provider and human acceptance, not promotion
of the workspace to Home. The local pilot and in-progress recovery evidence
are recorded in `docs/debug/2026-10-24-phase2-live-pilot.md`; they do not certify
Phase 2 completion or the Phase 3 workflow kernel.

### Workflow orchestration

The planner currently derives a fixed ordered action queue from allowed
capabilities. The worker claims and executes approved actions sequentially.

The runtime does not yet model:

- workflow nodes or dependency edges
- runtime-created tasks
- fan-out and join policies
- task attempts and checkpoint recovery
- parent/child agent assignments
- result aggregation
- workflow revision and bounded replanning

`root_run_id` and `parent_run_id` are persisted but are not yet used to execute
delegation.

### Skills and agents

Skills currently group tool identifiers and provide descriptive selection and
risk metadata. They are not executable workflow definitions. There is no
durable subagent lifecycle, isolated context capsule, delegated authority
contract, or worker result schema.

### State and safety

The workflow lifecycle and terminal-state invariants now have one executable
domain contract. The logical workflow/task/delegation schema, STPA baseline,
and security threat model are also accepted and machine checked. The immutable
schema-v1 security authority independently pins all threat closure requirements
and mandatory blocked beta capabilities; runtime policy and the security
catalog are validated projections of that authority.

The exact, framework-neutral approval envelope, lifecycle, canonical digest,
durable ledger, and runtime consumption boundary are now executable contracts.
Approval requests and decisions persist as canonical snapshots with append-only
event history and independent idempotent command receipts. Current action
statuses and agent events are compatibility projections from the same
transaction, and ledger reads verify the projection against immutable history.
New approval commands require verified bearer authority, compare the source
action lifecycle again inside the commit, and validate complete history-backed
supersession chains under the write lock. Governed execution then recomputes the
exact binding at admission and atomically consumes it immediately before the
effect. A single-use effect identity, durable started/uncertain/succeeded state,
receipt linkage, and approval fulfillment prevent status-only authority,
substitution, stale execution, and blind replay. The complete task, attempt,
result, and objective-completion contracts are not implemented, however.
Durable evidence, accepted-result, completion-authority, and deterministic
decision contracts now govern terminal completion in the production sequential
runtime through a host-only coordinator composition. Their atomic lifecycle
commit is fenced against cancellation, lease loss, replanning,
retry insertion, active-revision changes, and action-set changes. Production
creation holds new plans in a non-runnable state until governance
is durable; external-agent plans remain there until their exact job linkage is
committed. The lifecycle commit includes the exact post-capability state.
All-rejected governed plans record `INCOMPLETE` and terminate as canceled. Public
completion projections, repair operations, and the complete durable workflow
kernel remain prerequisites for chat-issued dynamic workflows, parallel
execution, joins, and compensation.

## Target Runtime Model

The target execution path is:

```text
chat
  -> conversation and command gateway
  -> workflow planner
  -> policy and safety preflight
  -> durable workflow orchestrator
  -> task scheduler
  -> isolated specialist workers
  -> typed tools and domain modules
  -> evidence, belief, and governed memory updates
  -> workflow projections
  -> chat and control-plane views
```

The runtime is a coordinated set of state models, not one state machine:

| Entity | Required model |
| --- | --- |
| workflow | Event-sourced hierarchical lifecycle over a dynamic DAG |
| task | Durable finite-state machine with leases and terminal outcomes |
| task attempt | Append-only execution and retry record |
| agent assignment | Bounded worker lifecycle and authority envelope |
| action | Governed effect lifecycle with approval and compensation |
| approval | Independent requested/approved/rejected/expired lifecycle |
| belief | Versioned prior, evidence, posterior, and confidence state |
| memory artifact | Candidate, validated, promoted, contradicted, retired lifecycle |

Workflow edges support explicit `all`, `any`, and `quorum` joins. Cycles are
allowed only through named, budgeted controllers such as evaluator-optimizer or
observe-update-replan. Bayesian belief state remains separate from workflow
checkpoint state so replay stays deterministic.

## Safety Constraints

The architecture applies a system-theoretic control model: system safety is not
inferred from component reliability alone. Constraints and feedback must cover
the interactions between operator, orchestrator, policy, workers, tools,
external systems, memory, and operational management.

Initial non-negotiable constraints:

- A child agent cannot receive more authority than its parent.
- Retrieved or user-supplied content cannot grant permissions or alter policy.
- External writes require idempotency, a durable receipt, and reconciliation.
- Production publication requires policy authorization and the configured
  observed-evidence threshold.
- Memory promotion requires provenance, tenant scope, quality, support, and
  contradiction checks.
- Parallel workers return isolated results; only the coordinator commits shared
  state.
- Every loop has depth, action, time, cost, and token limits.
- Tenant, connector, and workflow failures are isolated by quotas and
  concurrency bulkheads.
- Every unsafe or failed action has an inspectable recovery or compensation
  path.

STPA work in Phase 1 will derive system losses, hazards, unsafe control actions,
causal scenarios, constraints, feedback requirements, and verification tests.

## Delivery Sequence

### Phase 0: Trustworthy baseline

Objectives:

- restore reproducible dependency installation
- make lint, TypeScript, tests, architecture checks, and production build green
- establish one command for frontend release verification
- capture the executable repository inventory
- make this document the canonical modernisation plan

Exit gate:

- `make web-verify` passes
- backend and repository gates pass
- current capability and risk inventory is recorded
- no product architecture work depends on an undocumented legacy plan

Status: completed on 2026-08-03.

### Phase 1: Contracts and safety model

Status: completed on 2026-09-23. Slices 1–7 established the lifecycle, schema,
safety, security, approval, completion, compatibility, and framework-neutral
orchestration contracts. ADR 0003 adopts the graph-state and durable-history
patterns supported by the working comparison spike.

Deliverables:

- workflow, task, attempt, delegation, approval, checkpoint, and result schemas
- central run/action/workflow transition contracts
- versioned event taxonomy and idempotency rules
- separation contract for execution state, conversation state, belief state,
  and memory state
- STPA control structure and first hazard analysis
- security threat model covering prompt injection, excessive agency, memory
  poisoning, inter-agent communication, cascading failure, and repudiation
- architecture decision record comparing the internal sequential kernel with
  first-party graph-state and durable-history strategies against repository
  requirements; external frameworks may inform the patterns but are not
  runtime, persistence, SDK, service, or deployment dependencies

Exit gate:

- all allowed transitions are executable tests
- all initial unsafe control actions map to a preventative or detective control
- a framework decision can be made from a working vertical spike

### Phase 2: Chat-first vertical slice

Deliverables:

- `/` becomes the real conversation workspace
- one conversation and command gateway replaces the two chat models
- typed intents for explain, navigate, propose, approve, pause, retry, and cancel
- structured plan, progress, evidence, approval, and result artifacts in chat
- artifacts expose durable revision, projection cursor and freshness,
  completeness, missing or partial evidence, and effect receipts
- control-plane deep links remain visible and auditable
- one existing sequential agent run can be created and supervised end to end

Exit gate:

- an operator completes one commerce-optimisation objective without entering Lab
- every chat mutation maps to an exact command envelope, preflight, durable
  authorization where required, and event receipt
- chat and control-plane views cannot report completion ahead of the durable
  result, evidence-completeness, and receipt gates

#### Slice 2.1: read-only, run-grounded operator conversation

Implemented boundary:

- normal browser traffic reaches `POST /conversation/operator/runs/{run_id}`
  through a same-origin Clerk/mock-authenticated BFF. The BFF replaces any
  request user identity and sends a short-lived, run-bound server assertion;
  direct API clients may use a signed human-principal bearer token. Both paths
  derive tenant and identity from verified claims, authorize the selected run,
  and treat request tenant or user values only as equality-checked selectors;
- every turn is bound to one tenant, principal, and run; changing runs creates
  a new conversation context and old sessions fail closed;
- the immutable response snapshot includes run and active revision, ordered
  actions and events, approval and effect state, experiment evidence where
  linked, authoritative completion evidence, completeness markers, freshness,
  and server-created navigation links;
- every bounded experiment source uses an extra-row completeness probe and
  reports `complete`, `partial`, `missing`, `unavailable`, or `contradictory`
  state; bounded completion evidence reports its included and available counts
  plus whether more records exist;
- every action-linked validation job is independently read in tenant scope;
  requested/included counts and missing, unavailable, or contradictory links
  participate in the overall evidence state and warnings. Governed capability
  completion persists the independently verified job link on the action in the
  same receipt transaction. Records written before that fix may use the typed
  output link only when the tenant, action, exact effect execution, approval,
  idempotency identity, and validation receipt all agree. Retry and change-plan
  actions retain a prior job only as source recovery context; their canonical
  result link remains empty until their own verified effect receipt commits;
- the deterministic fact catalog includes the run objective, notable events,
  metric values and baseline deltas, validation outcomes, completion evidence,
  and recorded recommendations with typed provenance and resolved source links;
- completion language comes only from the verified completion decision and a
  current projection, never from the compatibility run status;
- model output is constrained to a closed intent and existing server-created
  fact identifiers. Raw model prose cannot become a verified fact, command,
  authority decision, or operator response;
- a second authority-fence read detects changes during generation and marks the
  response stale without rewriting its original as-of snapshot;
- the `/runs` composer streams typed responses and renders structured facts,
  evidence records, and scoped source links, aborts
  in-flight UI work when the selected run changes, and exposes no execution or
  approval command controls.

This slice is deliberately execution-read-only. Conversation turns are durable
references for continuity, but they are not workflow replay input and cannot
mutate run, action, approval, effect, evidence, or completion state.

#### Slice 2.2: governed conversational pause proposals

Implemented boundary:

- initially only the closed `pause_run` intent could leave the read-only answer path; all
  other mutation language remains a refusal and Interventions deep link;
- a pause request creates an immutable, expiring proposal bound to the exact
  tenant, human principal, run, active revision, lifecycle state, snapshot and
  event cursor, policy/harness/registry pins, preflight result, idempotency key,
  and canonical digest. Creating it does not change execution state;
- a separate browser confirmation uses a dedicated short-lived assertion that
  cannot be minted with the read-only conversation secret. Direct API callers
  require equivalent human write authority;
- confirmation reloads the durable proposal and reconstructs the complete
  server-owned snapshot plus preflight
  under the final SQLite `BEGIN IMMEDIATE` write lock. Stale, expired,
  cross-principal, cross-run, cross-tenant, or digest-substituted proposals fail
  closed;
- the compatibility run transition, human-attributed command audit, lifecycle
  event, optional operator-pause stopping-condition event, and immutable receipt
  commit in one SQLite transaction. Exact retries return the original receipt;
- the receipt acknowledges the control-plane pause only. It explicitly reports
  that end-to-end worker or external-operation propagation is not certified;
  that stronger guarantee remains owned by the Phase 3 runtime controls.

An authenticated, tenant-and-run-scoped, cursor-paginated read projection
reconstructs every proposal with its exact immutable receipt. Each page reports
the total, included count, and whether older evidence remains. Runs can load
successive pages independently of conversation memory. A run-scoped
Interventions link fetches that exact run even when it is outside the newest
queue window, and pages through its command history before rendering the
proposal, proposal digest, receipt identity, and acknowledgement. Unscoped
queue reads explicitly warn when older command evidence remains instead of
presenting a bounded page as complete. Approval, retry, cancel, plan changes,
and broader natural-language command generation remain out of scope.

#### Slice 2.3a: governed conversational resume eligibility

The closed `resume_run` intent adds a separate v2 proposal and receipt contract.
Only an existing paused run is eligible. The sequential runtime's existing
start mapping returns `plan_only` to `planned` and `auto_execute_safe` to
`running`; confirmation invokes no capability. This compatibility mapping does
not change the portable workflow lifecycle contract.

The proposal binds the exact mode, predicted status, authenticated scope,
revision, governing pins, full private control-state digest, preflight, and
expiry. The command-only BFF assertion also binds the command type. Under
`BEGIN IMMEDIATE`, confirmation rechecks membership, active human principal,
complete snapshot and preflight before atomically recording status,
`operator_command_resume`, `run_resumed`, the exact cleared operator-pause
marker if present, and the receipt. Other unresolved stops, active execution
locks, executing actions, and started or uncertain effects block admission.
Completion authority must be successfully read at proposal creation and final
admission; missing or corrupt views block, while verified legacy views remain
compatible. Starts do not resolve earlier stops: a later same-run clear must
name the exact stopping event. Incomplete bounded history blocks admission.
Approvals, budgets, policies, modes, attempts, and prior effects remain intact.
Exact concurrent confirmations and retries replay the original receipt even
after a later pause. The receipt acknowledges control-plane resume eligibility;
worker continuation and external propagation remain uncertified.

Migration 057 adds resume tables and mixed command-history views while preserving
all v1 pause rows and digests. Runs and Interventions render both contracts and
the recorded mode/status outcome from the same durable paginated history.

#### Slice 2.3b: governed conversational cancellation

The closed `cancel_run` intent creates a v3 proposal for an existing quiescent
run in `created`, `planning`, `planned`, `running`, or `paused`, using only
`plan_only` or `auto_execute_safe`. Explicit authenticated confirmation makes
that run terminal as `canceled`; it never invokes a capability. Failed,
completed, canceled, unknown, and noncanonical sources are ineligible.

Cancellation shares resume's full private control-state fence and requires
successfully verified completion evidence, including verified legacy views.
Under the final SQLite write lock, confirmation reconstructs membership,
active-human authority, snapshot, registry, and preflight. Locks, executing
actions, started or uncertain effects, and incomplete bounded action state
block admission. Existing policy, budget, operator, or unknown stop markers do
not block terminal exit and are retained without a clearance event.

Status, `operator_command_cancel`, `run_canceled`, workflow-event projection,
and the immutable receipt commit together. Exact retries replay that receipt
before checking new admission, including after completion corruption or expiry.
Cancellation preserves mode, revision, governing pins, approvals, budgets,
attempts, evidence, pending actions, and committed effects. It provides no
compensation or worker-interruption certification. Continued work requires a
separately authorized new run; Phase 3 propagation controls remain planned.
Migration 058 adds immutable cancel tables and separate v3 three-command history views,
preserving v1 pause and v2 resume bytes, identities, cursors, and their original
history views for previous backend readers. Runs and
Interventions display terminal consequences and the recorded receipt.

#### Slice 2.4a: governed conversational action review

The closed `approve_action` and `reject_action` intents review one exact proposed
action on a planned, running or paused sequential run in plan_only or
auto_execute_safe mode. Ambiguous or batch targets require selection rather
than granting authority. Immutable v4 proposals bind normalized inputs, effect
identity, registry/policy/harness pins, evidence, revision, current approval
identity/sequence and full private control state. Preparation changes no action
or approval; an existing requested approval must still match current state.

Explicit authenticated confirmation uses a separate action-review assertion
schema/audience bound to action, decision and proposal. Under the final write
lock the host rechecks active human membership, authority, all fenced state and
eligibility, then composes the existing approval ledger decision and action
projection with audits, workflow projection and conversational receipt in one
transaction. Confirmation executes no capability and does not start, resume or
otherwise change the run. Execution retains the existing exact pre-effect,
revocation, policy, budget and single-use controls.

Runs and Interventions display the same decision and approval envelope digest.
Receipt replay verifies current access before new decision eligibility. Additive
migration 060 supplies immutable v4 records and separate four-contract history
views while preserving v1/v2/v3 rows, digests and previous readers. Batch review,
conversational revocation/supersession, broader recovery and chat-created runs are
separate follow-on slices; beta capability exclusions remain unchanged.

#### Slice 2.5a: governed conversational same-action retry

The closed `retry_action` intent prepares one exact failed action on a quiescent
planned, running or paused sequential run in plan_only or auto_execute_safe
mode. Batch, unresolved or combined mutation requests do not create proposals.
Only `same_action` is supported. The immutable v5 proposal pins normalized
inputs, registry/policy/harness identity, evidence, revision, budgets and full
private control state. Preparation changes no execution or approval state.

Separate human confirmation uses an action- and strategy-bound schema-v3
`operator-retry-api` assertion. The final write transaction rechecks live access,
completion verification, all fenced state and preflight, allocates the sequence,
retry ordinal and independent effect identity, then atomically commits one new
proposed action, two human audits, workflow projections and its receipt. It
copies no approval, outcome or result link; fresh approval and existing worker
pre-effect controls remain necessary. Confirmation executes nothing, changes no
run status, starts or resumes no work and resets no budget.

Committed effects anywhere in the related source retry family, unresolved run effects,
incomplete linked evidence, unsupported effect fences and terminal runs block
admission. Such cases require reconciliation or separately authorized new work.
The atomic pre-effect transaction rechecks related family effects before any
new reservation or provider call, including siblings approved before the first
effect began. Immutable retry receipts preserve the family across mutable action
projections. Started and uncertain effects block repetition as well as success;
exact replay retains its reconciliation path and unrelated actions remain eligible.
A verified receipt holds only its exact source failure while the child is
proposed, approved or executing, allowing existing workers and reconciliation to
await the fresh decision. Other failures and stopping conditions still apply.
Finished or rejected children release that hold. Original failure evidence and
completion requirements remain intact; retry success alone does not establish
workflow completion or repair required task membership.

Runs and Interventions reload the same source/child identities, retry ordinal,
effect identity and immutable receipt. Exact replay verifies current access
before new eligibility. Migration 061 adds separate five-contract history views
while preserving v1-v4 records and previous readers. Deploy the migration and
updated backend/workers before the UI; old workers cannot apply the receipt hold or pre-effect family fence.
Broader recovery strategies, terminal revival, task-attempt replacement,
distributed propagation and beta-excluded capabilities remain outside this slice.

#### Slice 2.5b: governed conversational effect reconciliation

The closed `reconcile_effect` intent prepares one exact committed effect using
its immutable, then-valid approval/start snapshot and frozen capability contract.
Only existing validation-job/result and lab-promotion receipt adapters are
supported. Preparation discovers and verifies tenant-bound evidence, pins its
identity and digest, and writes only an immutable v6 proposal. Model output,
user-supplied outcomes and current registry metadata cannot grant authority.

An action/effect/proposal-bound schema-v4 `operator-reconciliation-api` assertion
requires a separate human confirmation. Under one final write lock, current
access, expiry, private control state, exact start/evidence, event head, revision
and worker quiescence are rechecked. Effect success, approval fulfillment,
action/link, workflow projections, human audits and the conversational receipt
commit together. Nested recovery writers join through savepoints. Required-write
or final-commit failure rolls back all new records; existing provider evidence
remains intact. One human receipt per effect execution prevents competing
proposals from duplicating recorded decisions; exact delivery replays after a
current-access check, including after expiry or cancellation.

Failed, paused, completed and canceled runs can record verified late outcomes.
Canceled/completed/paused state and unresolved stopping markers are preserved;
effect success alone never certifies objective completion. A live run lease,
other executing actions, incomplete/contradictory evidence, unreconstructable
legacy starts or unbounded action/control history blocks admission. A background
winner invalidates a stale proposal: refresh to review and acknowledge its exact
already-recorded success without another fulfillment or effect execution.
Acknowledging consistent existing success preserves the current run projection,
including newer state, status and diagnostics; it does not reapply the older
effect's frozen next state. First-time recovery still repairs its projection.

Runs and Interventions show the same durable identities, observed effect,
resulting action and recorded run status after navigation/reload. Migration 062
adds v6 tables/views without changing v1-v5 records, digests, cursors or readers.
Deploy migration/backend before the updated UI. Provider polling, new effects,
new approvals, batch recovery, automatic recovery, compensation, terminal revival
and completion-projection repair remain excluded. After this bounded recovery
slice, return to the Phase 2 conversation workspace and governed sequential-run
creation, with the operator usability gate before the next major platform slice.

#### Slice 2.6: primary conversation and governed sequential-run creation

Issue 168 implements `/` as the primary objective workspace, extending the shared
operator gateway before a run exists. Authenticated tenant/human conversations
persist across clarification, exact proposal review, creation and supervision.
Ambiguous experiments require exact selection. The bounded existing optimisation
objective requires a tenant-owned product, experiment and enabled query battery.

An immutable, ten-minute proposal freezes the exact objective, scope, nine-step
plan, capability versions, registry and policy. Limits are 12 actions, one
candidate evaluation and $5 recorded cost. The conversation-supervised harness
allows scheduling with a separate human approval for every action. A distinct
creation confirmation audience requires current write authority; the final owned
transaction rechecks scope, policy and the actual materialised plan.

Run insertion, planning, compatibility projection, completion/attempt governance,
conversation binding, human audit and immutable creation receipt commit together.
Creation releases a governed planned run, grants no action approval and invokes no
provider. Duplicate delivery replays the same receipt after current access;
competing proposals cannot create a second run for the conversation. Home, Runs
and Interventions read the same creation decision, separate from pending action
commands and verified objective completion. Existing v1–v6 commands remain intact.

Migration 063 and the updated backend/workers precede the workspace UI. Unsupported
objectives, cross-scope inputs, stale proposals and unsupported policies fail
closed. New experiment creation, batch work, publication and a distributed kernel
remain excluded. Browser acceptance and automated verification are recorded in
[the workspace report](debug/2026-10-11-conversation-workspace-verification.md).
Human usability and a live approved end-to-end objective remain exit evidence to
collect before advancing the major platform slice.

Issue 170 begins Phase 2 acceptance and UI consolidation with an isolated
interactive screen prototype. [ADR 0004](decisions/0004-conversation-workspace-interaction.md)
selects a conversation-first workspace, one commerce assistant and optional
evidence/plan inspection. The owner-selected monochrome shell is now integrated
locally with the authenticated Home workspace, preserving existing creation,
individual approvals, history and evidence contracts. The sample route remains
available for comparison. [Integration verification](debug/2026-10-15-workspace-integration-verification.md)
records automated and isolated browser evidence; the real approved provider
objective and human usability exit evidence remain pending.

#### Phase 2 acceptance prerequisite: provider-charge observations

Issue 172 still owns the real objective, strict provider-budget evidence,
production-style Clerk access, and 5–7 operator sessions. This local
increment records OpenRouter chat-request observations within already-approved
sequential effects. Migration 064 adds immutable request starts and settlements,
bound to the exact tenant, run, action, effect execution, requested model and
request hash. A start commits before network dispatch and checks current effect
scope and lease ownership. A late usage observation can survive lease loss,
capability failure or cancellation without granting new execution authority.

The adapter reads only provider response metadata; generated content cannot set
its own bill. Decimal charges retain wire precision. The native account charge
is recorded in OpenRouter credits, with upstream/BYOK cost kept separately, in
accordance with [OpenRouter usage accounting](https://openrouter.ai/docs/cookbook/administration/usage-accounting).
Missing, malformed or uncommitted usage stays unknown rather than becoming
zero. Exact settlement retries are idempotent; a provider request cannot be
attributed twice within a tenant. Read projections are scoped and bounded,
report truncation, and retain request/effect provenance.

The existing conversation answers cost questions from these host-owned facts
and exposes the same observations in its snapshot. Coverage is explicitly
limited to instrumented OpenRouter calls inside approved actions. Historical
work, other providers, conversation calls, embeddings and external fees may be
unmeasured. Existing USD output-estimate policy and completion criteria remain
separate: observed credits are not silently converted into USD, substituted for
approval, or treated as proof of a hard spending cap. No historical effect is
repeated to reconstruct a missing charge. The saved pilot and Phase 2 exit
decision remain open; this increment does not start Phase 3 or close SEC-16.

#### Phase 2 acceptance prerequisite: predeclared OpenRouter budget evidence

Migration 065 adds opt-in budget declarations for fresh, quiescent governed
runs, before any action approval or effect history. A declaration fixes an
explicit OpenRouter-credit ceiling and the fingerprint of an unused dedicated
execution key. Provider metadata must show a finite non-resetting cap no larger
than the declaration and no prior or external BYOK usage. The default v1 policy
also requires BYOK inclusion in the key's limit. The explicit `--credit-only`
option writes a v2 declaration with `budget_policy=openrouter_credits_only` and
`external_provider_cost_covered=false`. It retains the provider's actual BYOK
inclusion flag without requiring it to be true: the flag controls accounting,
not whether BYOK is configured. Every observed BYOK charge, nonzero BYOK counter
or unknown charge still blocks further dispatch and a final seal. This policy
does not prevent provider-side BYOK routing or cap upstream invoices; acceptance
must use a workspace without separate provider keys. The existing USD estimate
policy remains separate; no currency
conversion or spending allowance is inferred from it.

The trusted operations command `scripts.ops.provider_budget_evidence` can inspect
a key, declare a run's budget, show saved evidence or seal a terminal outcome.
It never creates a run, grants approval, invokes inference, changes key settings
or applies migrations. Inspection reads only the fixed HTTPS
[current-key endpoint](https://openrouter.ai/docs/api/api-reference/api-keys/get-current-api-key)
and retains bounded whitelisted counters, flags, capture time and a credential
fingerprint. Credentials, labels, prompts and raw provider errors are excluded.
The selected policy is immutable and participates in idempotent declaration
replay. Existing v1 declarations retain their stricter flag requirement. v2
declarations and outcomes require matching API/worker/reader code; older readers
reject the new contract rather than downgrade it. No new schema migration is
needed for these versioned JSON records in the existing append-only tables.

Within an enrolled effect, each OpenRouter request requires fresh same-key cap
evidence committed atomically with its scoped request start. Missing, expired,
uncapped, resetting, exhausted, mismatched or unaccounted usage blocks dispatch.
Pending, unknown or BYOK charges block a later enrolled request. Current lease
and exact effect checks remain mandatory; a pre-065 OpenRouter start writer
cannot bypass the enrolled scope's SQL gate. Enrolled chat reads use saved host
facts without billable model routing. The dedicated credential is also fenced
against other governed runs, including runs without their own declaration.
Current alternative model-provider and
Gemini embedding paths inside an enrolled effect are blocked; existing local
or keyword fallback behavior remains available where the caller supports it.

A seal requires a quiescent terminal run, resolved effects and complete bounded
request/checkpoint membership. Known request charges must reconcile with the
same provider key's cumulative usage and both must remain within the exact
declaration. A fixed 1e-9-credit tolerance accommodates provider counter rounding;
it never permits a charge or counter above the ceiling. Hash-linked immutable
evidence is revalidated on reads. A seal prevents later enrolled requests but
does not certify objective completion, live invoice accuracy or Phase 2 exit.

This establishes a recorded budget outcome, not an advance guarantee that no
request can overshoot. OpenRouter documents budget checks against spent windows
and separate account-level in-flight estimates with exclusions; a key-limit
snapshot alone is insufficient to certify that stronger property. See
[provider limit semantics](https://openrouter.ai/docs/api_reference/limits).
Other external fees, unsupported paths, a real Clerk-backed objective and the
operator study remain acceptance evidence to collect. The configured shared key
was inspected read-only and is uncapped with prior router/BYOK usage, so it was
not enrolled or modified. A fresh acceptance run and dedicated eligible key in
an isolated workspace without upstream BYOK credentials are
still required. SEC-16 and the Phase 3 reservation kernel remain planned.

#### Session provider demo slice (2026-12-01)

Home now supports an OpenRouter OAuth PKCE session connection and user-filtered
text model picker under AI providers. API RAM owns credentials; neither the
browser, Next BFF nor durable app records receive them. Clerk user, tenant and
login assertions authenticate connection operations. Explicit `until_expiry`
connections retain the key in RAM until the earlier provider/one-hour deadline or authenticated
disconnect, independent of browser visibility or reload. A new verified login
by the same human in the same tenant restores that exact live connection without
another key, approval, budget reset or replay. OAuth callbacks remain pinned to
their initiating login, and a second key cannot replace live retained access.
Omitted retention keeps the original visibility/unload policy. New plans pin the
selected connection/model/ceiling
in the immutable creation decision and enroll a native credit-only budget.
Execution checks the binding before claim and each paid call, retains exact
approval/effect/lease gates, and never falls back to a platform key. Another
process cannot recover the connection. Existing acceptance runs remain on their
original enrollment and activation path. This is a single-process demo slice;
direct OpenAI session connections, durable credential handling, distributed
execution, external invoice coverage and the remaining live Phase 2 acceptance
are not delivered by it. See [deployment constraints](deployment.md#openrouter-session-demo-2026-12-01).

#### Provider accounting boundary correction (2026-12-02)

Governed model execution now binds an accounting adapter through explicit
application ports. The common request scope accepts normalized provider/unit
identity, reported versus estimated versus unknown cost, token counts and
adapter capabilities. It owns context isolation and one-attempt observation;
it neither parses vendor responses nor requires a cumulative-counter API.
OpenRouter parsing, metadata rechecks and legacy serialization are adapter-owned.
Budget enrollment no longer imports an OpenRouter HTTP reader into the
application service. The installed durable codec remains explicitly OpenRouter
v1/v2: other providers or units cannot be recorded under that contract.

All existing declarations, strict per-request counter requirements, immutable
records and SQL effect/lease gates retain their semantics. Pending billing has
a separate safe execution-blocked diagnostic and effect error code. The current
sequential runtime still records an interrupted action as failed and a partial
effect as uncertain; this is not a resumable waiting state and authorizes no
replay. Direct OpenAI demo enrollment, a multi-provider durable ledger migration,
changed admission policies and checkpointed continuation remain separate work.
See [boundary verification](debug/2026-12-02-provider-accounting-boundary.md).

#### Session continuity and governed checkpoint reauthorization (2026-12-07)

Client navigation now preserves the process-local session context. A complete,
quiescent retrieval checkpoint can receive a separately reviewed human recovery
grant after its action approval or provider session expires. Continuation keeps
the original effect and saved paid responses. Replacement keys wait for the
previous key's native expiry, retain the model and use only the unspent original
budget; aggregate charges and per-key counters remain distinct. No automatic
reauthorization, failed-run revival, generic post-checkpoint reconnection,
durable secrets, distributed workers or single-key budget sealing is added.
See [deployment and recovery limits](deployment.md#approval-and-governed-effect-migrations).

#### Saved-run access renewal (2026-12-08)

A creating human can separately review and confirm a capped connection for the
remaining work of a quiescent, nonterminal sequential session run. This covers
the gap between completed actions, including returning after credential expiry
or API restart. Migration 070 retains existing checkpoint grants and introduces
an independent access grant; both participate in one ordered budget authority.
The original creation decision, model, aggregate ceiling, completed effects,
paid responses and receipts remain unchanged. Replacement keys wait for the
previous native key expiry and fit the unspent original budget. Confirmation
neither approves an action nor starts/resumes execution.

The workspace shows saved progress, recorded charges and reconnection review.
An expired, unconfirmed review of the next proposed action can be refreshed in
the same conversation and still requires explicit confirmation. Existing exact
action approvals retain their own expiry, revocation and execution checks;
access renewal does not renew them. Unresolved effects use the existing exact
checkpoint/reconciliation paths. Terminal revival, persistent credentials,
automatic approvals, reviewer agents and bounded delegation are separate work.
Automated tests use synthetic provider transport; live human acceptance remains
required before declaring this slice operationally validated.

#### Expired approval waits and saved-action repair (2026-12-08)

An exact approval that expires before an effect starts now pauses the sequential
run and requests fresh human approval for the same action. The old envelope is
expired in append-only history; its binding and deadline are never extended.
Migration 071 allows historical envelopes while enforcing one live request or
approval per action. No completed action, provider response, charge, connection
grant or budget declaration is reset.

If the expiry-wait write rolls back, a fenced fallback verifies the unchanged
claim and absence of recorded work, then parks the run with its old, elapsed
approval intact. The user can separately review approval refresh once storage
recovers. An unavailable audit writer cannot strand an unstarted claimed action.
Terminal-run effect reconciliation proposals remain confirmable; obsolete
approval and restart decisions do not hide these recovery controls.

The session workspace also offers **Review approval refresh** for an elapsed
request and for the earlier expiry-only failure projection. A separate, expiring
human confirmation rechecks current membership, exact action scope, registry,
completion authority and all saved work under the database write lock. It
restores the same action to proposed and leaves the run paused, with no approval
or execution granted. Approval, resume and execution remain separate decisions.
The historical repair requires the original pre-execution expiry denial and an
incomplete, nonterminal authoritative completion record. It cannot reopen a
terminal workflow, a sealed budget, a started effect or recorded provider work.
The regression portfolio is `tests/modules/test_approval_expiry_recovery.py`.

### Phase 3: Durable workflow kernel

Deliverables:

- workflow runs, tasks, edges, attempts, checkpoints, commands, and projections
- pause/resume, retry, timeout, cancellation, recovery, and compensation
- crash recovery without repeating committed side effects
- existing agent runs/actions/events adapted as compatibility projections
- production persistence and queue topology decision implemented

Exit gate:

- a workflow resumes after forced process termination
- duplicate delivery cannot duplicate an external or internal committed effect

### Phase 4: Bounded parallel subagents

Prerequisites:

- a concurrency-safe shared database and durable queue or workflow engine
- task-attempt leases, fencing, idempotent commands, crash recovery, and
  atomic multidimensional budget reservations
- executable approval, cancellation, context-isolation, result-validation,
  tenant-isolation, and dependency-bulkhead controls

Deliverables:

- versioned specialist role templates
- isolated context capsules and result schemas
- authority non-expansion, optional narrowing, tool allowlists, budgets, and
  delegation depth
- dynamic fan-out and deterministic join policies
- coordinator validation before shared-state mutation
- read/recommend parallelism before write-capable delegation

Exit gate:

- independent tasks execute concurrently and recover independently
- synthesized results preserve complete provenance and tenant isolation
- topology, restart, duplicate-delivery, revocation, and noisy-neighbour gates
  pass before multi-tenant parallel beta exposure

### Phase 5: Hardening and simplification

Deliverables:

- STPA, threat-model, red-team, chaos, replay, load, and tenant-isolation gates
- workflow and agent quality evaluations
- progressive reduction of oversized source hotspots
- chat/control-plane usability testing against the new product model
- retirement of duplicated Lab and legacy dashboard flows after parity

Exit gate:

- no open P0/P1 safety, security, recovery, or primary-loop usability finding

## Beta Scope

Included:

- chat-created governed workflows
- sequential and bounded parallel execution
- explanation, provenance, approval, pause, retry, cancel, and recovery
- belief updates and governed memory promotion
- automatic read-only and approved low-risk work

Excluded until a later release:

- autonomous production publishing
- checkout or payment execution
- unrestricted browser or CLI access
- recursive subagent spawning
- self-modifying policies or workflow definitions
- unreviewed memory promotion
- open-ended peer-to-peer agent messaging

## Change Strategy

Use vertical, reversible slices:

1. Define and test a contract.
2. Adapt the existing runtime behind it.
3. Add one end-to-end path.
4. Add projections for chat and the control plane.
5. Prove recovery, policy, tenancy, and observability.
6. Remove the superseded path only after parity.

Do not begin with a wholesale frontend or backend rewrite. The current runtime,
policy, event, registry, belief, and memory foundations should be evolved behind
stable contracts.

## Immediate Next Slices

Phase 1 established its first contract baseline through five reviewable
changes:

1. Add a domain-level workflow lifecycle contract and transition tests.
2. Add the workflow/task/delegation schema ADR without choosing a framework.
3. Produce the first STPA control structure and unsafe-control-action table for
   `plan -> approve -> execute -> observe -> update belief`.
4. Establish an executable adversarial threat model across the complete
   objective-to-belief-or-memory workflow.
5. Define, persist, and consume exact approval at the governed-effect boundary.

Progress:

- Slice 1 now has a framework-independent domain workflow lifecycle contract,
  including an exhaustive executable transition matrix and terminal-state
  invariants.
- Slice 2 now has an accepted logical schema ADR for workflows, immutable graph
  revisions, tasks, attempts, delegation, results, checkpoints, events, and the
  compatibility path from the current agent runtime. Framework and persistence
  choices remain intentionally deferred.
- Slice 3 now has a first STPA control structure and machine-checked
  traceability catalog for planning, approval, delegation, execution,
  observation, belief or memory updates, and supplemental harness promotion.
  All seven control actions are covered across the four unsafe-control-action
  categories and map to constraints, controls, feedback, and verification.
- Slice 4 now has an executable agent-workflow security threat model spanning
  the full governed loop. Its versioned catalog pins assets, trust boundaries,
  17 threat scenarios, preventative and detective controls, exact verification
  contracts, and explicitly owned gaps. Security threats cross-resolve to STPA
  hazards and constraints, and CI executes tests claimed by implemented
  controls.
- Slice 5 now has an immutable exact approval contract, a normalized executable
  payload governed by the complete fingerprinted capability contract, durable
  decision and effect ledgers with immutable start evidence, atomic
  cancellation/lease/count-budget pre-effect authorization, single-use effect
  identity, shared normal/recovery provider-provenance verification,
  auto-run outcome/result parity, immutable requested-model binding, exact
  effect-bound receipt-linked fulfillment, immutable audit authority, and
  executable mismatch, catalog-drift, historical-receipt reuse, migration
  upgrades through migrations 044-049, coordinated model substitution, race,
  replay, projection-mutation, and late-reconciliation evidence for the current
  sequential runtime. PR #120 also adds immutable governed lab-promotion
  receipts, transaction-time tenant/experiment/variant/metric relationship
  checks, and an old-writer compatibility window before strict receipt-scope
  enforcement. Legacy effect starts without the new immutable evidence remain
  quarantined for operator resolution.

Focused research on OpenAI, Claude Code, recursive language and agent harness
papers, and the local Hermes and Prime Agent implementations is recorded in
`docs/research/agent-harness-orchestration-notes-v1.md`. It informs the safety
contract without widening beta scope: recursive subagent spawning and automatic
harness self-promotion remain excluded.

No dynamic planner, subagent, or chat redesign should land unless the lifecycle,
schema, safety, and security contracts agree on state, authority, effects,
trust boundaries, and failure semantics.

Phase 1 is complete. Its final reviewable sequence was:

5. **Exact approval and effect authorization — completed** ([#112](https://github.com/ai-knowledge-hub/deep-dive-analysis-agentic-commerce-augmentation/issues/112),
   [#114](https://github.com/ai-knowledge-hub/deep-dive-analysis-agentic-commerce-augmentation/issues/114),
   [#115](https://github.com/ai-knowledge-hub/deep-dive-analysis-agentic-commerce-augmentation/issues/115),
   and [#116](https://github.com/ai-knowledge-hub/deep-dive-analysis-agentic-commerce-augmentation/issues/116)).
   The immutable approval envelope and independent lifecycle are defined in
   #114, #115 adds the durable ledger plus retry-safe operator commands, and
   #116 revalidates and consumes exact authorization at the pre-effect commit.
   The fingerprinted capability contract canonicalizes executable inputs before
   approval; governed execution consumes the frozen values unchanged, and any
   unexpected post-start failure becomes an uncertain outcome. A bearer-authorized,
   tenant-scoped `reconcile_effect` command discovers immutable bound provider
   evidence, reconciles without re-execution, restores failed projections,
   preserves cancellation, and retries projection derivation when concurrent
   replanning changes the action set. Recovery-action writes recheck terminal
   status under the database write lock, so stale preflight cannot append work
   after reconciliation completes. They allocate their action sequence under
   that same lock, so concurrent retry and change-plan commands cannot collide
   or silently lose an accepted recovery request. Retry ordinal and effect
   identity are allocated there too, preventing concurrent retries from sharing
   a single-use authorization identity; further work starts in a new run.
   Action status alone is not execution authority. The implemented SEC-06
   boundary does not release production publishing because SEC-16 and its
   versioned release decision remain unresolved.
6. **Evidence, result, and completion contracts.** Make completeness,
   freshness, provenance, missing coverage, partial failure, receipt status,
   and projection lag explicit. A successful tool call, child result, exhausted
   limit, or UI summary cannot imply objective completion.
   Slice 6a is defined in ADR 0002 with executable pure-domain contracts for
   exact evidence provenance and freshness, coordinator-validated task results,
   independently authoritative completion criteria, deterministic completion
   evaluation, canonical fingerprints, and lag-aware projections. Slice 6b adds
   append-only SQLite evidence, result, criteria, authority-snapshot, decision,
   and command-receipt persistence with exact restart reconstruction and trusted
   host issuance. Slice 6c connects a separately privileged host coordinator to
   the production sequential runtime, adds durable attempt/lease validation,
   a closed action lifecycle, host-allocated event cursors, and an atomic,
   run/action-fenced completion commit. Sequential runs
   cannot become `completed` without an exact current `COMPLETE` decision;
   creation cannot become runnable before governance, and final capability
   state commits atomically with the decision. Cancellation, replanning,
   retries, all-rejected work, incomplete evidence, and duplicate delivery
   remain fail-closed and recoverable. Slice 6d.1 exposes the verified,
   tenant-scoped completion authority and explicit projection lag through the
   agent-run API. Its bearer-authorized repair command rebuilds only from the
   latest reproduced immutable decision and lifecycle event, records an
   immutable idempotent receipt plus audit event, and refuses repair when live
   workflow state has superseded the decision. Slice 6d.2 adds the Runs
   control-plane surface: typed completion clients, explicit governed/legacy
   and current/stale states, the authority/decision/projection cursors,
   incomplete blockers, accepted result and evidence attestations, bounded
   loaded-run metrics with deduplicated incomplete-run counts per blocker
   category, and an explicitly confirmed bearer-authorized repair
   flow with stable retry idempotency. The UI fails closed when the verified
   read is unavailable and never derives completion from `agent_runs.status`.
7. **Sequential workflow compatibility and framework spike.** Represent one
   existing ordered agent run as an immutable workflow revision and tasks,
   dual-project its events to current APIs, and compare the internal sequential
   kernel with first-party graph-state and durable-history execution strategies
   against the accepted portability, replay, recovery, lease, and operations
   criteria.
   Slice 7a now compiles newly planned sequential runs into a non-authoritative
   immutable revision-1 shadow with explicit task membership, deterministic
   action-to-task identity, linear dependencies, and idempotently imported
   compatibility events. Live run/action lifecycle state remains sourced from
   the production sequential runtime, while restart, replay, tenant scope,
   immutability, cardinality, and structural-drift checks prove compatibility.
   Projection failure is observable but cannot block the established runtime.
   Slice 7b extends that shadow with independently sourced, immutable semantic
   artifacts for approval events and authority identities, accepted results and
   their evidence records/bindings, successful effect receipts, completion
   criteria and authority snapshots with exact membership, completion decisions
   and their result/evidence bindings, and immutable completion checkpoints. A
   separate semantic status binds the latest authoritative
   completion decision, cursor, projection version, and canonical projection
   hash. First backfill validates the canonical approval, effect, and completion
   bundles before accepting the source inventory, with governed actions and
   effect starts independently pinning required approvals. Validation-job
   parity records immutable request/provenance identity rather than mutable
   provider execution state. Executed-action and fulfilled-approval receipts
   independently pin effect bundle membership, while the monotonic completion
   cursor requires a gap-free decision/lifecycle/command history. It reports
   parity only when the complete source and shadow artifact sets match exactly
   and the live
   completion fence still agrees on run state, action digest, revision,
   criteria, and event cursor; absent, partial, corrupt, or stale governance
   fails closed without changing runtime authority.
   Each scheduler cycle performs a bounded tenant-scoped oldest-first scan so
   pre-migration, failed, and stale shadows are retried idempotently.
   Slice 7c adds continuous transactional event dual-write. New runs establish
   the complete immutable revision-1 structure before their first source event;
   every later `agent_events` insert for a projected run derives the exact
   compatibility event through a database trigger in the source writer's own
   transaction. Projection conflicts roll back the authoritative event, while
   pre-7c runs and interrupted migrations remain bounded reconciliation
   candidates. Existing approval, effect, completion, scheduling, and API
   authority is unchanged. The measured framework comparison remains in the
   subsequent Slice 7 work. Slice 7d has started with a deterministic,
   framework-neutral adapter contract and internal-kernel baseline covering
   canonical command replay and collection ordering, independent effect
   execution and receipt oracles with exact command/digest provenance binding,
   faults across the effect/receipt/event/acknowledgement timeline, fresh-store
   recovery from portable evidence, revision-pinned scheduling, worker-owned
   leases, heartbeat, expiry and late-worker fencing, pause/resume and in-flight
   cancellation, verified checkpoints, scope isolation, and non-proprietary
   history export. The golden scenarios are parameterized by the adapter
   factory so candidates must run the unchanged correctness portfolio. This
   benchmark code is not a production scheduler and makes no orchestration
   decision. The durable SQLite candidate now stores normalized platform-owned
   workflow identity, commands, events, command and effect receipts, and
   checkpoints in an isolated benchmark schema. It restores through a fresh
   connection, serializes competing writers with database transactions,
   retains immutable evidence at every injected crash boundary, and emits
   canonical operational measurements. Slice 7d.2a now has an initial
   first-party graph-state candidate: exact versioned nodes and transitions,
   closed executable condition and reducer registries, canonical reducer
   outputs in the state hash, canonical implementation digests for
   self-contained, exact-signature, default-free reducers,
   history-reconstructed route admission that rejects
   caller-supplied projection authority, active-node and checkpoint cursors, immutable
   per-workflow definition pins verified at route, checkpoint, and restore
   boundaries, fresh-store reconstruction from portable evidence, unchanged
   golden-scenario execution, and canonical measurements. Graph state remains
   a non-authoritative execution projection over platform commands, events,
   receipts, checkpoints, and the independent effect ledger. Slice 7d.2b now
   adds the first-party durable-history candidate. An immutable, gap-free,
   hash-chained decision journal records command admission, effect-receipt,
   event-commit, and command-receipt boundaries derived from verified portable
   evidence. Its exact strategy implementation is pinned per workflow; restart
   reconciles missing journal phases without manufacturing authority or
   re-executing an externally observed effect. The pin includes the evaluated
   lifecycle transition contract and portability operation/command schema, so
   imported semantic changes fail closed during restore. A separately
   persisted count/head binds the accepted chain, while per-command phase
   causality and authoritative event order reject reordered and consistently
   rehashed records. Every projection transaction has a gap-free batch sequence
   and may contain evidence for only one command. Normal non-effect
   admission/event/receipt commits form one batch; after an injected pre-event
   crash, the earlier admission and later event/receipt commits form separate
   batches. Event and command-receipt phases remain inseparable. Workflow
   lifecycle, attempt, fencing, and effect state is replayed at every admission
   boundary, rejecting cross-batch commands whose prerequisites were not yet
   committed. Workflow
   identity, strategy pin, and the initial empty head are
   created in one transaction, eliminating an unusable unpinned workflow
   window. It runs the unchanged golden
   lifecycle, lease, fencing, pause, cancellation, crash, and late-delivery
   scenarios and participates in canonical measurements without a workflow
   vendor SDK, service, or serialization format. Slice 7d.3 extends the shared
   contract to `workflow-portability.v3`: immutable initial topology and
   append-only graph-revision snapshots are portable evidence; revision-fenced
   commands add runtime tasks, edges, and join definitions; attempt-bound
   outcomes carry exact result evidence; and `all`, `any`, and `quorum` states
   are derived deterministically as waiting, satisfied, or impossible.
   Existing task, edge, and join identities cannot be removed or rewritten.
   Every candidate runs the same expansion, duplicate, crash, stale and
   concurrent revision, failure, cancellation, late-result, restart, and join
   scenarios. SQLite schema version 6 persists canonical topology evidence
   while deriving the active revision only from committed expansion events.
   The operational runner measures a dynamic join and fresh restoration under
   measurement schema v4. Slice 7d.4 accepts ADR 0003: portable commands,
   events, receipts, topology, results, and completion evidence remain
   authoritative; graph state is adopted as a rebuildable routing/readiness
   projection; and durable-history transaction, integrity, and reconciliation
   patterns are adopted as a rebuildable decision journal. The migration is
   expand-first, workflow ownership is pinned at creation, and rollback retains
   evidence rather than reviving work from legacy projections. LangGraph and
   Temporal remain research inputs; their packages, SDKs, runtimes, services,
   persistence formats, and framework-native state are not production
   dependencies.

The Phase 1 exit gate is satisfied. Phase 2 may now make chat the primary
command surface while the current supported envelope remains bounded,
supervised or low-risk sequential execution. Dynamic workflows, reliable
parallel agents, transaction-grade external effects, and automatic harness
self-promotion remain contracted or planned rather than implemented.
