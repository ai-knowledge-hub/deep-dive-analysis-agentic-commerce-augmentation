# Phase 2 live operator pilot — 2026-10-24

Status: saved run recovered; Phase 2 exit gate remains incomplete.
The original blocked-pilot findings are retained below, followed by the recovery verification.

Tracking: [issue 172](https://github.com/ai-knowledge-hub/deep-dive-analysis-agentic-commerce-augmentation/issues/172).
Code: `d8298cf59187e25b335c0e5f953f7335eb4e7fc1` (merged PR 171).
This was a moderated internal pilot, not the full usability study.

## Scope and evidence

The operator used the production-built local conversation workspace with mock
authentication, a server-owned `mock-user-local` identity, tenant membership
`client-acme` / `operator`, and no platform-admin bypass. Local Clerk acceptance
was not demonstrated. Backend and worker explicitly used `runtime-path:./tmp/local.db`.

The human authorized the controlled experiment payload going to OpenRouter and
personally confirmed run creation and the first action in the browser. The
assistant prepared proposals and operated the worker; it did not confirm the
human approval. No runtime code or authority records were patched to advance work.

- Conversation: `bb922762-0253-4db3-abbc-d8d84bd448b0`.
- Run: `8b7b0a07-b1c1-4894-b722-75e019a913d4`.
- Experiment: `exp-road-framing`, Outcome framing test / Velocity Road Trainer.
- Objective: compare one retrieval-backed candidate with control and record
  synthetic validation evidence within the existing recorded-cost limit.
- Limits: 12 actions, one candidate evaluation, $5 recorded cost. Actual provider
  cost recording remains an existing gap; this is not proof of a hard $5 spend cap.
- First action: `c232f4c4-737d-457e-b773-d3e9486e470c`,
  `freeze_retrieval_protocol` with `retrieval_max_results=5`.
- Creation receipt: `b9e4998c-f777-4a95-ae31-cd2c8248a1f3`.
- Successful approval receipt: `9ef7e208-417f-481f-a6b4-64fee21520c1`.
- Effect: `4476d596-e9ac-445a-b33f-24dd9a99f1a6`.
- Effect receipt: `host-completion:4476d596-e9ac-445a-b33f-24dd9a99f1a6`.

Local evidence and a consistent SQLite backup are saved under the ignored
`runtime-path:./tmp/phase2-pilot-2026-10-24/` directory. Its `runtime-path:./tmp/phase2-pilot-2026-10-24/evidence-summary.json` omits raw
prompts and credentials. These local artifacts are not portable repository evidence.

## Findings

### P1 — idle worker polling invalidates human approval proposals

The scheduler ran every three seconds. The first confirmation returned HTTP 409
twice; no approval receipt or effect was committed. A read-only diagnostic showed
that the proposal's full snapshot digest differed while preflight still matched,
preflight remained allowed, and the event head was unchanged. The run heartbeat
and update timestamp had advanced.

`build_control_snapshot` includes the entire run in its authority digest
(`application/services/conversation/operator_control_snapshot.py:41`). Worker
steps acquire and heartbeat the run before checking for an approved action
(`application/services/agent_runtime/runtime/service.py:101`), and lock operations
update the run timestamps (`infrastructure/db/agent/agent_runs.py:553`). The
confirmation fence then rejects the changed snapshot.

After stopping polling and preparing the same action again, the human's second
confirmation committed successfully. This is executable evidence of interference
between the scheduler and the human review window. Preserve material authority
and in-flight-work fences while avoiding invalidation from idle lock bookkeeping;
verify the design under a running scheduler, not only sequential test calls.

### P1 — provider latency exceeds the lease, then recovery cannot replay evidence

The first effect started at `05:25:10.916984Z` and succeeded at
`05:26:01.867454Z`, about 51 seconds later. Default worker leases last 30 seconds.
The runtime heartbeats before execution and after completion synchronization,
with no renewal during the capability call
(`application/services/agent_runtime/runtime/service.py:111`, `:191`, `:289`,
`:307`). Task-result authority requires an unexpired lease
(`infrastructure/db/workflow/outcome_reads.py:354`).

The effect and action committed, but completion synchronization raised:

```text
OutcomeLedgerConflict: current durable task-attempt authority is unavailable
```

A single recovery tick acquired a fresh lease. It did not re-execute the effect,
but result synchronization failed with:

```text
OutcomeLedgerConflict: idempotency key was already used for another request
```

The coordinator records evidence before validating the result, using a stable
evidence identity but new `observed_at`, `valid_until` and `recorded_at` timestamps
on each synchronization (`application/services/workflow_outcomes/production.py:270`).
The first synchronization had persisted that evidence before lease validation
failed. Reconstruction then changes the request for the same evidence command.

Lease expiry must continue to fence stale workers. Add renewal/ownership handling
for slow provider calls and replay stable committed evidence during recovery;
prove recovery after a successful effect and failed result commit without another
provider invocation. Merely increasing the TTL would not close these boundaries.

### P1 — compatibility reader rejects receipts produced by workspace capabilities

During the recovery tick, compatibility projection raised:

```text
ValueError: successful effect receipt type is unsupported
```

The runtime emits `host-completion:` receipts for eight bounded workspace
capabilities (`application/services/agent_runtime/host_receipts.py:15`, `:46`).
The compatibility semantic validator only accepts `validation-job:` and
`lab-promotion:` receipts, then rejects all other types
(`infrastructure/db/workflow/semantic_validation.py:324`). Thus a valid host
effect prevents compatibility reconciliation independently of the lease failure.

Add exact provenance validation for the supported host receipt contract across
writer and reader boundaries. Do not accept arbitrary receipt prefixes or promote
caller-authored outputs into host evidence. The observed failure is executable
evidence; the decoder mismatch is confirmed by direct inspection.

### P2 — operator errors do not explain the blocking condition

The first approval failure displayed only `API error 409` because the browser
client discards the structured error (`web/lib/api/flow.ts:124`). After worker
exit, refreshing the workspace still showed `running` and offered action 2,
without surfacing the completion synchronization failure. The persisted run had
no `error_text`, although the worker process exited unsuccessfully.

Expose actionable conflict reasons and distinguish active execution from a
stopped worker with unreconciled results. Do not imply progress from run status
alone. These are observed operator outcomes, not inferred usability scores.

## Verified outcome and limits

- Run creation committed once, with all nine actions initially proposed and no
  effect executions before human action approval.
- Exactly one action approval committed. Exactly one effect succeeded.
- Five query snapshots were saved, with five candidates and source URLs each.
  URL presence is not independent verification of source truth or retrieval quality.
- Five research replay records identify `openrouter` / `openai/gpt-oss-120b`.
  Synthetic validation (action 6) was not reached.
- Action 1 is `executed`; actions 2–9 remain `proposed`. There are no accepted
  task results. The completion projection remains `incomplete` / `planned`,
  while the legacy run status is `running` and state is `battery_ready`.
- Continuous scheduling was stopped before refreshing the first approval.
  Subsequent execution used one worker tick and one recovery tick. Both workers
  exited; further approvals were stopped. No duplicate provider effect was run.
- Pause/resume, completion, cost evidence, real Clerk access and the broader
  usability study remain unverified. This pilot cannot satisfy Phase 2 acceptance.

## Next verification

Repair these runtime/reader boundaries with focused invariant tests before
resuming the saved run. Cover idle polling during human review, capability
latency beyond a lease, lease loss and competing ownership, failure between
evidence and result persistence, replay after restart, and exact host-receipt
projection. Recovery must consume the existing receipt without repeating action 1.
Then rerun the full operator journey with continuous scheduling and real Clerk
authentication, collect provider cost evidence, and conduct the remaining human
sessions. No code fix or new automated regression test was made during this pilot.

## Recovery follow-up — 2026-10-24

The original findings above describe the pre-fix pilot. Follow-up implementation
on `codex/phase2-pilot-recovery`:

- Review snapshots retain lifecycle, approval, action, evidence, registry,
  principal, membership and lock-token fences while excluding only run update,
  heartbeat and lock-clock bookkeeping. An actual live lock still rejects a
  confirmation. First publication of completion authority remains material.
- SQLite lease renewal uses an independent connection only while a capability is
  active. Renewal checks the exact token and an unexpired lease; an expired or
  replaced owner cannot revive it. Result validation still rechecks current
  durable ownership at commit. A late effect receipt is preserved separately
  from acceptance of a task result.
- Result recovery reads and verifies already committed evidence, compares its
  non-temporal scope and provenance with the current action, and reuses the
  original timestamps and digest. It never replaces the saved evidence to make
  an idempotency conflict disappear.
- Compatibility validates the closed domain-owned host capability set, frozen
  approved contract and binding, fulfilled approval, exact effect/action/receipt
  identity and canonical output hash. Validation-job and promotion verification
  remain separate. Unsupported host receipts do not become generic authority.
- Idle status reconciliation preserves a current governed completion projection
  rather than immediately making it stale through a legacy status write.
- Result synchronization failures remain recoverable and are recorded only by
  the current unexpired owner. The workspace displays that durable error, and
  confirmation errors retain the server's actionable reason.

### Surface and invariants

The bounded path reviewed was human/BFF proposal and confirmation -> approval
ledger -> scheduler/worker lease -> pre-effect single-use authorization ->
capability -> effect receipt and fulfillment -> evidence/result coordinator ->
completion projection -> compatibility reader -> workspace. Existing retry,
cancel, resume and exact-review tests were included as alternate control paths.
No new delegation, production write authority, schema migration, provider switch,
or completion criterion was introduced.

The enforced invariants are: material authority changes still invalidate review;
idle liveness changes do not; only a current unexpired owner accepts a result;
successful effects and evidence survive restart unchanged; recovery executes no
provider effect; receipts retain exact provenance; completion stays incomplete
until all requirements are independently satisfied; failures are visible without
turning a recorded success into a new retry authorization.

### Verification

- Initial focused runtime, review, lifecycle, worker, scheduler and semantic
  portfolio: 105 passed.
- Final recovery and conversational control portfolio, including the added
  ownership-loss case: 152 passed.
- Web verification: 59 files / 241 tests passed, plus lint, types, UI language,
  complexity and production build. An earlier invocation inherited pilot mock
  identity flags and failed identity assertions; the successful run used the
  normal test environment. The pilot build was then rebuilt explicitly in mock
  mode for the joint session.
- Lint, architecture, bloat and script-entrypoint checks passed. The runtime
  remains within its existing 400-line cap.
- Safety traceability passed (7 control actions, 28 unsafe control actions,
  16 controls); security traceability passed (10 assets, 11 boundaries,
  17 threats, 20 controls, 15 owned gaps). Existing implemented verification nodes
  executed; these changes do not certify planned distributed controls.
- Recovery rehearsal on a consistent copy of the actual pilot database passed
  with both runtime provider execution and socket connections forbidden. One
  existing result was accepted and compatibility became current; complete saved
  effect, evidence and snapshot rows plus provider replay inventory were
  unchanged. The worker executed zero actions.

The new focused portfolio covers two interrupted-result schedules, polling plus
live-lock admission, lease renewal beyond its TTL, expired and replaced owners,
slow capability execution through result acceptance, four action/receipt mutation
partitions, and user-visible error propagation. This is bounded verification of
the observed sequential path, not exhaustive concurrency, provider-quality,
cost-enforcement, Clerk, or usability acceptance evidence.

All five controlled implementation mutations were detected: reintroducing
heartbeat timestamps into the fence, disabling durable-evidence reuse, allowing
expired renewal, bypassing host-receipt verification, and delaying lease renewal
past the TTL (5/5 detected, restored after each isolated probe).

Recovery was then applied to the original saved database using the same
network-disabled worker path. It accepted exactly one existing task result,
advanced state to `retrieval_snapshots_ready`, and brought completion and semantic
compatibility projections current. The completion decision remains `incomplete`.
The complete effect/evidence/snapshot rows and provider replay inventory were
unchanged; zero capabilities executed. The effect inventory is still exactly one.
A consistent `runtime-path:./tmp/phase2-pilot-2026-10-24/before-recovery.sqlite` backup and `runtime-path:./tmp/phase2-pilot-2026-10-24/saved-run-recovery.json` are in
the local evidence directory. The API and mock-auth pilot build were restarted,
and continuous bounded scheduling resumed at the next individual approval.

### Action 2 — live baseline result

The operator verbally approved action 2. At inspection there was no durable
approval for it and the displayed proposal had expired. The assistant disclosed
this, refreshed the identical action/inputs and confirmed the operator's stated
approval. This is assisted confirmation evidence, not an unassisted usability
success. Approval receipt: `07584ddb-31b4-4034-ad46-51aca07b2f62`.

A single worker step executed `run_control_baseline` from 06:32:15.556283 to
06:37:20.289564 UTC (304.73 seconds). Lease renewals continued beyond the original
30-second TTL. The action is `executed`, its task result is `accepted`, and effect
`c220fcd5-c487-40c2-8a88-f85e5ef42dca` has durable receipt
`host-completion:c220fcd5-c487-40c2-8a88-f85e5ef42dca`. The effect inventory contains
exactly the original freeze action and this baseline action; actions 3–9 remain
proposed. No repeat of action 1 occurred.

Metric `e0c6d651-3970-45cd-84c3-f058c53e389a` records control variant
`exp-road-framing-control`, five competitive retrieval-backed runs, frozen
snapshot version 1, zero retrieval fallbacks, 0/5 wins, weighted win rate 0%,
and average target score 0.4014. Each query scored the target plus five frozen
competitors:

| Query intent | Target rank | Target score |
| --- | --- | --- |
| Daily training | 2/6 | 0.479 |
| Long-distance stability | 6/6 | 0.389 |
| Speed workouts | 6/6 | 0.351 |
| Beginner comfort | 4/6 | 0.378 |
| Marathon cushioning | 5/6 | 0.410 |

All five target scores are flagged low confidence. The metric has
`judge_provider_count=0` and no judge-consensus result. These are exploratory
screening scores, not independent judge agreement, customer outcomes, or proof
of commercial lift. The configured live provider path completed, but this alone
does not establish model quality. Local evidence files are `runtime-path:./tmp/phase2-pilot-2026-10-24/baseline-result.json`
and `runtime-path:./tmp/phase2-pilot-2026-10-24/after-baseline-authority.json` under the existing ignored pilot directory.

The completion projection is current, state `baseline_scored`, decision
`incomplete`, with seven remaining action-output requirements. A separate
compatibility read returned both `structure_and_event_ids_current=false` and
`governed_semantic_parity=false`; a normal projection refresh returned
`structural_drift`. Persisted status labels alone had still said current. No
stored digests or authority were overwritten to hide this finding. Evidence is
in `runtime-path:./tmp/phase2-pilot-2026-10-24/after-baseline-projection.json` and
`runtime-path:./tmp/phase2-pilot-2026-10-24/after-baseline-compatibility-refresh.json`. Compatibility needs investigation
before treating this pilot as passing or advancing it.

Additional UI findings during result review: the experiment page and chat answer
include 20 older experiment validation records (16 correct, four incorrect),
although this workflow's synthetic-validation action 6 is still proposed; those
records do not prove this run's validation. The experiment page's Back to chat
button routed to `/runs?...` and crashed with a `.map is not a function` client
error. Direct navigation restored the saved conversation. Its baseline response
exposes raw JSON and identifiers with horizontal overflow rather than a readable
result summary. These findings remain open; no later action was approved.

### Compatibility and result presentation follow-up

The drift was reproduced from the saved data: the immutable revision-1 task for
`run_control_baseline` contained only `experiment_id`, while first approval
normalized its executable payload by adding `retrieval_max_results=5`. The
compiler interpreted the changed input hash as a new graph. This was an input
normalization boundary problem, not a reason to rewrite a historical graph or
repeat a successful effect.

Compatibility now reconstructs historical plan inputs **in memory only** when
current inputs exactly equal normalization of the historical payload under the
workflow's immutable, fingerprint-verified registry release. It requires the
current action's exact input hash and approval binding, matching tenant,
workflow, action, capability, tool, effect and registry pins, plus independently
reconstructed approval event/command history. Actual input changes, missing or
substituted approval provenance, registry changes and tool changes still fail
closed. Both projection and read-time freshness use this reconstruction. The
same pure normalization rules are shared by the registry and compatibility;
execution continues using the exact normalized approved payload. Immutable task
rows, original input hashes, graph digest and approval history are preserved.

The result surface was traced through action outputs -> fulfilled effect and
accepted result -> exact metric reference -> server snapshot/facts -> chat and
experiment route. Chat now provides a readable run measurement summary only
for current accepted results with matching successful effect, receipt and output
hash. Older experiment metrics and validation facts explicitly identify their
historical scope. Run-context experiment URLs mount a separate read-only result
view, which selects the exact accepted action's metric and shows run validation
as pending until that run has an accepted validation action. The historical Lab
workspace is still available separately. Its existing size/complexity exceptions
moved with the unchanged legacy component; their thresholds were not raised.
Back to chat uses the existing owner-scoped workspace open operation, restoring
the saved conversation. Completion blocker rendering and overview counts now
support the actual host's categorized blocker object alongside older list
representations. Chat text wraps long identifiers and preserves paragraphs.

| Invariant | Independent observation / executable challenge |
| --- | --- |
| Historical graph bytes survive approved normalization | Original task input JSON/hash unchanged; original graph digest restored before and after effect |
| Real plan/provenance changes remain drift | Six changes: default value, experiment target, hash, approval anchor, registry pin, tool identity |
| Successful work is never repeated by recovery | Reopened worker with capability execution forbidden; two effects/results and all source inventories unchanged |
| A result belongs to the selected run | Exact accepted action/metric reference, matching effect scope/receipt/hash; eight invalid read partitions withheld |
| Historical validation cannot certify this run | Newer unrelated metric plus historical validation; readable answer retains 0/5 baseline and pending validation |
| Browser state cannot cross scope or imply fresh authority | Delayed tenant response discarded; stale/unaccepted measurement withheld; categorized host blockers render; incomplete route cannot mount history |

The final result-scope portfolio has 17 passing tests (including six invalid
normalization cases and eight invalid result-read partitions). The runtime,
compatibility and conversation portfolio passed 80 tests after the final backend
changes; a separate approval, validation-linkage, worker and scheduler portfolio
passed 119 tests. The earlier broader creation/recovery portfolio passed 121.
These portfolios overlap and are not summed as unique coverage.

Three controlled harmful implementation changes were detected and restored:
unconditional historical-input restoration, replacing the exact metric lookup
with any metric for the variant, and treating a stale completion view as current
(3/3). The first metric mutation initially survived because fixture timestamps
tied; the test was strengthened with an explicitly newer unrelated metric, then
the same harmful change was detected. This establishes the bounded regression
oracle rather than relying on ordering luck.

Both a consistent copy and the original `runtime-path:./tmp/local.db` were then resumed through
normal composition with runtime capability execution and socket connections
forbidden. Each executed zero capabilities. The original run remains `running`
at `baseline_scored`, with current completion (`incomplete`), current structure
and event parity, and current governed semantic parity. Full rows stayed
unchanged for two effect executions, two evidence records, two accepted results,
five frozen snapshots, five experiment runs, four metric records, 28 provider
replays, nine immutable plan tasks and six approval events. Actions 3–9 remain
proposed. Evidence: `runtime-path:./tmp/phase2-pilot-2026-10-24/before-drift-fix.sqlite`, `runtime-path:./tmp/phase2-pilot-2026-10-24/resume-rehearsal.json`,
`runtime-path:./tmp/phase2-pilot-2026-10-24/resume-original.json`, and `runtime-path:./tmp/phase2-pilot-2026-10-24/drift-mutations.json` in the ignored local pilot
folder. No raw database or local signing configuration is committed.

The local production pilot was rebuilt with its explicit `client-acme` tenant,
non-admin mock identity, and localhost API address. This retains the previously
noted Clerk, spend-accounting, independent-judge and Phase 2 acceptance limits.

Browser verification found that the existing workspace `open` operation
intentionally creates a separate conversation. The result view now explicitly
requests `reuse_existing`; the server rechecks current access and resolves only
the requesting human's tenant/run-bound workspace, preferring the creation
conversation and validating its session binding. The default open behavior stays
available. Two added backend tests cover repeated return without new rows, a
second authorized human receiving only their own conversation, and revoked
membership. The BFF forwards only an explicit boolean reuse request. The
creation/private-history/result portfolio passed 84 tests after this addition.

Final repository checks passed: lint, architecture (depth 9 within the existing
limit), bloat, script entrypoints, safety traceability and security traceability,
plus `git diff --check`. Final web verification passed 61 files / 255 tests,
lint, strict types, UI language, complexity and production build. The local
mock-auth pilot build also passed. The live result screen shows the exact 0/5,
0.4014 baseline and pending run validation; the run inspector renders its
categorized blockers with two executed actions and seven remaining results.
The result's Back to chat button was verified to restore the original
`bb922762-0253-4db3-abbc-d8d84bd448b0` conversation.

A fresh read-only question in the original live conversation also produced the
new readable baseline summary, pending run validation and incomplete objective,
with the next action still 3. Screenshot `phase2-restored-run.png` was saved in
the task's visualization directory. Historical messages were preserved rather
than rewritten. Final source-row comparison against the pre-fix backup again
confirmed unchanged effects, evidence and accepted results for actions 1 and 2;
`runtime-path:./tmp/phase2-pilot-2026-10-24/final-saved-run-status.json` records current compatibility and seven proposed
remaining actions. The full backend test suite was not run; the focused
portfolios and required repository gates above are the verification obtained.

### Action 3 review

Prepared the exact `seed_hypotheses` approval proposal for
`f423f542-909a-43eb-86a6-e6991aeecfd4`, with sole input
`experiment_id=exp-road-framing` and declared effect
`create_experiment_hypotheses`. Snapshot version 1 already has four draft
hypotheses from baseline execution. Direct inspection confirms this capability
reads saved baseline simulations and returns early from seeding when hypotheses
already exist; it does not rerun retrieval or baseline scoring or invoke an LLM.
The pre-action inventory was saved as `runtime-path:./tmp/phase2-pilot-2026-10-24/before-action3.json` (two completed
effects, four hypotheses, five baseline runs, four metrics, five snapshots).
Human confirmation of action 3 is pending; no approval or execution is inferred
from opening its review proposal.

The drafts refer to advanced cushioning, gel/impact protection, price clarity,
and long-session comfort. Current target-product records support responsive
cushioning, a breathable upper, stable heel and long-distance use; they do not
establish gel technology or a price. These remain exploratory hypotheses, not
verified target-product claims. Candidate generation must not turn unsupported
competitor features into factual target copy.


## Phase 2 acceptance prerequisite — 2026-11-28

The checkpoint cleanup and dependency alignment preserved the recovery and
result-scope implementation. Review of the canonical plan and open issue 172
confirmed that the unfinished work is Phase 2 acceptance, with actual provider
usage/cost evidence still missing. No Phase 3 workflow kernel was started.

Migration 064 and the host transport now retain append-only OpenRouter request
starts and observations for already-authorized sequential effects. Starts are
durable before dispatch and require exact scope and current lease ownership.
Settlements retain provider request/model identity, native account credits,
known token counts, request hash and effect linkage even when content parsing,
capability processing, persistence acknowledgement or later result acceptance
fails. Missing usage remains unknown; settlement replay cannot duplicate a
charge, including reuse across workflows in the same tenant.

The conversation answers cost questions from server-owned facts and includes
scoped, bounded observations in its snapshot. Provider charges are separate
from existing recorded USD estimates and cannot authorize work or certify
completion. The Runs estimate card explains that provider charges may be
unmeasured. Native credits are not silently converted to USD, and upstream/BYOK
charges are retained separately rather than double-counted in router totals.

Coverage is limited to instrumented OpenRouter calls inside approved actions.
Historical work, other providers, conversation calls, embeddings and external
fees remain potentially unmeasured. This does not prove the strict provider
budget required by issue 172 or implement SEC-16 reservations. No live-provider
acceptance run, saved-run mutation, human confirmation or historical fee backfill was
performed for this increment; the earlier action 3 review remains preserved.

Focused evidence lives in `tests/modules/test_provider_usage_transport.py` and
`tests/modules/test_provider_usage_runtime.py`, covering valid paid/free
requests, malformed/missing fees, decimal precision, scope and ownership
substitution, failure around request/settlement commits, duplicate/concurrent
settlement, restart, late observations, immutable rows, bounded reads, secret
minimization, corrupted evidence and read-only cost answers. Automated
verification does not replace a Clerk-backed live objective or the 5–7-session
operator study.

Verification on the completed local increment:

- The full backend suite passed: **1,814 passed, 1 skipped**, including 70 new
  accounting tests. The existing skipped test requires a Google API key and
  manual execution. Provider credentials were blanked only in the verification
  subprocess; `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` avoided an optional
  embedding-model download and exercised the existing unavailable-provider
  fallback. Local configuration and the active environment were not changed.
- `make web-verify` passed: **255 tests**, lint, type checking, UI language and
  complexity checks, and the production build. A preview test that exceeded its
  existing five-second timeout during competing verification passed unchanged
  both separately and in the final full web gate.
- Requirements export alignment, lint, architecture, bloat, script entrypoints,
  documentation, safety traceability, security traceability and whitespace
  checks passed. Plain SQLite upgrade paths passed after hash validation moved
  into the new insert trigger; deployed migrations were not edited.
- **5/5** selected semantic mutations were detected in disposable source copies.
  Tests exercised **5/5** modeled scope substitutions, **2/2** lease-loss
  schedules and **4/4** request/settlement commit fault points. The separate
  provider-ID `REPLACE` regression failed before its guard fix and passed after.
  These fractions describe this bounded test model, not full platform coverage.
- The real synthetic-validation capability was exercised through approval,
  dispatch, result storage and its governed receipt, mocking only provider HTTP.
  No automated result establishes live billing accuracy or a hard budget cap.
- All **62** initial modified/untracked checkpoint files were preserved:
  **56** remained byte-identical and **6** retained their complete original
  contents with additions only. Existing dependency and UI migration changes
  were retained. Migration 064 was applied only to disposable test databases;
  normal rollout still requires it before the matching API and workers.

## Predeclared provider-budget evidence — 2026-11-28

Issue 172 requires a budget declared before provider work and a recorded
within-budget outcome. The new opt-in evidence path fixes a native
OpenRouter-credit ceiling and dedicated credential fingerprint for a fresh
governed run before its first action approval. It does not reinterpret the
existing $5 recorded-output estimate as measured provider cost.

A separate read-only inspection of the configured key returned **blocked**:
the runtime and validation share an uncapped key with prior router and external
BYOK usage, and BYOK is excluded from its limit. Two metadata captures showed
unchanged limits and usage. No inference, provider key mutation, saved-pilot
control action, human approval or historical fee backfill was performed. The
5-credit inspection threshold was a reference, not a live budget declaration.
The earlier action 3 approval remains pending.

Migration 065 adds immutable declarations, request checkpoints and sealed
outcomes, with nullable fields preserving existing migration-064 request rows.
Before each enrolled OpenRouter dispatch, fresh metadata for the exact key must
commit with its request start under current effect and lease scope. Unknown,
pending, mismatched, exhausted, resetting or BYOK evidence blocks further
enrolled requests. Reserved keys cannot be used by other governed runs, and a
declaration cannot claim a key already present in another run's request ledger,
including an in-flight request whose provider usage is still zero.

Enrolled chat reads use host facts without optional billable model routing.
Unavailable budget evidence cannot restore that fallback. The current
alternative model and Gemini embedding paths are blocked inside an enrolled
effect; supported local/keyword fallback remains available. Existing action
approvals, effects, result receipts, completion authority and beta exclusions
are preserved.

A seal requires terminal, quiescent work, resolved effects, complete bounded
request/checkpoint membership and reconciliation with the same provider key's
usage. Both recorded totals must be within the exact ceiling. The fixed
1e-9-credit counter tolerance never permits an overrun. A failed or canceled
run can have valid budget evidence while its objective remains incomplete.
Sealing prevents later enrolled requests; `hard_spend_cap_certified` and
`phase2_exit_certified` remain false. Provider cap snapshots do not establish
zero possible overspend or verify external invoices. SEC-16/SC-07 reservations
and the Phase 3 kernel remain planned.

The trusted operations entrypoint is `scripts.ops.provider_budget_evidence`.
It can inspect, declare, show or seal evidence without executing work, granting
approval, changing a provider key or applying migrations. See the
[deployment procedure](../deployment.md#approval-and-governed-effect-migrations).
Live acceptance still needs an explicitly chosen ceiling, an unused capped key
in an isolated workspace without upstream BYOK credentials, a fresh run, the
real non-admin Clerk journey and the operator study. Zero historical BYOK usage
alone does not prove that future routing cannot use upstream credentials.

Verification of the frozen implementation:

- **1,897 backend tests passed, 1 existing manual Google-key test skipped**.
  Provider credentials were blanked in verification subprocesses, with
  `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`; no local secrets or active
  environment installation were changed. Python/SQL source hashes remained
  unchanged throughout the final gate and full-suite pass.
- **83 new budget-evidence tests** passed, including a real synthetic-validation
  capability with only provider HTTP mocked and an applied-064 upgrade through
  a plain SQLite connection. Historical usage bytes and old writer behavior
  remain compatible for unenrolled runs.
- **9/9** selected semantic mutations were detected in disposable source copies,
  including coordinated unknown-charge and credential-binding downgrades,
  uncovered model/chat billing, old start-writer bypass, premature sealing,
  cross-run key reuse and declaration during another run's in-flight request.
- **6/6** modeled pre/post commit fault points were exercised across declaration,
  request/checkpoint start and outcome sealing. Three interference schedules
  cover competing declarations, competing requests and declaration after
  another run's request start. Valid neighboring tenant/run records test scope
  substitution independently of missing-object errors. These are bounded
  portfolio measurements, not full platform-control certification.
- Requirements alignment, lint, architecture, bloat, script entrypoints,
  documentation, safety traceability, security traceability and whitespace
  checks passed. No frontend source changed in this increment; the web gate
  was not repeated.
- All **78** initial modified/untracked checkpoint files remain present:
  **66** are byte-identical and **12** have intentional budget-evidence updates.
  Existing dependency manifests, UI migration files, migration 064 and unrelated
  runtime/receipt work are unchanged. An isolated budget-only diff and scratch
  verification evidence were kept outside tracked source. Migration 065 was
  exercised only against disposable test databases during this work; normal
  rollout remains a separate operation.


## Credit-only acceptance policy and fresh run — 2026-12-01

The dedicated acceptance key was created through OpenRouter's dashboard with a
5-credit lifetime limit, no reset and zero router/BYOK usage. Its create/edit
forms did not expose the BYOK-inclusion flag. The key's metadata reports that
flag as false. This describes how BYOK is counted; it does not mean upstream
provider keys are configured. The operator confirmed that no separate provider
keys were added in this OpenRouter workspace. This is operator attestation, not
an independent provider-side routing proof.

An explicit `--credit-only` option now records a separate v2 declaration and
outcome with `budget_policy=openrouter_credits_only` and
`external_provider_cost_covered=false`. Existing v1 records and the default
policy retain the BYOK-inclusion requirement. The selected policy cannot change
through declaration replay or a seal-time option. Old readers reject v2 rather
than downgrade it; the existing append-only migration 065 tables retain both
versions without rewriting historical evidence.

Both policies still require an unused dedicated capped non-resetting key,
matching request fingerprints, current scoped checkpoints and known non-BYOK
charges. Nonzero BYOK counters block before dispatch. Any BYOK or unknown request
observation blocks later dispatch and a final outcome. Request totals and the
provider counter must reconcile within the exact declared ceiling. Credit-only
evidence does not prevent a first provider-side BYOK route, bound an upstream
invoice, or guarantee zero overspend. No management credential was obtained and
no provider settings were changed.

The operator signed in through real Clerk with the existing tenant `operator`
role and explicitly confirmed creation through Home. The isolated database now
contains fresh run `ac83b98e-2097-43a3-9416-95e654e38edb`, conversation
`99f28ea3-bf96-4a5d-b143-addaa2e39599`, and creation receipt
`7aa8b9ff-2d2b-4df6-8218-efec317d1951`. Its initial state was `planned`, with all
nine actions `proposed`, no effects and no provider requests. The original pilot
is not advanced by this setup.

The isolated API remains without provider credentials. A private execution
configuration selects this run, the project-local key file, both OpenRouter
credential roles and one governed step per invocation. No worker is started by
enrollment; the runtime still requires each exact human action approval.
Supplying the key only to that scoped worker avoids uninstrumented API/chat
calls consuming its zero baseline. Direct OpenAI access is outside this run's
budget and remains disabled.

Verification covers 18 new credit-only cases, with 101 focused budget tests
passing. Six isolated semantic mutations were detected: removal of the legacy
flag gate, BYOK counter gate, BYOK receipt gate or policy replay binding;
coercion of policy field types; and a false claim of external cost coverage.
These are bounded evidence for this policy, not SC-07/SEC-16 reservations,
provider billing certification or Phase 2 exit.

Enrollment completed after verification: the fresh run has an immutable v2
5-credit declaration with zero initial router/BYOK usage. The scoped reader and
the real Clerk-backed conversation both show the declaration and its credit-only
coverage; it remains visible after reload. A probe using the preserved old v1
reader rejects the v2 record. All nine actions remain proposed, with zero
effects and zero provider requests. The API still has no provider credentials;
only a future explicitly scoped worker receives the project-local key.

Final verification: **1,915 backend tests passed, 1 skipped** with the virtual
environment interpreter, paid-provider credentials disabled and model downloads
offline. All applicable dependency, lint, architecture, bloat, entrypoint,
safety/security traceability, documentation and diff gates passed. The focused
budget portfolio passed **101 tests** and detected **6/6 semantic mutations**.
No frontend source changed in this increment, so the frontend gate was not
repeated; the real Clerk/BFF/API/read-model flow was checked in the browser.
An initial test discovery attempt encountered the duplicate runtime test
snapshot; that copy was retained in a hidden checkpoint directory. A later
launcher mistakenly resolved the venv interpreter to the system interpreter,
causing two subprocess dependency failures; the final complete venv run above
passed. The initial sandboxed dependency check hit uv's macOS configuration
panic; the same read-only gate passed outside the sandbox.

Of the 89 protected ongoing-change files, 79 remain byte-identical and 10 have
intentional policy, test-fixture or documentation updates. One new credit-only
test file was added. The original pilot database hash is unchanged. Local
enrollment metadata, source hashes, the pre-enrollment database backup,
verification logs and the scoped execution configuration remain under the
ignored `runtime-path:./tmp/phase2-acceptance-2026-11-28/` directory. No commit, push or Phase 2
exit certification was performed.

## Terra session acceptance preparation — 2026-12-01

The operator connected OpenRouter through the RAM-only OAuth flow and selected
GPT-6.1 Terra with a 5-credit ceiling. The earlier acceptance run keeps its
immutable dedicated-key declaration and is not rebound. A separate trusted local
fixture copies the same product's five enabled queries and baseline control into
experiment `3d8bcf9d-79a0-446e-aeb8-cd8a7e21ce5b`, with its own battery and fresh
retrieval-protocol state. All earlier experiment and workflow records remain
unchanged. Fixture preparation is operational test setup; it does not add new
experiment creation to the chat capability surface.

Home prepared conversation `832a4ce2-4875-44a4-9d25-aae61246e990` with an exact
nine-action proposal pinning the connected Terra model, a distinct session-key
fingerprint, the 5-credit ceiling and one candidate evaluation. The validation
step carries the same model pin. Run creation still awaits the operator's exact
confirmation; no action approval, provider request or effect was made by this
preparation. Subsequent execution must use the same API process and live session,
with native credit-only enrollment and separate human approval for every action.

Focused session, pilot recovery, provider-usage runtime and credit-only budget
checks passed **110 tests**. Requirements alignment, lint, architecture, bloat,
script entrypoints, safety/security traceability, documentation and diff checks
passed. No frontend implementation changed, so the web gate was not repeated.
The live Clerk-backed Home proposal displays the reviewed model and credit
ceiling. All 985 checkpoint source files were present and byte-identical before
this evidence append. A consistent database backup and scoped setup metadata are
retained under the ignored Terra acceptance directory. Live objective execution
and the Phase 2 exit gate remain pending.

The operator subsequently confirmed the Terra proposal in Home. Run
`f27aab77-1447-4817-b0d2-edd2d3fe6191` was created and enrolled with an immutable
v2 credit-only 5-credit declaration matching the reviewed session fingerprint.
Its initial metadata records zero router/BYOK usage, a 5-credit limit and no
reset. The browser's Verify credit budget control succeeded. Creation receipt,
proposal scope, model pin and native budget binding were independently checked
in persisted records; the original acceptance records remain unchanged.

The first action `233d6330-6dfb-40b6-8f5b-c91d8a69b9f3` is
`freeze_retrieval_protocol`, scoped to the Terra experiment with
`retrieval_max_results=5`. Home prepared its exact approval proposal, listing
retrieval-snapshot creation and experiment-state update as intended effects.
The action remains proposed: no human action confirmation or execution was
performed by preparation. All nine Terra actions remain proposed, with zero
provider requests. Live inference, outcome sealing, complete objective evidence
and the Phase 2 exit gate remain pending.

### First Terra action verification — 2026-12-01

The operator subsequently confirmed the exact first-action approval. The
authenticated UI executed `freeze_retrieval_protocol` once, producing effect
`202fd8ae-1240-424e-a475-c0a8b9dc78eb` and its matching host-completion receipt.
Independent receipt reconstruction verified the fulfilled approval binding,
action identity and output hash; the native task result is accepted. Five
version-1 retrieval snapshots cover the five enabled queries, and the action is
recorded as executed. The remaining eight actions are still proposed.

**Live retrieval acceptance failed.** Each snapshot contains one fallback
candidate describing research as unavailable because the OpenRouter API key is
missing, with no source URL. There were zero recorded provider requests.
`infrastructure/llm/research_agent.py` checks the static environment key before
calling the model, even with an active RAM-only session credential. The
experiment runner then promotes fallback insights into retrieval candidates and
freezes them. A receipt-valid execution therefore does not establish valid
retrieval evidence or successful Terra inference.

An isolated, network-free diagnostic reproduced both failures with a synthetic
session context: model callbacks were never invoked, and the unavailable
summary became a candidate. The focused pilot recovery, provider usage,
research parsing and session connection suites passed **94 tests**; their
passing result does not cover this live integration failure. The diagnostic,
pre-action database backup and verification report are retained under
`runtime-path:./tmp/terra-phase2-acceptance-2026-12-01/`.

The immutable 5-credit declaration remains unchanged. No baseline action,
retry, outcome sealing or further paid execution was attempted. The original
acceptance run retains all nine proposed actions, and the original pilot
database hash is unchanged. All 985 checkpoint source files were checked;
only this operational report differs. Earlier registry activation changes
preceded this action and remain unchanged. The executed action and its invalid
snapshots are preserved for diagnosis. Session-aware research and rejection of
unavailable fallback evidence need correction, followed by a governed recovery
decision, before advancing this run. Phase 2 acceptance remains incomplete.

### Session research correction and recovery preparation — 2026-12-01

Research and confidence generation now select the same effective provider as
the model gateway: an active session selects OpenRouter regardless of machine
defaults. They no longer require an environment key for that session. The
existing credential resolver, exact model binding, pre-dispatch revocation
check and native budget checks remain authoritative; settings and cached
platform credentials are never overwritten with session secrets.

The experiment retrieval boundary rejects fallback/unavailable summaries,
missing or unsafe source URLs, failed tool results and model-error insights.
Every enabled query must have valid candidates before any new snapshot is
written. Frozen readers validate every retained candidate and query coverage;
they reject invalid or incomplete history without refreshing it. Baseline
validation occurs before changing experiment status. The source requirement
checks an HTTP(S) URL and excludes embedded credentials; it does not certify
that a model-supplied URL exists or independently verifies the product claim.

The affected surface is the operator/API/worker capability path through
`ExperimentRunner`, the shared research gateway and session-scoped OpenRouter
transport, plus direct experiment execution and historical snapshot reuse.
Snapshot creation and protocol freezing are the local commit points; approval,
effect and budget admission remain in the existing runtime. Snapshot writes
are still separate repository commits: the new staging prevents partial writes
from research/validation failure, not all storage/process failures. Such a
post-start failure retains the existing uncertain-effect recovery behavior.

The bounded new portfolio exercises 12 real-capability session cases (three
machine defaults crossed with valid products, unavailable output, revocation
between requests and an exhausted cap) and 25 retrieval cases. These cover
eight malformed/unavailable candidate shapes, failed model/tool evidence, six
persisted-payload mutations, three later-query failures, six invalid-history
freeze/baseline combinations and valid-history replay. Provider transport alone
is mocked in the session cases. Four isolated semantic mutations were detected:
restoring the static-key gate, accepting fallback sources, trusting historical
snapshots and writing before validation. Initial mutation collection failed
because the isolated copy lacked the intent-taxonomy fixture; after including
the fixture all four mutations produced the intended assertion failures.

Both freeze reuse and baseline checks were run against the actual invalid
Terra snapshot records and rejected them, with no
research/provider request or change to the protected records. The original
successful effect, approval fulfillment and accepted result remain historical
facts; none is rewritten as a failure or used to authorize a retry. The current
same-action retry contract blocks committed successful effects, so safe recovery
uses a separate experiment and fresh human-reviewed run.

A trusted local fixture now prepares experiment
`546ab5dd-7af2-4e55-8dee-3cac78b52834` (Terra session recovery — 2026-12-01),
with five copied query definitions and a fresh control variant. Its protocol
version is zero and it contains no snapshots, run, copied approval, result or
provider request. Transaction-time checks verified that every prior database
row was retained unchanged. The original acceptance run and first Terra run
retain their immutable 5-credit declarations and zero provider requests.
Backups, fixture scope, mutation logs and read-rejection evidence are retained
under the ignored `runtime-path:./tmp/terra-session-recovery-2026-12-01/` directory.

The recovery budget must remain 5 credits under the same explicit credit-only
policy. Reusing the old connection for another run is forbidden by enrollment:
recovery requires a fresh RAM-only OpenRouter connection, the Terra model,
reviewed creation, native enrollment and separate first-action approval.
Preparation grants no execution authority and performs no live inference.
Phase 2 acceptance and broader planned safety/security controls remain open.

Final verification passed **1,995 backend tests, 1 skipped**, including **154
focused tests**. Requirements alignment, lint, architecture, bloat, script
entrypoints, safety/security traceability, documentation and diff checks passed.
The sandboxed requirements check encountered uv's known macOS configuration
panic; the same read-only gate passed outside the sandbox. No frontend source
changed, so the web gate was not repeated.

The three corrected backend files were copied into the isolated demo source,
verified byte-for-byte and loaded by restarting only its API. The sandbox could
not signal the existing scoped process; the restart succeeded outside the
sandbox after verifying its PID and working directory. Platform provider keys
remain disabled, and the old RAM connection was discarded. Real Clerk-backed
browser verification shows the prior run and receipts intact, paid work stopped
because the session is unavailable, and AI providers open with a 5-credit limit.
No recovery run or budget enrollment has yet been created. A final comparison
preserved all prior database records, allowing only the principal activity
timestamp refresh; the original pilot database hash remains unchanged.

The operator subsequently reconnected OpenRouter. GPT-6.1 Terra was selected
in AI providers under the verified 5-credit connection, ending by 23:23:19 on
2026-12-01. A separate recovery conversation
`c03ce2aa-9ac1-4836-9fbe-0e6870c62d12` now holds exact creation proposal
`5b5661e4-4849-4f34-b88b-fc2d3bbab0d5`, targeting only the clean recovery
experiment. Persisted scope, proposal digest, nine-action membership, model,
5-credit binding, one-candidate limit and required individual human approvals
were checked. The proposal awaits explicit creation confirmation; no recovery
run, budget enrollment, snapshot or provider request exists yet. Both earlier
runs and their declarations remain unchanged. The authenticated workspace read
refreshes principal activity metadata; it changes no run authority or history.
No implementation source changed during this preparation.

The operator confirmed recovery creation, producing run
`53544279-c112-4d6c-afb9-c8a4cfdbf55e` and receipt
`eaf6c2ae-e7c6-40bb-a3c3-09213d3b7893`. The run is enrolled with an immutable
v2 credit-only 5-credit declaration matching its reviewed fresh session
fingerprint. Initial key evidence has limit 5, no reset and zero router/BYOK
usage. The browser's credit-budget verification succeeded. The saved creation
receipt, proposal, model binding and declaration hashes were checked against
persisted records; the fingerprint belongs to this run alone.

First action `91cbd930-a6b6-49d0-90df-dfe108961278` prepares
`freeze_retrieval_protocol` for the clean recovery experiment with
`retrieval_max_results=5`. Its exact approval proposal is ready for human
confirmation. All nine actions remain proposed, with zero effects, provider
requests or retrieval snapshots. Both earlier runs, budgets and evidence are
preserved, as is the original pilot database hash. Verification metadata is
retained in `runtime-path:./tmp/terra-session-recovery-2026-12-01/recovery-first-action-preflight.json`.
No implementation source changed; live inference and Phase 2 acceptance remain
pending.

### First recovery execution — 2026-12-01

After the operator confirmed the exact first-action approval, the authenticated
UI invoked action `91cbd930-a6b6-49d0-90df-dfe108961278` once. Its session
credential reached OpenRouter with both requested and observed model
openai/gpt-6.1-terra. One settled request records **0.004575 OpenRouter
credits**, `is_byok=false`, and no unknown charge. The immutable 5-credit
declaration is unchanged; no terminal budget outcome was sealed.

The action **failed** the retrieval-evidence requirement. Replay summaries
record five insights from the paid research response, followed by an unavailable
research attempt without a further recorded provider dispatch. No raw response
or inner research failure reason is retained, so the latter failure cannot be
attributed conclusively to provider output, budget-counter reconciliation or
another research dependency. A budget recheck failure is a hypothesis, not a
verified diagnosis. Diagnostics must preserve that distinction before recovery.

The staging guard saved zero retrieval snapshots and left protocol version
zero. All eight later actions remain proposed. Effect
`97f4e9c1-ccd8-4637-951e-1aa4735838cb` is uncertain with
`capability_value_error`; there is no successful effect receipt or accepted
task result. The UI reports the failed run and retrieval error. No retry,
reconciliation, new run, approval or baseline execution was attempted.

The preservation comparison retained 1,956 prior records, excluding ordinary
principal activity metadata, and verified both earlier runs and the original
pilot database hash. Ongoing implementation files remain unchanged. The
pre-action backup and scoped result report are retained under
`runtime-path:./tmp/terra-session-recovery-2026-12-01/`. The relevant session, real research,
retrieval, provider-usage and pilot-recovery suites passed **129 tests**.
This demonstrates live session transport and rejection of unavailable evidence;
it does not establish successful retrieval or Phase 2 acceptance.

### Counter rechecks and retained research failures — 2026-12-02

The exact December 1 inner error cannot be reconstructed: its message and
stage were not retained. No historical record is amended to assign a cause.
An offline reproduction through the real session, capability, research,
OpenRouter client and SQLite accounting path nevertheless demonstrated a
specific failure mechanism. After one settled paid response, a same-key usage
counter below the recorded charge blocks the confidence request and the next
research request. Research converted the exceptions to unavailable summaries,
and the runner exposed only a generic retrieval-quality error. A provider
counter above known charges produces the same old public symptom. Neither
experiment proves which condition occurred in the historical run.

The fix distinguishes a pending lower counter from higher unaccounted usage.
Only the pending case permits up to three additional metadata/admission checks,
with 0.25, 0.75 and 1.5 seconds of bounded backoff. Policy, fresh same-key
metadata, transaction-time admission and session access are rechecked. These
are read/admission retries before dispatch; the paid request remains outside
the loop. A successful admission writes one request and one budget checkpoint.
Failed admissions roll back. Revocation during a wait blocks another metadata
read as well as dispatch, and cached platform credentials cannot substitute.

All existing key-cap, reset, expiry, BYOK, unknown-charge, integrity, membership,
lease and policy requirements remain. The 5-credit ceiling and the existing
counter tolerance are unchanged. Higher unaccounted usage, exhausted caps,
malformed/unavailable metadata, missing charges and unrelated admission errors
do not receive counter-lag retries. A counter that never reconciles remains
blocked; terminal sealing still requires the original reconciliation rules.
This adds neither hierarchical reservations nor hard-spend certification.

Research now retains closed failure stage/code diagnostics in its replay and
returned bundle. The experiment runner propagates those codes and converts
unexpected research-dependency failure to a safe explicit error rather than
an empty bundle. Raw exception bodies, keys and headers are excluded. A failed
primary research request skips the confidence model request entirely. Optional
confidence failure remains visible without invalidating already grounded
primary research. Existing snapshot staging and fallback rejection remain;
failed work still cannot become a successful effect or accepted result.

The surface is the existing approved-effect/lease path into research and the
shared OpenRouter transport, including validation callers of that transport.
The paid POST, durable request-start commit, charge settlement, staged snapshot
writes and effect receipt are distinct boundaries. A read recheck grants no
new approval, action, effect identity, budget or retry authority. Immutable
declarations, old receipts and uncertain effects retain their existing readers
and recovery rules; no migration or historical replay rewrite is needed.

The bounded new portfolio has 25 cases: three real-path counter schedules,
13 transport/admission schedules, and nine diagnostic/dependency cases. It
covers catch-up, persistent lag, excess usage, retry exhaustion, policy changes,
metadata failure, revocation, post-dispatch failure, skipped confidence work,
malformed diagnostics and secret-bearing exceptions. The catch-up oracle checks
two valid snapshots, four paid test dispatches, four durable starts/checkpoints
and a 0.5-credit total under the unchanged 5-credit declaration. Provider
transport and time are synthetic; no paid live probe is part of verification.

All existing runs remain stopped or in their prior state. No live inference,
new approval, retry, reconciliation, budget seal or recovery run is authorized
by this fix. Checkpoints, the unchanged acceptance database backup and offline
verification logs are retained under `runtime-path:./tmp/research-failure-fix-2026-12-02/`.
The remaining Phase 2 live acceptance gate is still open.

Final verification passed **2,020 backend tests, 1 skipped**, including **278
focused tests**. Six of six isolated semantic mutations were detected: removal
of metadata rechecks, retrying nonpending errors, dropped failure provenance,
raw exception disclosure, confidence requests after primary failure and widened
counter tolerance. Requirements alignment, lint, architecture, bloat, script
entrypoints, safety/security traceability, documentation and diff gates passed.
The sandboxed requirements gate encountered uv's known macOS configuration
panic; its identical read-only invocation passed outside the sandbox. No
frontend source changed, so the web gate was not repeated.

Eight backend files were loaded into the isolated demo API after retaining its
prior source and checking byte equality. The scoped API restart passed its
non-inference OpenAPI health check with ambient provider credentials disabled.
All **2,093 existing database records remain exactly unchanged**, including the
three 5-credit declarations, single recorded recovery charge and prior
uncertain effect. No live provider request, new run or recovery command was
made. Unrelated files from the 988-file source checkpoint and the original pilot
database hash are preserved. The fix is ready for a separately governed live
recovery decision; it does not authorize replay of the uncertain action.

### Full-workflow rehearsal before the next live attempt — 2026-12-02

The next acceptance increment adds
`tests/modules/test_phase2_full_session_journey.py`. It creates a fresh
session-bound supervised run in an isolated test database and executes all nine
actual capability handlers. Model transport, key metadata and the external
embedding provider are synthetic. Research, ranking, gap analysis, hypotheses,
variant generation, validation persistence, belief/decision updates,
recommendation, approvals, effect receipts and completion governance retain
their production implementations. Unexpected external network requests fail
the test. This is an offline integration rehearsal, not live-model quality or
Clerk browser acceptance.

The successful case checks five valid snapshots immediately after freeze,
five baseline and five candidate measurements bound to the frozen version,
one generated candidate without generator fallback, one completed validation
job pinned to the reviewed model, a saved recommendation, nine succeeded
effects and accepted results, independently reconstructed host receipts, and
an authoritative completion decision that survives reopening storage.
Each action requires its own exact approval. Idle polling cannot dispatch work;
duplicate step requests cannot dispatch again. A separate terminal native
budget seal reconciles the synthetic request charges under the unchanged
5-credit declaration and explicitly does not certify the Phase 2 exit.

Two additional schedules inject a validation transport failure or an exhausted
key before validation. Both preserve the five preceding accepted actions and
snapshots, retain the uncertain failed effect, leave the three later actions
proposed, reject another step, and avoid an unearned recommendation/completion.
The transport-failure charge remains unknown; exhaustion dispatches no further
model request. These three schedules do not replace the existing concurrency,
revocation, scope, receipt and recovery portfolios.

A new trusted local fixture, experiment
`7f5594d7-33f4-4e4b-a188-1153afcb1287` (Phase 2 supervised acceptance —
2026-12-02), copies only the five query definitions and control into a clean
scope. It has protocol version zero, no snapshots and no run, approval or
provider request. All prior rows were retained unchanged. Every earlier run,
5-credit declaration and uncertain effect remains in its original state.
Setup and preservation evidence are retained under
`runtime-path:./tmp/phase2-rehearsal-2026-12-02/`.

The old session has expired. The next live attempt requires a fresh RAM-only
OpenRouter connection with the 5-credit ceiling, explicit Terra selection,
reviewed creation for this clean experiment, native enrollment and separate
approval of the first action. Fixture preparation grants none of those
permissions and performs no inference. No production capability or UI feature
was added by this increment; Phase 2 acceptance remains open.

Verification passed the **three new journey schedules** and a **107-test
related portfolio**. Two isolated mutations were detected: a receipt-shaped
freeze result without snapshot writes, and dispatch without a durable request
start. Lint, architecture, bloat, script entrypoints, safety/security
traceability, documentation and diff checks passed. Production and frontend
source and dependency manifests are unchanged, so the full backend, web and
requirements gates were not repeated; the prior full baseline remains 2,020
passed and 1 skipped. All 2,093 prior acceptance records are preserved, with
only eight new fixture rows added. The original pilot database hash is unchanged
and zero live provider requests were made.
