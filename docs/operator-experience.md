# Operator Experience Guide

Status: current
Last updated: 2026-12-01

This is the current user-facing product guide for the agentic commerce control plane. It replaces the older human-led lab guide as the default way to understand the web app.

For a compact diagram of UX modes and transitions, use `docs/ux-flow-schema.md`.

Open your avatar's account menu, then **AI providers**, to
connect OpenRouter for this demo session. Authorize a separate capped key in
OpenRouter, then search and select an available text model. The selection applies
to future Home plans and appears in the creation decision. Existing runs keep
their reviewed configuration. The app stores this key only in API memory, never
in browser storage or project files. Closing/reloading the page, disconnecting,
or a session expiry removes access; server restart cannot recover it.

New session runs enroll their reviewed credit ceiling before execution. Review
and approve an action, then use **Run next approved step**. Connection is not
approval. A missing connection blocks further paid calls; the app does not use
a platform key as fallback. Run history and receipts survive disconnection.
This first provider slice supports OpenRouter; direct OpenAI connections remain
future work. See [demo deployment limits](deployment.md#openrouter-session-demo-2026-12-01).

## Product Posture

The product is an agent-first commerce execution control plane.

Humans should not have to manually drive every simulation, validation, recovery, and learning step. The backend agent runtime should carry the operational complexity through scoped principals, harnesses, skills, tools, policy checks, and auditable execution receipts.

The human interface exists for:

- supervision
- intervention
- approval
- explanation
- audit
- learning review
- advanced exploration when needed

The lab remains available, but it is no longer the primary mental model for the platform.

## Primary Operator Loop

The primary control-plane loop is:

```text
Conversation -> Review objective -> Supervise run -> Interventions -> Insights -> Lab when needed
```

The usability gate for this loop is documented in `docs/usability-simplification-gate.md`.
Primary screens should show goals, recommendations, review decisions, risks, outcomes, and next actions before exposing implementation mechanisms.

The June 2026 language cleanup completed the first broad pass at this gate:
primary operator surfaces now prefer product terms such as evidence set,
outcome summary, linked work, recovery action, and change details over internal
runtime terms. Advanced/admin and lab surfaces may still expose implementation
detail when the operator intentionally opens them.

### `/`

Role: primary conversation workspace.

Describe a bounded product experiment objective. Choose the exact experiment if
asked, then review the objective, product, experiment, sequential plan and limits.
Confirming creates one governed run; it approves no action and completes no goal.
Continue in the same conversation or return through the saved conversation list.
Every action requires its own review in Runs or Interventions. Current progress
is a dated server snapshot; refresh it to observe new work. The immutable creation
receipt records the earlier decision and is also visible in Runs/Interventions.
Unsupported objectives and unavailable scope require correction or control-plane
setup. Advanced Lab remains available for deliberate deeper exploration.

Refreshing progress or confirming a command preserves the draft and verified
answer artifacts within the current conversation. Reopening restores saved
facts, evidence links and freshness from the original answer time; refreshing
progress does not turn historical evidence into a fresh answer. Older text-only
answers have no stored structured provenance to restore. Reopening starts with
the latest 500 messages; Load older messages restores earlier pages while keeping
recent evidence and current progress. Run creation requires an existing control
variant for the experiment baseline, rechecked at confirmation.

### `/inbox`

Role: attention queue.

Use it when the operator needs to know what requires attention now. Items should be grouped by urgency and risk, not only by creation time.
The top of the Inbox should also choose one clear first move so operators do not have to scan every queue before acting.

Primary questions:

- What is blocked?
- What failed?
- What needs review?
- What can safely wait?

### `/runs`

Role: execution supervision.

Use it to inspect active and recent agent execution. Runs should expose principal, harness, policy, registry, skills, tools, action state, timeline, receipts, and operator chat context.
The top of Runs should keep one start-here decision visible before detailed queue, timeline, and audit context.

The operator chat on this screen accepts free-form questions grounded in the
selected run. Its answer shows a snapshot digest, freshness, warnings, and
links to related records. A request to pause, resume, or cancel can create a reviewable,
time-limited proposal, but execution changes only after the operator presses
**Confirm pause**, **Confirm resume**, or **Confirm cancel**. Resume accepts only a paused run:
`plan_only` returns to `planned`, and `auto_execute_safe` returns to `running`.
It grants no approval or additional execution authority and invokes no capability.
Cancel makes a supported quiescent nonterminal run terminal as `canceled`.
The proposal explains that it cannot be resumed and that continued work requires
an authorized new run. Locks, executing actions, unreconciled effects, or failed
completion verification block this path and direct operators to recovery.
Cancellation preserves existing evidence, approvals, effects, and stopping
markers. Its receipt does not certify worker interruption or reverse effects.
The resulting receipt records that exact outcome and is linked to Interventions. Requests to approve or reject one pending action prepare an exact review proposal
with a separate confirmation. To retry one failed action, ask **Retry action 2**
or provide its exact action ID. Review the same-action inputs, intended effects
and warnings, then press **Confirm retry**. This creates one new proposed action
with a separate identity; it executes nothing and requires fresh approval.
Follow the receipt's exact **Approve action <new action ID>** instruction to
review that new action. Neither confirmation starts or resumes the run.
Only planned, running or paused runs without in-flight work are eligible.
Terminal runs require separately authorized new work. Committed source effects,
unresolved effects or incomplete evidence direct the operator to reconciliation.
The failed source remains visible. Retry success does not itself establish
workflow completion or resolve other failures and stopping conditions.
To record a committed effect whose outcome was lost locally, ask **Reconcile
action 2** or give its exact action ID. Review the original effect/approval,
frozen start and verified durable evidence, then press **Confirm reconciliation**.
This records the existing outcome and restores its action projection without
calling the provider, creating another effect, retrying or copying an approval.
The receipt distinguishes effect success, action status and recorded run status.
Paused, completed and canceled state stays preserved, including late outcomes;
this receipt alone does not certify objective completion. Live worker leases,
missing/corrupt/contradictory evidence and unverified legacy starts require direct
recovery inspection. If background recovery wins after preview, refresh the
proposal to acknowledge its existing verified success. Interventions shows the
same evidence/start/receipt identities after navigation and reload.

Selecting another run clears chat and pending proposal context so evidence
cannot bleed across runs. Normal signed-in browser sessions authenticate
through the same-origin web gateway; operators do not load a registry-write
credential to ask questions or confirm these bounded commands.
Pending pause/resume/cancel/action-review/retry/reconciliation proposals and completed receipts are reloaded from the durable,
run-scoped command ledger rather than retained only in browser conversation
memory. Runs shows the exact proposal and receipt identities and offers older
pages when the history exceeds the current page. Interventions fetches an
explicitly linked run even when it is outside the newest queue window and shows
the same proposal digest, receipt, and acknowledgement after navigation or
reload. Bounded queue reads label remaining command evidence as incomplete.

Primary questions:

- What is the agent doing?
- Why is it doing this?
- What has already happened?
- What is the next recommended action?
- Is the run safe to continue?

Ask **What did this run cost?** or **Show provider costs and token usage** to
read the host's provider observations. The answer reports recorded OpenRouter
account charges in credits and known included token counts, with request/effect
provenance in its snapshot. Missing usage and historical work are unknown, not
zero. Coverage excludes uninstrumented calls, other providers, conversation
calls and external/BYOK fees; a bounded view also identifies remaining records.
These observations neither authorize another action nor prove a hard spending
cap. The separate **Recorded estimates** budget card may omit provider charges
and can include estimates from action results.

An acceptance run can also show an immutable **predeclared OpenRouter ceiling**
and whether its budget evidence is declared or sealed. Enrollment requires a
fresh run and dedicated eligible key before the first action approval; see the
[operations procedure](deployment.md#approval-and-governed-effect-migrations).
Enrolled chat reads use host facts without an extra model-routing charge.
Missing or corrupted budget evidence does not enable that billable fallback.

Sealed evidence means recorded request charges reconcile with provider key
usage within the declared credit ceiling. A failed or canceled run can have
valid budget evidence while its objective remains unfinished. A seal prevents
additional enrolled requests; it neither approves work nor proves a hard
spending guarantee, complete external billing or Phase 2 completion. Unknown or
external BYOK charges remain blockers, not zero-cost success.

For protocol discovery actions, selected action detail shows provenance counts
so operators can distinguish live UCP Catalog Search, live ACP product-feed
retrieval, and local metadata fallback evidence.

### `/interventions`

Role: explicit human control.

Use it for approvals, rejects, retries, pauses, escalations, recovery proposals, and compensating actions. Risky or side-effectful work should surface here instead of being buried inside long timelines.
The top of Interventions should pick the single highest-priority human decision first, then show the full queue for review.

Primary questions:

- What decision is required?
- What is the risk?
- What changes if I approve or reject?
- Is there a safer recovery path?

### `/learnings`

Role: insights into what changed.

Use it to understand recent evidence, outcome movement, recurring failure modes, and recommended follow-up work. Detailed calibration, belief, memory, and audit mechanics should be available as explanation or advanced detail, not as the first thing the operator must understand.
The top of Insights should lead with one recommended follow-up before raw learning context.

Primary questions:

- What did the system learn?
- What changed since the last review?
- Which assumptions became stronger or weaker?
- What should the operator do next?

### `/lab`

Role: advanced bench.

Use it for exploratory, notebook-like work when the operator intentionally wants to drive the system directly. It can contain chat-led simulation, evidence, alignment, experiment, and validation entry points, but it should stay visually and conceptually secondary to the control plane.

Primary questions:

- What do I want to test manually?
- What evidence or simulation context do I need to inspect deeply?
- What exploratory workflow should later become agent-operated?

## Human And Agent Responsibilities

### Agent responsibilities

The agent should handle routine complexity:

- planning safe next steps
- selecting skills and tools
- generating or revising product representations
- requesting validation
- retrying with approved recovery strategies
- capturing receipts
- summarizing outcomes
- proposing next actions

### Human responsibilities

The human should handle judgment and accountability:

- approving risky or external-side-effect actions
- steering objectives
- reviewing uncertain recommendations
- deciding when to escalate or pause
- interpreting business implications
- changing policy, harness, or configuration posture

## Chat-Led, Not Chat-Only

Operator chat is the guidance layer. Structured UI is the execution truth layer.

Chat should help operators:

- explain selected runs
- summarize failures
- recommend next actions
- navigate to evidence or validation context
- draft recovery proposals
- translate technical outputs into business language

Chat should not silently mutate state. Any approval-worthy action must map to a visible structured state change and explicit confirmation path.

## Visual Design Rules

The current visual direction is documented in `docs/ui-style-direction.md`.

Use these rules when extending the UI:

- Use typography, spacing, and grid before adding more cards.
- Reserve bordered cards for selectable or actionable objects.
- Prefer flat sections, rows, tables, and lists for status and metadata.
- Keep badges quiet; use them to describe state, not as layout scaffolding.
- Avoid card-inside-card nesting unless the inner object is independently actionable.
- Align card and row widths within a section so the page does not look accidentally fragmented.

## Current Navigation Contract

Primary surfaces:

- Control Plane (`/`)
- Inbox (`/inbox`)
- Runs (`/runs`)
- Interventions (`/interventions`)
- Insights (`/learnings`)

Advanced lab surfaces:

- Lab (`/lab`)
- Alignment (`/alignment`)
- Evidence (`/evidence`)
- Simulation (`/simulation`)
- Experiments (`/experiments`)
- Validation (`/validation`)
- Overview (`/overview`)

Admin surface:

- Admin (`/admin`)

### Completion truth in Runs

The selected run's **Verified outcome** section is the completion authority.
Run status describes execution progress but must not be interpreted as proof
that the objective is complete. A green completion label appears only for a
current, verified `COMPLETE` decision. Stale, lagging, leading, corrupt, or
unavailable projections remain explicitly non-authoritative; older legacy runs
are labeled as not governed.

Eligible projection repair is an operator recovery action, not a reevaluation
or rerun. It requires a scoped access key held only in memory for the browser
tab and a second explicit confirmation. Conflicts refresh the authoritative
view before the operator decides whether to retry.

## Historical Guides

The older complete user guide and app workflow documents live under `docs/history/`. They are retained for context and rationale, but they describe the older lab-first product shape and should not be used as the current operator guide.

Use this document for current behavior, `docs/usability-simplification-gate.md`
for acceptance rules, and `docs/ui-control-plane-simplification-plan.md` only
for remaining UX roadmap.

Before the next major backend/platform slice, use `docs/user-testing-plan.md`
to validate whether new operators can complete the primary loop without
understanding internal runtime mechanics.

For a product-to-runtime map of the agents, skills, and tools behind the main platform verbs, use `docs/agent-capability-map.md`.


### Exact action review from the run conversation

An approve or reject request selects one pending proposed action. When several
are plausible, select the action offered by the run-bound review controls.
Review normalized inputs, intended effects, checklist and consequences, then
use the separate confirm button. Dismissal and conversational agreement alone
record no decision. Stale evidence requires a fresh review.

The receipt identifies the action, approval ID, decision sequence and envelope
digest in both Runs and Interventions. Approval does not execute an action or
start/resume its run. The worker still checks exact authorization at execution;
plan-only remains non-executing, and cancellation remains terminal. A recorded
approval decision does not certify a completed effect or objective.
