# Safety Analysis

The saved outcome handoff is an observation-only projection of canonical
completion, receipt-linked screening measurements and bounded provider charges.
A second snapshot fence suppresses changed results. Unknown charges and
unverified completion stay explicit, and suggested follow-up grants no execution
authority. `tests/modules/test_workspace_outcome.py` and the workspace frontend
portfolio exercise these presentation boundaries; broader control statuses
and human-usability gates are unchanged.

Sequential completion policy v2 distinguishes historical action proof from
current external facts through versioned criteria freshness (ADR 0002).
Receipt-only saved-run closure verifies the full completed set under one write
lock, appends completion authority, and cannot execute work or refresh product
facts. Stopped work, active/unknown ownership and incomplete receipts fail
closed; faults roll back policy and lifecycle writes together. See
`tests/modules/test_saved_run_closure.py` and
`tests/modules/test_completion_freshness_basis.py`. Existing broader control
statuses and beta exclusions are unchanged.

The supplementary [OpenRouter session connection review](../debug/2026-12-01-session-provider-verification.md)
records ephemeral credential lifetime, immutable reviewed model/budget binding,
exact-action execution and disconnect races. Connection grants no action
approval, and disconnection reverses no already dispatched effect. Existing
beta exclusions, reservation gaps and broader control statuses remain unchanged.

Explicit time-bounded demo connections retain access through review pauses and
reloads and fresh verified sign-ins by the same human in the same tenant,
without renewing provider expiry, action approval or budget. Unknown connection
status blocks UI execution and
offers observation-only recovery; it never repeats inference or erases a paid
checkpoint. Legacy retention is not silently upgraded. The focused portfolio
is `tests/modules/test_time_bounded_provider_connections.py`; existing pre-dispatch
disconnect race tests exercise both policies. API restart still loses all keys.
`tests/modules/test_provider_connection_signin_restore.py` covers restoration
without new provider calls or authority, overlapping OAuth completion, explicit
disconnect and same-effect checkpoint continuation under the original budget.

Migration 070 adds separately confirmed model-access renewal between quiescent
actions. It preserves recorded work and aggregate spending; confirmation grants
no action approval and leaves a paused run paused. Unresolved effects and
executing actions must use their existing recovery paths. Expired unconfirmed
action reviews can be refreshed in the saved conversation; actual approval
expiry and revocation remain enforced at execution. The focused regression
portfolio is `tests/modules/test_provider_connection_renewal.py`; this does not
certify durable secrets, autonomous approval or the planned distributed kernel.

Migration 071 treats pre-effect approval expiry as a wait with a new human
request, preserving expired authority and completed work. A separately confirmed
repair of the earlier expiry failure projection requires the original denial,
an incomplete nonterminal completion record, quiescence and no action effect or
provider request. It does not revive a terminal workflow or authorize execution.
`tests/modules/test_approval_expiry_recovery.py` exercises admission/pre-effect
expiry, preservation of a paid prefix, separate approval/resume, competing
confirmations and rollback on audit/receipt faults. Broader control statuses
remain unchanged.

Status: current
Last updated: 2026-10-11

The Phase 1 safety baseline has two synchronized artifacts:

- `stpa-workflow-control-analysis-v1.md` explains the system boundary, control
  structure, losses, hazards, process models, unsafe interactions, causal
  scenarios, and constraints.
- `safety-controls-v1.yaml` is the normative, JSON-compatible YAML traceability
  catalog used by CI.

Run:

```bash
make safety-traceability-check
```

The gate pins the complete required schema-v1 identifier set and rejects silent
coverage deletion, duplicate or unresolved identifiers, missing STPA
categories, unmapped hazards or unsafe control actions, and planned controls
without ownership. Implemented controls require exact pytest node identifiers,
and the gate executes those nodes before passing.

CTRL-03/VT-03 now certify exact approval for the current sequential runtime:
admission and the atomic pre-effect commit revalidate tenant, principal, action,
effect identity and versions, payload, evidence, authority, revision, registry,
harness, policy, expiry, revocation, and supersession. Single-use effect state
and receipt-linked fulfillment make revocation races, retries, and uncertain
outcomes explicit without claiming the broader task-attempt, compensation, or
parallel-workflow controls that remain planned.

Phase 2.1 keeps explanation outside the control path: run lifecycle status
cannot be used as completion evidence, stale snapshots are marked after a
second authority-fence read, and conversation state is excluded from workflow
replay. Phase 2.2 adds one closed control action, pause, as an immutable proposal
followed by a separate human confirmation. Exact scope, revision, snapshot,
event head, governing pins, preflight, expiry, idempotency, audit events, and
receipt are host-owned; the final run/event/receipt outcome is atomic. The
complete snapshot and preflight are reconstructed again after the final SQLite
write lock is acquired, preventing an action, approval, effect, validation, or
completion-projection change from crossing the confirmation boundary. The
receipt explicitly limits its acknowledgement to the control-plane pause.
Worker and external-operation propagation remains uncertified and SEC-17 stays
planned, avoiding a false claim that the broader stop hazard is closed.

Phase 2.3a adds paused-only conversational resume eligibility using a distinct
immutable v2 proposal and explicit confirmation. Under the same final write
lock, the host rechecks full control state and live preflight. Active execution,
started or uncertain effects, and unrelated stopping conditions block resume.
Only the recorded operator-pause marker may be cleared. The sequential mode
mapping preserves plan-only non-execution, approvals, budgets, policy, attempts,
and committed effects. The atomic receipt records eligibility and exact status;
worker continuation and external propagation remain uncertified.

Phase 2.3b adds terminal conversational cancellation of quiescent nonterminal
runs. Successful completion verification and full control-state revalidation
under the final write lock are required. Executing actions and started or
uncertain effects block admission. Existing stops and evidence remain intact;
status, audits, workflow projection, and receipt commit atomically. The receipt
certifies control-plane cancellation only. Worker interruption, propagation,
and compensation remain outside this slice; SEC-17 remains planned.

A paid-response retrieval wait may be abandoned by confirmed cancellation only
after proving it unconsumed, fully settled, free of retrieval writes and leases,
and free of unrelated unresolved work. Fresh human confirmation rechecks that
proof under the write lock; the abandoned action becomes failed and its effect
remains uncertain, with paid evidence preserved. This is neither interruption
of in-flight work nor certified completion. Regression evidence is in
`tests/modules/test_checkpoint_review_regressions.py`; control statuses are unchanged.

Checkpoint reauthorization is a separate human decision, never an automatic
approval extension. Migration 069 preserves the original effect/approval and
paid prefix, rechecks quiescence and exact authority under the commit lock,
and permits only missing requests under the remaining original credit budget.
Tests in `tests/modules/test_provider_reauthorization.py` exercise expired
authority, key replacement, duplicate/concurrent decisions and changed evidence.
This remains a bounded retrieval recovery slice, not generalized interruption,
failed-effect retry, a reservation kernel or a certified hard spend cap.

New contextual research pins product data before dispatch and final commit,
retains unknown buyer constraints, and skips optional confidence spending on an
explicitly empty product result. v1 paid checkpoints retain their old request
format. `tests/modules/test_contextual_research.py` exercises context drift at
three boundaries, legacy replay and empty-evidence cost handling. No source or
approval gate is relaxed by the sequential workspace controls.


Phase 2.4a adds exact conversational approve/reject review for one pending action.
Preparation cannot mutate authority. Explicit confirmation binds the action,
decision and durable proposal; read and lifecycle assertions do not suffice.
Live human access and full private state are revalidated under the final lock.
The approval ledger and conversational receipt commit together, including the
required audit/workflow projections. Existing requested approval bindings must
still match current action/evidence/authority. Confirmation executes nothing;
the existing worker pre-effect, revocation, policy, budget and single-use checks
remain authoritative. Terminal cancellation blocks new decisions, while exact
historical receipts remain replayable to currently authorized humans. This slice
does not upgrade planned distributed controls or change beta exclusions.


Phase 2.5a adds exact same-action retry proposals for one failed action on a
quiescent nonterminal sequential run. A separate schema-v3 retry assertion binds
human, tenant, run, source action, strategy, proposal and digest; read, lifecycle
and action-review assertions cannot confirm it. Under the final write lock the
host rechecks access, verified completion, full private state, registry, policy,
harness, linked evidence and budgets. Committed source-family effects and
unresolved run effects block admission. The new proposed action has a separate
under-lock sequence, retry ordinal and effect identity, no copied approval or
result link, and requires fresh approval. Child creation, human audits, workflow
projections and immutable v5 receipt commit together; commit failure rolls back
all pending writes. Exact replay checks current access before new eligibility.

The effect-start transaction also rechecks the complete related retry family
under its write lock. Started, uncertain and succeeded related effects block
preapproved siblings before any reservation or provider call. Immutable v5
receipt relationships survive rewritten action keys; legacy retry identities
remain fenced. Exact effect replay requests reconciliation, and independent
actions with identical inputs keep their separate approvals and effects.

A verified receipt holds only its source failure while the exact child is
proposed, approved or executing. Reconciliation checks the observed action set under the final
write lock before projecting status; unrelated failures and stopping conditions remain effective.
A finished or rejected child releases the hold. The failed source and required
completion membership are unchanged, so successful retry is not workflow
completion. Migration 061 preserves v1-v4 evidence and readers, with separate
v5 history views. All workers must receive the receipt hold and pre-effect family fence before
enabling the new UI. Existing beta
exclusions, distributed cancellation/attempt controls and broader recovery
remain unchanged; planned controls are not certified by this slice.

Supplementary retry evidence, admission boundaries, failure-space coverage and
rollout limits are recorded in
[the issue 164 verification report](../debug/2026-10-05-conversational-retry-verification.md).

Conversational reconciliation (Phase 2.5b, issue 166) supplements CTRL-03/VT-03
with exact schema-v4 human/effect authority, frozen evidence verification under
the final lock, one transaction for all required records, immutable v6 replay,
late-outcome preservation and rollback/final-commit fault tests. See
[verification and admission matrix](../debug/2026-10-06-conversational-reconciliation-verification.md).
Effect success does not grant another provider call or certify objective
completion. Existing beta exclusions remain unchanged.

Phase 2.6 conversation creation freezes one existing sequential objective and
requires a separate exact confirmation. The final owned lock rechecks authority,
scope, harness/policy and materialised plan. Creation, compatibility/completion
and attempt governance, binding, audit and receipt compose atomically; failed
writes or commits leave no runnable orphan or pending transaction. All nine
actions still require individual human approval. Historical creation is separate
from effect success and verified completion in every operator view. Supplemental
fault, schedule and worker evidence is recorded in the
[workspace verification](../debug/2026-10-11-conversation-workspace-verification.md).
Existing controls retain their certified boundaries; this is not distributed
workflow or live-provider acceptance.

The conversation harness stops on global action/cost exhaustion while the
one-candidate limit remains enforced at candidate execution admission and
reservation. Validation and recommendation remain eligible afterward. Its eight
bounded local capabilities commit trusted host completion receipts under exact
approval; validation and high-risk effects retain independent provenance
verification. Caller-authored local outputs cannot resolve an uncertain effect.
Completion snapshot identity includes the exact contract and graph revision so
approval input canonicalization cannot reuse another contract's snapshot.

Conversation creation now requires a control variant recognized by the existing
baseline capability. Its selected record is pinned in the reviewed scope and
rechecked under the final creation lock; deletion, loss of control identity or
replacement rejects confirmation. Supplemental prerequisite and real capability
selection evidence is recorded in the
[2026-10-13 rereview report](../debug/2026-10-13-conversation-workspace-rereview.md).

Phase 2 provider-charge observations supplement CA-05 feedback and SC-13 without
certifying SC-07 resource reservations. The host binds each OpenRouter request
to an already-authorized effect and a live lease before dispatch. Its append-only
usage observation survives later capability failure or lost ownership, but
cannot authorize another request, accept a task result or establish completion.
Unknown charges are never zero; observed credits and USD output estimates are
separate. Hard spend caps and complete provider coverage remain unverified.
The focused transport/runtime portfolios are
`tests/modules/test_provider_usage_transport.py` and
`tests/modules/test_provider_usage_runtime.py`; catalog control statuses remain
unchanged.

Predeclared OpenRouter budget evidence adds a fresh-run declaration, current
same-key cap feedback before each enrolled dispatch, unknown-charge blocking
and a quiescent terminal audit. Request/checkpoint writes share one durable
transaction; a committed start without a returned charge stays unresolved.
An exact ceiling and provider counter must reconcile before a seal, and counter
rounding tolerance never permits an overrun. Enrolled chat reads and uncovered
paid model/embedding paths cannot silently spend outside the key evidence.
These tests supplement CA-05 feedback and SC-13, not SC-07 hierarchical
reservations or a guarantee of zero overspend. A budget outcome does not grant
approval, accept a task result, certify completion or close Phase 2. The
portfolios are `tests/modules/test_provider_budget_evidence.py`,
`tests/modules/test_provider_budget_transport.py` and
`tests/modules/test_provider_budget_migration.py`; catalog statuses are unchanged.

The explicit v2 credit-only policy does not require BYOK inclusion in the key
limit; the default v1 policy still does. Both reject nonzero BYOK counters,
BYOK/unknown request charges and non-reconciling totals. v2 fixes its narrower
coverage in the immutable declaration and outcome and cannot be selected at
seal time. It certifies neither BYOK routing prevention nor external invoice
limits: acceptance requires a workspace without separate provider keys. Tests
in `tests/modules/test_provider_budget_credit_only.py` supplement these existing
feedback controls without certifying SC-07 reservations or a hard spending cap.
