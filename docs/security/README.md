# Security Analysis

Saved outcome reads reuse the private workspace's current human/tenant access
checks and the scoped operator snapshot. The response whitelists measurement
and accounting fields, exposes no provider credential or generated recommendation
as authority, and suppresses cross-scope or concurrently changed summaries.
`tests/modules/test_workspace_outcome.py` covers these boundaries. No new public
endpoint, signing audience or execution permission is added; existing control
statuses remain unchanged.

Status: current
Last updated: 2026-10-11

Saved-run receipt closure is a trusted host operation scoped to an existing
tenant/run, not a public or agent-callable approval path. It retains action,
attempt, input/output, approval, effect, result and receipt identity checks at
the final commit. Criteria schema 1.1 makes historical freshness explicit and
hashed; old criteria remain unchanged. Renewal verification checks the exact
two-approval command and rejects coherently substituted bindings. See ADR 0002,
`tests/modules/test_saved_run_closure.py` and
`tests/modules/test_approval_renewal_semantics.py`. No broader security control
is promoted by this fix.

The Phase 1 agent-workflow security baseline has three synchronized artifacts:

- `agent-workflow-threat-model-v1.md` explains the boundary, assets,
  adversaries, trust boundaries, threat scenarios, controls, security
  invariants, beta decisions, and response expectations.
- `security-controls-v1.yaml` is the normative, JSON-compatible YAML catalog of
  assets, boundaries, threats, controls, detections, verification tests, and
  owned implementation gaps.
- `domain/security/contract_v1.py` is the immutable schema-v1 authority for all
  17 threat closure requirements and mandatory blocked runtime capability,
  tool, effect, gate, control, and verification tuples. The catalog and runtime
  policy are validated projections of this contract.

Run:

```bash
make security-traceability-check
```

The gate pins the exact schema-v1 ID set; resolves local and STPA safety
references; rejects missing asset, boundary, control, detection, verification,
or open-gap coverage; enforces structured beta capability exclusions for
exposed critical threats; pins minimum closure evidence for every threat and the
closure approval authority; cross-checks concrete blocked capability, tool,
effect, gate, control, and verification identifiers against the exhaustive
executable registry policy; and executes the exact pytest nodes claimed by
implemented verifications. Runtime admission and pre-effect policy consume the
domain contract directly. Releasing a schema-v1 block requires implemented
prerequisites and a new versioned contract rather than an in-place projection
edit.

SEC-06/SVT-06 are implemented for the current sequential runtime. Governed
effects require the canonical approval ID and envelope digest, exact binding
revalidation at admission, and a transactional single-use authorization commit
immediately before the capability call. The durable effect record distinguishes
started, uncertain, and succeeded outcomes and links the final receipt to
approval fulfillment and the compatibility action projection. SEC-16 remains
planned, so production publishing and write-capable dynamic delegation remain
blocked by the immutable beta release contract.

Saved-run access renewal uses a separate signed provider-session operation and
an immutable, expiring human review (migration 070). It preserves the creating
human and original provider/model/budget, checks current membership and the
current verified login of the owning human, and revalidates the full private
control snapshot under the final write lock. It creates no action approval,
execution lease or effect.
Both checkpoint recovery and between-action connection grants share a latest
accepted-access projection. SQL request gates require that exact grant; older
writers cannot bypass renewal or reuse a superseded key. The focused executable
portfolio is `tests/modules/test_provider_connection_renewal.py`. Existing beta
exclusions and planned global reservation controls are unchanged.

Migration 071 adds approval-refresh operations to the existing body-bound
`provider-session.v1` audience. The current creating human and tenant role are
required, even for receipt replay. An immutable ten-minute proposal binds the
exact expired approval, action, completion evidence, registry and saved work;
confirmation rechecks these under one write lock. It expires old authority and
requests new authority without granting approval, dispatching a model call or
changing budget/access grants. Started/uncertain effects, recorded provider
work, terminal completion, sealed budgets and changed scope fail closed. The
focused portfolio is `tests/modules/test_approval_expiry_recovery.py`; these
supplementary checks change no broader security control status.

Approval refresh checks membership and role in the run's tenant. Human principal
identities are global; visiting another authorized tenant may update their last
registered tenant and must not change authority over an existing run. The
storage guard does not use that registry field as membership authority.

The Phase 2.1 operator gateway accepts normal browser traffic only through the
same-origin Clerk/mock-authenticated web BFF. The BFF replaces request identity
and creates a short-lived server assertion bound to tenant, user, and exact run;
its read-only signing secret never reaches the browser and cannot mint agent or
write authority. Phase 2.2 uses a different command-only secret and assertion
audience for one exact pause, resume, or cancel proposal; it binds the command type,
proposal ID and digest as
well as tenant, human, run, expiry, and nonce. Reusing the read assertion cannot
cross that boundary. Direct API clients require a signed human bearer token. Body
tenant/user selectors must match verified claims; membership and the fixed
read scope are then checked. Sessions are bound
to one authorized run and cannot be carried across run or tenant boundaries.
Retrieved execution content and user questions are treated as untrusted data:
the model may return only a closed intent and existing server-created fact IDs,
while raw generated prose is never exposed as fact or authority. Mandatory
intent facts, typed provenance, evidence completeness states—including missing,
unavailable, and contradictory linked validation jobs—and resolved source links
are server-owned. Client-supplied lifecycle, revision, cursor, and completion
claims are rejected. Explanation remains isolated from execution; only the
closed pause, resume, and cancel intents may create non-mutating proposals, and only explicit
confirmation reaches the existing command service. Stale or substituted
proposal scope fails closed, the full evidence digest is reconstructed under
the final write lock, and exact retries return one immutable receipt. A
tenant-and-run-scoped authenticated read projection verifies and exposes the
immutable proposal and receipt to both Runs and Interventions without trusting
browser conversation memory. Its run-bound opaque cursor is rejected outside
the originating tenant and run, and every bounded page reports total and
remaining evidence so authorization-safe pagination cannot masquerade as a
complete audit history.
Resume uses a distinct v2 contract restricted to paused runs and supported
existing modes. Membership and active-human checks, full private control-state
hashing, and live registry/preflight checks share the final commit lock. Resume
does not manufacture action approval or broaden capability, policy, budget, or
mode authority. Additive migration 057 preserves historical pause identities
and digests while mixed history remains tenant/run scoped.
Governed validation completion records its verified job link atomically with
the effect receipt. Compatibility reads of the older output-only shape require
the exact tenant, action, approval, effect-execution, idempotency, and receipt
provenance; an output value alone cannot introduce operator evidence.
Recovery actions carry a prior validation job only as non-authoritative source
context. They begin with no result link, preventing a stale source job from
blocking or being mistaken for the retry's separately authorized effect.

Phase 2.3b uses a distinct v3 cancel contract with the same authenticated exact
proposal boundary and final locked authority check. Cancellation grants no
capability or effect authority, retains prior approvals/evidence, and rejects
in-flight or unreconciled work. Migration 058 preserves v1/v2 evidence while
adding immutable v3 history. Terminal cancellation receipts do not close the
planned worker-interruption and late-worker controls.

Confirmed cancellation can additionally abandon a proven quiescent retrieval
checkpoint wait after its provider session or action approval expires. The
separate current human cancellation authority remains mandatory. Exact wait,
effect and saved-response membership are rechecked under the commit lock;
active leases, consumed waits, corrupt/unsettled evidence, retrieval writes and
unrelated unresolved effects block the exception. The original approval and
paid evidence remain intact; the effect remains unresolved. See
`tests/modules/test_checkpoint_review_regressions.py`. Broader control statuses
are unchanged.

Migration 069 adds an exact proposal/confirmation boundary for retrieval
checkpoint reauthorization, using the same-origin provider BFF assertion bound
to Clerk login, tenant, operation and complete request body. A fresh grant is
an immutable overlay; expiry alone is renewable, while revoked/superseded
approval, source/registry changes, missing paid receipts, leases and unrelated
effects still block. Replacement keys retain the model, wait for the previous
native key expiry, and receive only the unused credit allowance. Credentials
remain RAM-only. Explicit time-bounded connections survive UI detachment until
their unchanged provider/one-hour deadline or authenticated disconnect. Tenant
switch and logout clear local access. A fresh Clerk login by the same currently
authorized human in that tenant can restore the exact live retained connection;
another user or tenant cannot. Current membership, role, active-principal and
signed operation/body/login assertions remain required. Restoration changes no
key, binding, deadline, budget, approval or paid-response evidence. Pending OAuth
callbacks remain pinned to the initiating login and PKCE state, while overlapping
account authorizations cannot replace a live retained connection. New-login
disconnect is effective for that account's retained access; legacy page-session
connections keep their original exact-login isolation. See
`tests/modules/test_provider_connection_signin_restore.py`.
The runtime requires the signed provider handler's verified connection owner
before leasing or continuing any session-connected run, closing compatibility
step/command/tick and scheduler bypasses without trusting body identity fields.
Legacy connections retain unload/idle revocation. Status failures are unknown
access, not revocation; stale replies cannot undo an explicit disconnect.
`tests/modules/test_time_bounded_provider_connections.py` covers lifetime,
ownership, native expiry, saved-response reuse and budget denial. The original
creation/approval/budget records are not rewritten and replacement keys cannot
fund another scope. See `tests/modules/test_provider_reauthorization.py` and
the browser navigation regression in `web/e2e/control-plane.spec.ts`.

Research context exposes only scoped product identity, description and an
explicit metadata allowlist; arbitrary catalog metadata stays out of prompts.
New checkpoints verify the product context before requests and final snapshot
commit. Catalog text remains supplied, untrusted data rather than authority or
verified evidence. Legacy checkpoint prompts remain unchanged. See
`tests/modules/test_contextual_research.py` for boundary and leakage probes.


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

Phase 2.5b reconciliation adds a schema-v4 assertion in the separate
`operator-reconciliation-api` audience, bound to exact human, tenant, run,
action, effect execution and proposal digest. Current membership and active
human checks precede replay and are repeated under the commit lock. Supplied
outputs and model-selected mutation intent grant no authority. The supplementary
[reconciliation verification](../debug/2026-10-06-conversational-reconciliation-verification.md)
covers substitution, evidence scope and replay/rollback; schema-v1 SVT
verification references remain unchanged.

Phase 2.6 private workspace sessions bind authenticated human and tenant before
execution. A separate operator-run-creation-api assertion binds exact session,
proposal and digest; read signing authority cannot create runs. Current human,
role and write scopes are checked again under the final creation lock. Exact
replay checks current access; another same-tenant human cannot read private
transcripts or confirm the proposal. Authorized run readers can inspect the
immutable creation decision through the existing run command reader, without
private transcript access. Scope, policy and materialised plan drift reject
creation before release. Supplementary substitution and rollback evidence is in
[the workspace report](../debug/2026-10-11-conversation-workspace-verification.md);
schema-v1 verification membership is unchanged.

Legacy conversation listing excludes operator sessions before pagination;
legacy transcript, message/stream, goal, research and delete routes reject them
before reads or writes. Durable workspace membership protects sessions even
when their state marker is missing. Deploy these guards on every API replica
before enabling private workspaces; rollback must retain the guards.

Human principal IDs are global; their recorded tenant is not membership
authority. Current requested-tenant membership and role checks authorize
workspace access while registry status/type checks remain mandatory. Non-human
principals retain registered tenant binding. Older history pages retain the same
owner/tenant boundary. See the
[2026-10-13 rereview evidence](../debug/2026-10-13-conversation-workspace-rereview.md).

Phase 2 provider-usage observations retain exact tenant/run/action/effect scope
and immutable request hashes. Only the host transport reads top-level provider
accounting metadata; model content cannot attest charges. Records contain
bounded identities, counts and charges, excluding prompts, generated content,
authorization headers and raw error bodies. OpenRouter HTTP exception text also
omits the raw provider body. Current lease ownership is checked before each
instrumented request; late accounting is observation only, not renewed authority.
Scoped readers verify observation hashes, distinguish pending/unknown charges,
and expose bounded coverage. SEC-13, SEC-16 and SEC-18 remain planned at their
broader platform boundaries; these local tests do not certify centralized
redaction, hierarchical budgets, complete billing capture or global audit
integrity.

Opt-in budget acceptance binds an immutable fresh-run declaration to a dedicated
credential fingerprint. Provider metadata comes from a fixed HTTPS endpoint
without redirects, with bounded parsing and an exact whitelist; key values,
labels, prompts and raw error bodies are not evidence. Enrolled starts require
a fresh same-key checkpoint under the existing exact effect/lease scope. Old
OpenRouter start writers cannot omit that checkpoint, and a key cannot be bound
to two runs. Every declaration, checkpoint and outcome rejects replacement as
well as updates/deletion. The reserved credential is rejected on other governed
runs, including unenrolled runs, at both the Python and SQL request boundaries.
Scoped readers revalidate hashes, relationships and
sealed usage membership. Enrolled chat routing and the current uncovered paid
model/embedding paths fail closed. This is local trusted operations tooling,
not a model-callable capability, new approval audience or public mutation API.
SEC-16/SC-07 reservations, complete external billing, global audit integrity and
Phase 2 exit remain unverified; broader control statuses do not change.

Explicit credit-only declarations use a separate immutable v2 policy and leave
v1's BYOK-inclusion requirement unchanged. The provider's flag is preserved as
metadata, not treated as routing authority. Nonzero BYOK counters, BYOK/unknown
request observations, policy substitution and changed credential scope fail
closed. Credit-only records explicitly exclude external provider invoices and
do not certify prevention of a first BYOK route. Workspace isolation is an
operational prerequisite, not inferred from zero historical usage. Legacy
readers reject v2 declarations. No management credential is needed or granted;
SEC-16 and the other broader control statuses remain unchanged.

The OpenRouter session demo adds a separate `provider-session.v1` BFF audience,
bound to current Clerk human, tenant, login session, operation and body hash.
OAuth PKCE/state and raw provider credentials remain in API RAM. Browser/Next
receive only public metadata and an exact revocation-only capability. New runs
pin reviewed provider/model/ceiling/fingerprint against immutable creation;
live scoped access and the native budget remain prerequisites for execution.
The first slice is single-process and cannot recover credentials after restart.
See [session verification and limits](../debug/2026-12-01-session-provider-verification.md).
This supplementary evidence changes no broader security control status.
