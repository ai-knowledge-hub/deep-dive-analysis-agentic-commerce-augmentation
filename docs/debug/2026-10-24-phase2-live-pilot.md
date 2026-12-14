# Phase 2 live operator pilot and recovery

Status: bounded operational evidence; Phase 2 acceptance remains incomplete.
Recorded through: 2026-12-02. This record does not assert current live-server state.
Tracking: [issue 172](https://github.com/ai-knowledge-hub/deep-dive-analysis-agentic-commerce-augmentation/issues/172).
Initial baseline: `d8298cf59187e25b335c0e5f953f7335eb4e7fc1` (merged PR 171).

This record retains the pilot outcomes, recovery constraints and evidence
locations. Intermediate test counts, repeated source-preservation inventories
and expired proposal/session details are omitted. Git history retains the
original chronology. Current delivery authority is the
[modernisation plan](../platform-modernisation-plan-v2.md); deployment and budget
procedures live in [deployment](../deployment.md#approval-and-governed-effect-migrations).

The [13 December saved-run review](2026-12-13-saved-run-acceptance.md) records
subsequent completion, preserved charges and merged-main browser evidence. Its
completed run should be inspected without repeating paid work. This earlier
record remains historical; the later review also leaves Phase 2 acceptance open.

## Live evidence and protected run history

The October pilot used a production-built local workspace, mock authentication,
server-owned `mock-user-local`, tenant `client-acme` and role `operator`, without
admin bypass. Later December creation/session checks used real Clerk. These
were moderated internal sessions, not the planned 5–7-person usability study.
Human authorization of creation or one action did not approve later actions.
No authority records were patched to advance work.

| Record | Recorded outcome and recovery boundary |
| --- | --- |
| Original pilot run `8b7b0a07-b1c1-4894-b722-75e019a913d4`, conversation `bb922762-0253-4db3-abbc-d8d84bd448b0`, experiment `exp-road-framing` | Freeze and control baseline executed; both effects and task results retained. After recovery, completion and compatibility were current but objective incomplete at `baseline_scored`. Actions 3–9 remained proposed; action 3 was reviewed but not confirmed. Historical work has no native provider-cost backfill. |
| Dedicated-key acceptance run `ac83b98e-2097-43a3-9416-95e654e38edb`, conversation `99f28ea3-bf96-4a5d-b143-addaa2e39599` | Real Clerk creation and immutable v2 credit-only 5-credit enrollment verified. Nine actions remained proposed, with no effects or provider requests. This run was not rebound to a session key. |
| First Terra run `f27aab77-1447-4817-b0d2-edd2d3fe6191`, conversation `832a4ce2-4875-44a4-9d25-aae61246e990`, experiment `3d8bcf9d-79a0-446e-aeb8-cd8a7e21ce5b` | First freeze was receipt-valid and accepted but produced five invalid, unsourced fallback snapshots. Zero provider requests. Preserve the successful effect/result as history; later readers reject those snapshots. Do not retry a committed successful effect. |
| Terra recovery run `53544279-c112-4d6c-afb9-c8a4cfdbf55e`, conversation `c03ce2aa-9ac1-4836-9fbe-0e6870c62d12`, experiment `546ab5dd-7af2-4e55-8dee-3cac78b52834` | Fresh session and separate 5-credit enrollment. First action `91cbd930-a6b6-49d0-90df-dfe108961278` dispatched once; its research failed, leaving effect `97f4e9c1-ccd8-4637-951e-1aa4735838cb` uncertain, zero snapshots, protocol version zero and no accepted result. Eight later actions remained proposed. No retry or terminal budget seal followed. |
| Clean fixture experiment `7f5594d7-33f4-4e4b-a188-1153afcb1287` | Five query definitions and a control copied into a fresh scope for a future supervised attempt; no run, approval, snapshot or provider request created by fixture preparation. |

The original pilot's first effect was
`4476d596-e9ac-445a-b33f-24dd9a99f1a6`, with matching host-completion receipt.
Its control baseline effect was `c220fcd5-c487-40c2-8a88-f85e5ef42dca`;
metric `e0c6d651-3970-45cd-84c3-f058c53e389a` reported 0/5 wins and mean target
score 0.4014, using frozen version 1 and no retrieval fallbacks. All target
scores were low-confidence, with no independent judge consensus. They are
exploratory screening results, not customer conversion or commercial lift.
The first action took about 51 seconds and the baseline about 305 seconds,
both longer than the original 30-second lease.

The December 1 recovery report recorded one settled request at 0.004575
OpenRouter credits, requested/observed model openai/gpt-6.1-terra, and
`is_byok=false`. The later accounting-boundary record describes a settled
0.00478-credit checkpoint. Those dated observations are not reconciled here:
consult the exact request ledger and provider evidence before quoting a total.
The historical inner failure was not retained, so counter lag is a reproduced
failure mechanism, not a conclusive diagnosis of that failed live action.

## Failures found and durable corrections

| Observed failure | Correction and retained regression boundary |
| --- | --- |
| Idle scheduler heartbeats changed review digests, causing valid human confirmations to fail with 409. | Exclude only idle timestamp bookkeeping; preserve lifecycle, approval, event, registry, membership and actual lock fences. Polling and live-lock tests are in `tests/modules/test_phase2_pilot_recovery.py`. |
| Slow model calls outlived leases; result acceptance failed after a successful effect. | Renew using an independent SQLite connection during active capability execution. Expired/replaced owners cannot revive a lease or accept results. Preserve late effect receipts independently. |
| Restart reconstructed evidence with new timestamps, causing idempotency conflicts. | Verify and reuse committed evidence with its original timestamps/digest. Recovery rehearsals forbid capability/network execution and retain source rows. |
| Compatibility rejected valid host-completion receipts. | Reconstruct exact capability, approval, effect, scope and output-hash provenance; do not trust arbitrary receipt prefixes. |
| Approved default normalization appeared to change an immutable historical graph. | Reconstruct plan inputs in memory only when current inputs exactly match normalization under the fingerprinted registry and exact approval history. Preserve historical graph bytes; real input/pin/provenance changes still fail. |
| Results showed older experiment validation as if it belonged to the selected run; return-to-chat navigation failed. | Run summaries require current accepted results and matching successful effect/receipt/output hash. Select exact referenced metrics, mark run validation pending, and return only to the requesting human's tenant/run-bound conversation. |
| Session research checked an environment key and returned unavailable fallback content without dispatch. | Resolve the effective session provider/credential; retain model binding, revocation and budget checks. `tests/modules/test_session_research_execution.py` exercises actual capability/research paths with synthetic transport. |
| Unavailable or failed research became frozen retrieval candidates. | Require sourced HTTP(S) candidates, reject embedded credentials, fallback/error/tool failures, and validate all queries before snapshot writes. Validate frozen history without refreshing it. See `tests/modules/test_retrieval_evidence.py`. |
| Counter reconciliation failures became generic research-unavailable errors. | Retry only a lower pending counter before dispatch, with at most three additional checks and 0.25/0.75/1.5-second delays. Recheck key, policy, session and transaction admission. Paid transport is outside the loop; higher/unknown usage and other errors remain blocked. Retain closed diagnostic codes without raw exception text. |

Optional confidence failure can remain visible alongside valid grounded primary
research. A failed primary request skips confidence work. Pending billing is
separately classified as `provider_accounting_pending`, cannot become accepted
evidence and grants no replay authority. See
[provider accounting](2026-12-02-provider-accounting-boundary.md).

Source URLs are required provenance fields, not independent verification that
the source exists or its product claims are true. Staging prevents partial
snapshot writes from research/validation failure; separate repository commits
can still fail during storage or process loss. Such partial effects require
reconciliation. Draft hypotheses about cushioning, gel technology or price
were exploratory and must not become factual product copy without evidence.

## Provider budget and session boundaries

Migration 064 records exact-scoped OpenRouter starts before dispatch and
append-only settlements, including failures after a paid response. Migration
065 adds predeclared budgets, request checkpoints and sealed outcomes while
retaining old unenrolled records. Neither migration backfills historical fees.
Apply migrations before the matching API and workers; retain evidence tables
on rollback. See deployment for the supported operations entrypoint.

A declaration requires a fresh, dedicated, unused, capped, non-resetting key
before the first action approval. A reserved key belongs to one run. Each
request requires fresh same-key evidence and the current effect/lease scope.
Unknown charges, pending requests, excess usage, resets, expiry, BYOK or scope
mismatch block further enrolled dispatch. Terminal sealing requires quiescent
resolved work, complete membership and reconciled totals within the ceiling;
sealing prevents later enrolled requests. A failed run can have valid budget
evidence while its objective remains incomplete.

The original strict v1 policy requires BYOK-inclusion evidence. The separately
versioned v2 `openrouter_credits_only` policy sets
`external_provider_cost_covered=false`; it cannot silently replace v1 or change
on replay/seal. Both retain fresh-key and non-BYOK request/counter checks. The
operator attested that no upstream provider keys were configured; zero counters
alone cannot prove that configuration. A first BYOK route or overshoot remains
possible. Neither policy certifies a universal hard spend cap, external invoices,
SC-07/SEC-16 reservations or Phase 2 completion. The 1e-9-credit reconciliation
tolerance never permits a recorded overrun.

Enrolled chat cost answers use local host facts rather than optional billable
routing. Alternative paid model/embedding paths cannot escape enrollment;
existing supported local/keyword fallbacks remain available. Unenrolled legacy
providers remain compatible, without being relabeled as OpenRouter accounting.

Session keys remain in one API process, with one-hour maximum lifetime and a
two-minute visibility lease. Restart, process changes or expiry remove execution
access, while history survives. Existing runs cannot be rebound to another key.
Real OAuth, model selection and one paid session dispatch were observed, but
those observations do not certify a full successful objective. See
[session verification](2026-12-01-session-provider-verification.md) for ownership,
PKCE, disconnect races, callback compatibility and logging constraints.

## Retained automated evidence

The suites preserve separate obligations rather than repeating the live pilot:

- `tests/modules/test_phase2_pilot_recovery.py`: idle review, lease renewal/loss,
  interrupted acceptance, restart and provenance.
- `tests/modules/test_phase2_result_scope.py`: historical normalization and exact
  run/result/metric scope. A newer unrelated metric is an independent negative
  oracle; tied fixture timestamps previously hid a harmful lookup mutation.
- `tests/modules/test_provider_usage_runtime.py` and
  `tests/modules/test_provider_usage_transport.py`: durable admission/settlement,
  lease/scope substitution, commit faults, unknown costs and read-only answers.
- `tests/modules/test_provider_budget_evidence.py`,
  `tests/modules/test_provider_budget_migration.py` and
  `tests/modules/test_provider_budget_credit_only.py`: declaration, old-writer
  compatibility, concurrency, policy, sealed membership and credential isolation.
- `tests/modules/test_provider_counter_rechecks.py`,
  `tests/modules/test_research_budget_rechecks.py` and
  `tests/modules/test_research_failure_diagnostics.py`: catch-up/exhaustion,
  revocation, nonpending failures, single dispatch and safe diagnostics.
- `tests/modules/test_phase2_full_session_journey.py`: all nine real capability
  handlers with individual approvals, synthetic external transport and forbidden
  unexpected network access. Success checks actual snapshots, measurements,
  validation, receipts, accepted results and completion after reopen. Validation
  transport failure and budget exhaustion preserve prior work and block unearned
  recommendation/completion. It does not replace boundary/race tests.

Isolated semantic probes challenged timestamp fencing, evidence reuse, expired
renewal, receipt verification, normalized inputs, exact metric lookup, stale
completion, missing admission, policy/key isolation, fallback retrieval,
snapshot staging, diagnostic disclosure and counter retry rules. These bounded
probes detected the selected mutations; they do not measure whole-platform
failure coverage. Local source copies, temporary probes and per-build logs are
not supported production tools or additional permanent suites.

## Evidence locations and next acceptance

Ignored local backups and scoped reports were retained under:

- `runtime-path:./tmp/phase2-pilot-2026-10-24/`: original pilot, before-recovery
  and before-drift-fix backups, network-disabled recovery and baseline evidence.
- `runtime-path:./tmp/phase2-acceptance-2026-11-28/`: dedicated-key enrollment,
  pre-enrollment backup and scoped execution configuration.
- `runtime-path:./tmp/terra-phase2-acceptance-2026-12-01/`: invalid-snapshot run
  and pre-action diagnostic evidence.
- `runtime-path:./tmp/terra-session-recovery-2026-12-01/`: clean recovery fixture,
  creation/pre-action backup and failed live request evidence.
- `runtime-path:./tmp/research-failure-fix-2026-12-02/` and
  `runtime-path:./tmp/phase2-rehearsal-2026-12-02/`: counter/diagnostic probes,
  offline journey rehearsal and preservation checks.

These paths are local evidence locations, not portable checkout prerequisites.
Raw databases, signing configuration, provider keys and raw prompts are not
committed. Do not treat an old proposal, visibility lease or source copy as live.
Reconstruct current access, run, effect, accounting and session state first.

Before another paid attempt, resolve the uncertain prior effect without blindly
repeating it, select the intended clean experiment, establish a fresh 5-credit
session and explicit model, review/confirm fresh creation, enroll its exact key,
and approve each action separately. Fixture preparation and passing tests grant
none of those permissions. Complete the real Clerk/browser objective, scoped
provider evidence and terminal budget outcome, then the planned human study.
Independent source/model quality and commercial impact remain unproven.
