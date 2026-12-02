# Provider accounting boundary — 2026-12-02

Status: source implementation with offline verification; no live acceptance claim.

## Decision and scope

Keep provider response parsing and budget evidence semantics behind an adapter.
The workflow supplies exact host-owned tenant/run/action/effect scope and lease;
the generic request scope observes normalized usage without knowing vendor APIs.
Provider identity, amount unit and evidence basis are mandatory. An adapter's
declared accounting capabilities are checked before admission and settlement.
Reported charges, estimates and unknown costs cannot substitute for each other.

The existing OpenRouter v1 ledger and v1/v2 budget declarations are compatibility
contracts, not generic billing formats. The adapter serializes normalized
OpenRouter observations to the exact old whitelist. It rejects another provider,
unit or estimated charge instead of relabeling it as OpenRouter credits.
There is no database migration or rewrite of historic data in this change.

## Producers, consumers and authority

| Boundary | Owner and contract |
| --- | --- |
| Reviewed provider selection | Existing immutable run-creation binding; remains OpenRouter-session v1 |
| Application dependencies | `ProviderUsageStore`, `ProviderSessions`, `ProviderAccountingAdapter` ports |
| Execution scope | Runtime supplies exact authorized effect and current lease to adapter binding |
| Generic transport accounting | `shared.llm.accounting`: request identity, one attempt, normalized settlement, context isolation |
| Provider-specific parsing and admission | `shared.llm.openrouter_accounting`: response metadata, strict counter rechecks, old record codec |
| Enrollment composition | `infrastructure.llm.provider_accounting`: read same-key evidence and invoke native declaration writer |
| Durable effects and accounting | Existing append-only SQLite store, hash checks, SQL scope and lease gates |
| Operator projection | Existing compatible status plus safe billing-pending execution diagnostic |

The application enrollment service calls the injected adapter; it no longer
imports the OpenRouter network reader. Existing module/function entry points in
`shared.provider_usage` remain compatibility shims. The OpenRouter client uses
the new adapter directly. A recorder observes OpenRouter calls without enrolling
the run in an OpenRouter budget. Unenrolled governed runs retain their configured
OpenAI, Anthropic and Gemini execution paths; those calls do not become
OpenRouter usage records. Enrolled runs still reject other model and embedding
providers before dispatch. Recording or enrolling another provider requires its
own installed accounting adapter, not a special branch in research or workflow
modules.

## Invariants and failure space

1. Instrumented OpenRouter attempts require durable, exact scoped admission.
   Paid transport cannot repeat during metadata reconciliation or settlement
   failure. Unenrolled non-OpenRouter calls retain their existing execution path
   without claiming coverage under the OpenRouter ledger.
2. Settlement identity and unit equal the admitted request. Another provider,
   unit, estimated cost or response body cannot become native billed credits.
3. Missing/invalid charges remain unknown; explicit zero remains zero. Decimal
   precision is retained and mixed-unit totals are rejected even with unknowns.
4. Nested/concurrent requests cannot inherit another workflow's accounting sink.
   Adapter binding copies host scope so later caller mutation cannot retarget it.
5. Exact single settlement preserves the original observed charge. Storage
   failure cannot overwrite it with an invented unknown or launch another call.
6. Old declarations and records keep their policy and wire format. Strict
   mismatch, expiry, unknown charge, BYOK, seal and credential isolation checks
   are unchanged. This change does not implement spend reservations or certify
   a hard cap.
7. Billing evidence pending is distinguishable from research/model failure.
   Already-started partial effects stay uncertain, cannot produce an accepted
   task result and cannot be replayed merely because a counter later catches up.

The focused portfolio exercises two synthetic providers with different units
and no cumulative-counter API; provider/unit substitution before and after
dispatch; estimated/unknown/zero costs; high-precision aggregation; malformed
evidence; unenrolled provider compatibility and enrolled dispatch restrictions;
duplicate and failed settlements;
nested/concurrent isolation; exact legacy serialization; pinned scope; strict
OpenRouter counter lag/mismatch; and the full nine-capability offline workflow.
Existing security and safety suites supply the unchanged authority/lease,
cross-tenant, approval, immutable evidence and recovery checks.

The main counter-review assumption is that a provider-neutral model implies
identical provider billing capabilities. It does not. Capability flags make
differences explicit; unsupported evidence is rejected. The installed store
still has OpenRouter units and a native request-ID namespace. A future generic
durable codec needs versioned provider/unit identity and reader compatibility
before a second provider is enabled. No API capability or exact billing
guarantee for direct OpenAI is inferred here.

## Pending billing and recovery

The previous live action recorded one settled Terra request costing 0.00478
OpenRouter credits, then exhausted its counter rechecks. This change neither
repeats that call nor changes its failed action or uncertain effect.

New primary research bundles retain the old closed diagnostic for compatible
readers and additionally mark `execution_blocked=provider_accounting_pending`.
The experiment service raises a separate safe execution blockage and the
runtime stores `provider_accounting_pending` as its effect error code. Optional
confidence requests can report `blocked` while retaining valid primary results.

This does not introduce a new action lifecycle or automatic continuation.
Durable per-query staging/checkpoints and separately authorized recovery are
required to resume partial research safely; relaunching the capability could
otherwise duplicate paid work. Old and new readers must not interpret the
diagnostic as approval, success, accepted evidence or permission to retry.

## Verification record

The source/database checkpoint and test/mutation logs are local ignored
artifacts under `tmp/provider-boundary-2026-12-02`. All tests use synthetic
transport boundaries. No real provider calls, key changes, live run mutations
or demo-server restarts are part of this refactor. Frontend files and dependency
manifests are unchanged by it. Final command results are recorded below after
verification completes.

Final results:

- Full backend suite: 2,044 passed, 1 skipped. The later enrollment-port and
  upstream-unit refinements were covered by the final focused rerun below;
  the entire backend suite was not repeated after those refinements.
- Final focused provider/accounting/budget/session/research/full-journey
  portfolio: 269 passed. The three full-workflow schedules include success,
  validation transport failure and budget exhaustion with synthetic transports.
- Semantic mutations detected: 4/4 (unit admission bypass, estimated cost
  promoted to actual, missing durable request admission, pending billing
  relabeled as research failure). The initial isolated pending probe lacked a
  taxonomy fixture; it was corrected and rerun to an actual assertion failure.
- `make lint`, `make arch-check`, `make bloat-check`,
  `make script-entrypoint-check`, `make safety-traceability-check`,
  `make security-traceability-check`, `make docs-check` and `git diff --check`
  passed. No architectural or module-size thresholds were raised.
- `UV_OFFLINE=1 make requirements-check` passed outside the sandbox. Both normal
  and offline sandbox attempts hit a macOS `uv` system-configuration panic.
  Dependency manifests were not changed.
- Preservation checks found all 2,234 acceptance rows across 110 tables unchanged,
  no missing preexisting source file, all 275 frontend files from the earlier
  checkpoint unchanged, and the original pilot database hash unchanged.

Frontend verification was not rerun because this change edits no frontend
source. The existing live demo still runs its previous isolated source copy;
loading this implementation requires a separately staged server refresh and
fresh session connection. Existing interrupted runs are not rebound or retried.

## Unenrolled-provider compatibility correction

Review found that the recorder-presence guard also rejected approved legacy
OpenAI actions without a budget declaration, before transport, leaving their
effects uncertain. Recording OpenRouter usage is not budget enrollment. The
guard now restricts other providers only when the host bound an actual budget
declaration. Provider selection retains configured defaults and explicit
requests; native accounting admission and serialization still reject another
provider or unit.

The regression failed before the fix in the real validation capability and in
all 12 configured/explicit provider-selection cases. After the fix, the approved
OpenAI validation action and effect complete successfully without an OpenRouter
usage record; the equivalent OpenRouter action retains its charge and receipt.
Cached OpenAI clients remain blocked in enrolled scopes, with or without a
recorder. A process-local mutation disabling that guard was rejected in both
cases before any real transport. No production source was mutated by that probe.

Correction verification:

- Focused accounting, runtime and budget-transport tests: 113 passed.
- Full offline backend suite: 2,066 passed, 1 skipped. The run used the CI mock
  catalog and dummy model configuration, with offline local embeddings. An
  earlier local attempt stalled in the conversation integration test and was
  interrupted after 29 passes; it is not counted as a completed run. The final
  run's diagnostic timeout trace came from the nested safety verification
  test, which subsequently passed.
- Lint, architecture, bloat, script entrypoints, safety/security traceability,
  documentation and `git diff --check` passed. The read-only requirements check
  passed offline outside the sandbox after the same macOS `uv` lookup panic.
- No live provider requests, existing-run retries, database migrations,
  credential changes or server refreshes were part of this correction.
