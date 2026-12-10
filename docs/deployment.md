# Deployment & Runtime Guide

Status: current
Last verified: 2026-09-05
Baseline: `origin/main@96a1c23` (includes PR #120)

## 1. Environment Profiles

| Environment | LLM Provider | DB Path | Notes |
|-------------|--------------|---------|-------|
| **Local** | `openrouter` | `runtime-path:./tmp/local.db` | Requires `OPENROUTER_API_KEY`. Avoids Gemini quota. |
| **Dev / Preview** | `gemini` | `runtime-path:./tmp/empowerment.dev.db` | Limited `GOOGLE_API_KEY`, telemetry optional. |
| **Production** | `gemini` | `runtime-path:/var/lib/app/prod.db` | Full telemetry, rate-limit logging. |

Copy the relevant section from `.env.example` into `.env.local` (local) or configure as platform secrets (dev/prod).

---

## 2. Local Development

### OpenRouter session demo (2026-12-01)

The account's **AI providers** control connects OpenRouter through OAuth PKCE
and lists the user's available text models. No pasted API key is needed. The
Python API exchanges the code and retains the key only in process memory;
the browser and Next BFF receive connection metadata, never that key. Disable
request-body/authorization capture and redact OAuth callback query strings in
proxy access logs. Use HTTPS outside loopback, and set `FRONTEND_URL` to the
exact browser origin. Existing Clerk authentication, active human membership
and distinct read/write BFF signing secrets are required.
New OAuth callbacks carry tenant scope in
`/api/ai-providers/callback/{tenant}`. OpenRouter's authorization page
presents callback addresses without their original query parameters;
tenant scope must therefore not depend on a `?tenant=` round trip. Legacy query
callbacks remain accepted, with the same mandatory state, PKCE, current Clerk
login and tenant-role checks. Failure redirects contain only fixed categories,
never authorization codes, provider credentials or raw upstream errors.

For the session-only Home demo, set API `SESSION_PROVIDERS_REQUIRED=true` and
build the web app with `NEXT_PUBLIC_SESSION_PROVIDERS_REQUIRED=true`. Leave
platform model-provider API keys empty. These flags require connections for new
Home proposals; they do not rewrite older runs or globally convert legacy APIs.
The defaults remain false for compatibility. Run a single API process: the RAM
connection is deliberately unavailable to another worker or replica. Session
runs execute approved steps through the authenticated API in that process.

New connections explicitly request `retention=until_expiry` after showing the
memory-retention notice. The API retains that separate key only in RAM until
the earlier of its provider expiry and the one-hour application deadline, or
authenticated **Disconnect OpenRouter**. Activity never extends that deadline.
Navigation, page unload, reload and review pauses detach the UI without erasing
the key. A fresh verified Clerk login by the same human in the same tenant can
restore the existing connection with `state`. Restoration returns only public
metadata, preserves its identity/model/expiry/budget, and performs no OAuth
exchange, inference, approval or workflow mutation. Changing tenant or signing
out removes access from the view; another user or tenant cannot adopt the key.
Temporary status failures stop UI execution controls and offer a read-only retry;
they never revoke the key or automatically issue another key, approval or model
request. A second connection cannot silently replace retained access.
Only the authenticated provider endpoint supplies the verified connection owner
to runtime execution. Compatibility step/command/tick routes and background
workers cannot execute session-connected runs; rejection precedes the run lease,
action claim and checkpoint consumption. Platform-credential runs keep their
existing compatibility execution paths.
Background selection excludes session-connected runs before its oldest-first
limit, so they cannot starve platform runs. The tick endpoint's admin check
uses the same candidate filter.

Requests omitting retention keep the legacy `page_session` policy: a two-minute
visibility lease and exact unload revocation. Old `forget` beacons cannot erase
an `until_expiry` connection, which exposes no unload-revocation token. Deploy
the backend before the web update; older APIs reject the explicit new choice.
Pending OAuth callbacks remain bound to the initiating login, one-time state
and PKCE proof. Overlapping account authorizations are fenced before storing a
replacement, and a live retained connection must be explicitly disconnected
before another key can replace it. Legacy page sessions keep login isolation.
No credential storage or database migration is added. Restarting the API still
loses every credential; saved run history and paid responses remain. Another
key cannot replace a run's immutable binding without the checkpoint recovery
decision described below.
Disconnect does not revoke the provider's key; users can revoke it in OpenRouter.
Calls recheck session access immediately before dispatch; already dispatched
requests may finish and retain their usage/effect receipts. RAM-only means no
application persistence, not guaranteed cryptographic erasure from process memory.

The user authorizes a fresh capped non-resetting key (default 5 credits), chooses
a model, reviews the plan, then confirms creation. The immutable model, key
fingerprint and ceiling are bound to a native v2 credit-only declaration before
execution. Each key may enroll only one fresh run. Approval, leases, beta
capability exclusions and usage accounting still apply; connecting authorizes
no action. Existing acceptance runs retain their own declarations and credential
activation path. This feature does not complete Phase 2 live acceptance.
If budget enrollment fails temporarily after creation, use **Verify credit
budget** before approving any action. Execution remains blocked until enrollment
completes. Approval before enrollment makes the fresh-run declaration ineligible;
start a fresh connection and run in that case.

Credit-only mode excludes external provider invoices. Use an OpenRouter account
without separately supplied upstream provider keys. Zero historical BYOK usage
does not establish that condition. Provider budget limits are not advance spend
reservations and cannot certify that a first request will never overshoot.

### Backend (FastAPI)

```bash
# 1. Configure environment
cp .env.example .env.local
# Edit .env.local: set OPENROUTER_API_KEY, OPENROUTER_MODEL
# Optional: ADMIN_USER_IDS=user_123,user_456 (bypass client_id requirement)
# Optional: CLERK_WEBHOOK_SECRET=whsec_... (for Clerk user sync)
# Optional: ENABLE_PROVIDER_VALIDATION_INTEGRATIONS=true
# Optional: BACKEND_PUBLIC_URL=http://localhost:8000
# Optional: VALIDATION_CALLBACK_SIGNING_SECRET=change-me

# 2. Install dependencies
uv sync --locked --extra dev

# 3. Start server with the same interpreter used by checks and DB helpers
make run-backend
```

This installs the complete locked application and dev environment used by CI,
including the local embedding fallback. Direct requirements are maintained in
`pyproject.toml`; `uv.lock` and the hashed `requirements.txt` export are updated
together. Without uv, create `.venv` with `python3 -m venv .venv` before
`make install` to install the same locked export with pip. See the
[repository setup](../README.md#quick-start) for manifest update/check commands.

### Frontend (Next.js)

```bash
cd web
cp .env.local.example .env.local
# Set NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY + CLERK_SECRET_KEY
# Set distinct OPERATOR_BFF_SIGNING_SECRET and OPERATOR_COMMAND_BFF_SIGNING_SECRET
# matching the backend; these are server-only, never NEXT_PUBLIC_ variables
# Optional: set NEXT_PUBLIC_API_URL if API is remote
# Required: NEXT_PUBLIC_CLIENT_ID=default (or your tenant id)
pnpm install --frozen-lockfile
pnpm dev
```

Visit `http://localhost:3000` to interact with the assistant.

### Database helpers (local)

```bash
make db-init
make db-migrate
make db-path
make seed-demo
```

Notes:
- `db-init`, `db-migrate`, and the compatibility alias `db-validate-migrate`
  invoke `shared/db/connection.py`: bootstrap an empty database, then apply
  pending ordered SQL migrations through `shared/db/migrations.py`, recording
  them in `schema_migrations`. The validation-named alias adds no separate
  integrity check. These commands preserve existing data; `db-reset` deletes it.
- Use the same `DATABASE_PATH` for init/seed/run to keep tenant data consistent.
- Canonical schema and migrations are under `shared/db/schema.sql` and `shared/db/migrations/*.sql`.
- Runtime DB adapters are grouped under `infrastructure/db/{core,agent,experiment,validation,loop,catalog,session,search,workflow}`.

### Merchant diagnostic migration

Apply **067 after 066** before enabling the diagnostic capture API/UI. It adds
append-only protocol/capture tables. The new experiment delete path holds one
transaction and refuses deletion when diagnostic history exists; every writer
must receive that guard. Quiesce diagnostic creation and experiment deletion
during mixed rollout/rollback, and retain the schema and delete guard on rollback.
Read-only old clients remain usable; diagnostics do not backfill or certify old
metrics. The web BFF reuses separate `OPERATOR_BFF_SIGNING_SECRET` and
`OPERATOR_COMMAND_BFF_SIGNING_SECRET` with its own body-bound audience. No new
provider credentials are required. [Pilot implementation and local example](merchant-diagnostic-pilot.md#measurement-contract-and-implementation).

Guided capture adds optional provenance and input-context fields inside the
existing JSON records; no further migration is needed. Deploy the updated API
before the web app. Older APIs reject the new fields; older readers can display
existing captures, and omitted new fields preserve historical retry hashes.
Text exports now include full captured prompts, responses and notes: review
private information before sharing an export.

### Learning observation migration

Apply migration **066** after 065, before deploying the repaired belief writer.
It adds observation identity, request hash, algorithm version and predecessor
fields without rewriting historical evidence. Deploy the new writer on every
API/worker that updates beliefs; old writers remain SQL-compatible but create
legacy rows outside the deduplication guarantee. A mixed deployment therefore
cannot claim the repair across all learning paths.

Keep this additive schema during rollback. Old readers can read numeric fields,
but do not understand the uncalibrated-score metadata or v2 lineage. Quiesce
learning writes before application rollback, and retain the new reader labels
where scores inform users. New observation rows are immutable and reject SQL
replacement, update and deletion, including destructive parent cascades or
scope nullification. Retain catalog identities referenced by these
records; this migration supplies no evidence-purge mechanism. Verify migration
on a disposable copy first. No historical confidence or previously distilled
memory is backfilled; see the [observation contract](architecture-learning-loop.md).

### Approval and governed-effect migrations

Provider-budget enrollment requires migration 065 after 064 and matching code
on every acceptance API/worker before creating a declaration. The migration is
additive: existing records and USD estimate budgets are retained, existing runs
remain unenrolled, and old usage rows keep null credential/checkpoint fields.
It does not backfill or certify the saved pilot. Apply and test migrations on a
disposable database before normal rollout.

Checkpointed billing recovery additionally requires migration 068 and matching
API/worker code. Quiesce execution, back up the database, test the migration on
a disposable copy, then deploy the API before the web controls. The additive
tables hold private model response text and immutable continuation evidence;
apply the same access restrictions as the source evidence database. Each
response is bounded to 128 KiB, with 200 requests and 8 MiB per effect.

Recovery initially covers session-connected `freeze_retrieval_protocol` only.
After a settled paid response, delayed cumulative billing pauses the run with
the same executing action and started effect. **Confirm and continue saved
action** binds the exact checkpoint, revalidates approval, tenant membership,
experiment/query definition, execution lease, original session and budget, and
replays saved responses without transport or another charge record. New model
requests still pass normal budget admission. Retrieval snapshots and the frozen
version commit together under a final authority/definition check. Ordinary
start/resume cannot bypass the checkpoint; cancellation remains available.

Already-frozen evidence follows the existing reuse path and creates no paid
response checkpoint. If saving a response checkpoint fails, retain its billing
observation independently; execution and replay remain blocked.

To abandon a saved wait, request **Cancel this run** and confirm the exact
cancellation proposal. Admission requires a complete, unconsumed wait, settled
non-BYOK responses, no retrieval writes, no run lease and no unrelated executing
or unresolved work. The final transaction rechecks this proof and records the
action as failed and its effect as unresolved (`checkpoint_abandoned`), together
with the cancellation receipt. Paid evidence and approvals remain intact.
Expired session credentials or original action approval do not prevent this new
human cancellation decision. Abandonment certifies neither effect success nor a
refund or sealed budget outcome. Ordinary in-flight cancellation guards remain.

Unknown charges, missing or corrupt responses, changed inputs or authority and
terminal runs block continuation. A SQLite checkpoint survives reopening
storage. Explicit time-bounded credentials survive UI detachment within the
same verified human/tenant scope until their fixed expiry or disconnect,
including after signing back in; legacy connections retain their original
unload/idle erasure policy. All credentials remain
process-local and disappear on API restart. Neither restoring connection status
nor retaining a key renews action authority or resets an enrolled budget.

**Governed session recovery requires migration 069 and matching writers.**
Back up and rehearse the migration with execution quiesced, deploy the backend,
then the web controls. On a complete, unconsumed, quiescent retrieval wait, the
creating human can connect an eligible session, select the original model,
choose **Review recovery authorization**, inspect the exact proposal, then
**Confirm recovery authorization**. Preparation and confirmation perform no
inference. The immutable grant renews time for this exact started effect for
30 minutes and binds the selected connection to the remaining run. The original
creation, approval, effect identity, budget declaration and saved responses are
retained. Later actions still require their own exact approvals. Use **Confirm
and continue saved action** separately to execute only missing requests.

A still-live original key can renew expired action authority. Replacing a key
requires its previous provider-native expiry to have passed, an unused key,
and a non-resetting credit-only cap no larger than the original ceiling minus
all recorded charges, rounded down to two decimals. For example, 0.004972 credits
spent from 5 permits a replacement cap of **4.99**, not another 5. Each key's
native counter reconciles only its own requests; aggregate recorded charges
retain the original ceiling. Replacement keys remain reserved to that run.
Expiry without a known provider expiry cannot prove a replacement safe.
Fresh proposals expire after 10 minutes; repeated exact confirmations return
the same grant without extending it, while stale/conflicting proposals fail.
Revocation, membership loss, changed source/registry, missing receipts, active
leases, unrelated effects and partial snapshot writes remain blockers. Native
credentials must still be alive on every replay and dispatch. The grant does
not store credentials or defeat the connection's hard expiry.

Recovered runs expose request charges across sessions but cannot seal a
single-key budget outcome: the lost key's final native counter is unobserved.
No hard spend cap, external invoice coverage or conversion outcome is certified.
This recovery does not revive failed effects, backfill historical response text,
renew arbitrary actions between checkpoints, or repair a crash after snapshot
commit but before its receipt. Keep migrations 068/069 during rollback and stop
recovered/checkpoint-paused runs until all writers support them. The journal is
durable; no evidence deletion or retention-policy override is introduced.

**Between-action reconnection requires migration 070 and matching writers.**
Quiesce execution, back up and rehearse the migration, then deploy API/workers
before the UI. In an existing nonterminal session run, **Resume saved work**
shows completed action count, recorded charges and the maximum replacement cap.
Connect in **AI providers**, select the original model, choose **Review
reconnection**, then **Confirm reconnection**. A replacement waits for the
previous native key expiry and remains within the original unspent allowance.
Confirmation records access only: it approves no action, executes nothing and
does not resume a paused run. An expired unconfirmed action review can be
refreshed in the same conversation, followed by a separate confirmation.
If a crash leaves a lease after its action receipt commits, confirmation can
clear that exact expired lease after rechecking settled actions/effects under
the write lock. Reads and preparation never clear it; active or invalid leases,
replacement owners and unresolved work still block reconnection. Lease cleanup,
the access grant and its audit commit or roll back together.

Migration 070 preserves the old checkpoint tables/records and adds an immutable
connection-grant table, a shared accepted-access view and a grant reference on
new requests. Old writers fail closed for renewed connections. During rollback,
retain migrations 068–070 and stop renewed runs until all writers understand the
new grant. API restart still discards credentials; the workflow, receipts,
spending and review proposals remain durable. Previously approved actions retain
their original approval expiry; reconnecting never renews that authority.

**Approval refresh requires migration 071 and matching API/worker writers.**
Quiesce execution and back up the database before applying it. It preserves
existing approval rows and replaces the single-history index with a unique
index for live requested/approved envelopes. Historical envelopes, events and
receipts remain readable; retain the schema and stop affected runs on rollback.
Do not recreate the former single-history index after a renewal has occurred.

Expiry detected before execution pauses the run and creates a new request;
approve it separately, resume the saved run, then execute the pending action.
For an earlier expiry-only failed projection, use **Review approval refresh**
and **Confirm fresh approval request** in the session workspace. Confirmation
requires unchanged action/authority and proof of no started effect or provider
request, preserving all completed work and charges. It does not repair other
failures or renew credentials. Expired refresh reviews can be prepared again
in place. This control works without a live key; execution still requires the
originally reviewed model and valid budgeted connection.

If creating the request fails, the run pauses with the original elapsed approval
and a message to review approval refresh. Retry that review after the storage
fault is resolved; completed work and paid responses remain unchanged. The
fallback rechecks the same lease and unstarted action after rollback. It does
not overwrite cancellation, another owner or newly recorded outcome evidence.

New retrieval research receives bounded product identity, description and
allowlisted market/source metadata. Missing delivery and return facts stay
unknown; a discovery candidate is not proof that buyer constraints are met.
The exact context is checked before the first request and at snapshot commit;
v2 checkpoint manifests additionally pin the catalog product. Existing v1
checkpoints keep their original prompt and request ordering, including their
optional confidence calls. New research skips that optional paid call when the
model explicitly returns an empty product list. Source requirements remain
strict and empty evidence cannot freeze a comparison. A failed action reports
retained paid responses without offering continuation or reviving the run.

The workspace places active approval/execution controls after conversation
history, shows one recovery stage at a time, and keeps historical decision
details in the inspector. A confirmed approval still does not execute work.

Use a fresh dedicated execution key from an isolated OpenRouter workspace
without upstream BYOK credentials. Require a finite non-resetting cap and zero
router/BYOK usage. The default v1 policy additionally requires BYOK inclusion
enabled. For an OpenRouter-credit outcome, explicitly use `--credit-only` on
both `inspect` and `declare`; this creates a v2 policy that accepts either value
of the provider's BYOK-inclusion flag and records that external provider costs
are not covered. That flag does not indicate whether BYOK routing is enabled.
Any observed BYOK usage or unknown charge still blocks later dispatch and a
seal. The credit-only policy does not prevent a first provider-side BYOK route
or bound its upstream invoice. Verify that this workspace has no separate
provider keys before enabling the execution key. Zero historical BYOK usage alone
does not prove that future routing cannot use an upstream key. Isolate
acceptance traffic from other runs and API clients. Keep the key in the local
`OPENROUTER_ACCEPTANCE_API_KEY` secret, never command arguments or repository
evidence. Configure the isolated acceptance API and workers to use that same
key for both `OPENROUTER_API_KEY` and `OPENROUTER_VALIDATION_API_KEY`, with
`LLM_PROVIDER=openrouter`; a cached or different key is rejected at dispatch.
Do not replace or change the shared development key. Declarations are made
after normal human-governed run creation, before its first action approval.

The following examples use a proposed ceiling of **5 OpenRouter credits**;
the operator must explicitly choose the actual ceiling. These are distinct
from the existing $5 output-estimate budget. `ACCEPTANCE_DATABASE`,
`ACCEPTANCE_TENANT` and `ACCEPTANCE_RUN` select an existing migrated database and
the fresh human-created run:

```bash
./.venv/bin/python -m scripts.ops.provider_budget_evidence inspect --ceiling 5 --credit-only
./.venv/bin/python -m scripts.ops.provider_budget_evidence declare \
  --database "$ACCEPTANCE_DATABASE" --tenant-id "$ACCEPTANCE_TENANT" \
  --run-id "$ACCEPTANCE_RUN" --ceiling 5 --credit-only
./.venv/bin/python -m scripts.ops.provider_budget_evidence show \
  --database "$ACCEPTANCE_DATABASE" --tenant-id "$ACCEPTANCE_TENANT" \
  --run-id "$ACCEPTANCE_RUN"
```

`inspect` needs no database and returns nonzero for an ineligible key. The
examples select credit-only evidence; omit `--credit-only` from both inspection
and declaration for the legacy BYOK-inclusive policy. `show` and `seal` always
use the saved declaration's policy, never a new command-line override. Deploy
the v2-capable API and all acceptance workers before declaration; older readers
fail closed on v2 records. The existing migration 065 supports both contracts.
The explicit `--key-role runtime` inspects the configured runtime key instead of
the acceptance secret; it does not change that key. `declare` and `seal` write
only budget evidence; `show` reads saved evidence without provider access or a
credential. None of these commands initializes/migrates a database, approves an
action, starts work or changes a provider key.

After the run is terminal and quiescent, capture its bounded outcome:

```bash
./.venv/bin/python -m scripts.ops.provider_budget_evidence seal \
  --database "$ACCEPTANCE_DATABASE" --tenant-id "$ACCEPTANCE_TENANT" \
  --run-id "$ACCEPTANCE_RUN"
```

Unknown charges, unresolved effects, missing checkpoints, counter mismatch,
BYOK usage or an overrun prevent a seal. No repeat provider call may reconstruct
missing usage. Metadata or persistence failure after effect start can leave an
uncertain effect even when inference never dispatched; use existing governed
recovery rather than clearing history or automatically retrying. The audit is
bounded to 1,000 requests and blocks an additional enrolled request before that
bound would be exceeded. An immutable seal stops further enrolled dispatch and
certifies only the recorded key-credit outcome, not zero possible overspend,
external invoices or objective completion.

Stop enrolled acceptance work before rollback and retain the new evidence
tables and columns. Migration 065 rejects old OpenRouter start inserts missing
the required checkpoint, but older workers and their other provider/chat paths
cannot establish this evidence contract. Mixed old/new acceptance producers are
unsupported. Unenrolled legacy readers and runs retain their existing behavior.

Provider-charge observation collection requires migration 064 before deploying
the matching API and worker code. It adds request/settlement tables without
rewriting approval, effect, task, result, conversation or historical fee data.
Updated workers must durably record a request start before an instrumented
OpenRouter call; missing tables, failed commits or stale ownership prevent that
dispatch. A failed settlement leaves explicit pending evidence, so recovery
must not re-execute a provider call to obtain another usage response.

Rollback retains the observation tables and rows. Older workers/readers remain
compatible with existing execution contracts but do not collect or display
this evidence; their work remains unmeasured. This migration does not add a
spend reservation, price lookup, provider polling, historical backfill or hard
USD cap. Apply and verify it on a disposable database before normal rollout;
the saved pilot database is not part of automated verification.

Conversational resume requires migration 057 after the existing 056 pause
ledger. Apply it before enabling the matching API and web writers; deploy both
together so the BFF signs the exact pause/resume command type. Migration 057 is
additive: v1 pause rows and digests stay unchanged. Rolling back to a pause-only
application preserves resume records but hides them from that older reader;
quiesce new resume confirmations before rollback. Local acceptance uses mock
authentication and does not verify a production Clerk rollout or SEC-17 worker
propagation.

Migrations 044-049 are one ordered compatibility sequence:

- 044 creates durable approval effect execution;
- 045 adds immutable start/provenance snapshots and quarantines legacy starts;
- 046 binds validation jobs to the frozen requested model;
- 047 creates governed effect receipts;
- 048 expands receipt scope and relationship validation; and
- 049 preserves a relationship-validating compatibility path for the previous
  application writer before strict scope enforcement.

Apply migrations before deploying the current writer. Do not skip directly to
strict receipt enforcement, edit an already-applied migration, or roll the app
back to a writer older than the 049 compatibility contract without quiescing
governed effects. After rollout, inspect uncertain effects and use the
tenant-authorized `reconcile_effect` command; do not repair approval/effect
rows directly.

#### Post-migration inspection

Run these read-only checks against the deployed database immediately after
migration, after application rollout, and before rollback:

```bash
sqlite3 "$(make -s db-path)" <<'SQL'
SELECT status, COUNT(*) AS total
FROM approval_effect_executions
GROUP BY status;

SELECT execution_id, tenant_id, workflow_id, action_id, status, started_at,
       error_code
FROM approval_effect_executions
WHERE status = 'uncertain'
   OR (status = 'started'
       AND julianday(started_at) <= julianday('now', '-15 minutes'))
ORDER BY started_at;

SELECT scope_status, COUNT(*) AS total
FROM governed_effect_receipts
GROUP BY scope_status;

SELECT receipt_id, tenant_id, workflow_id, action_id, source_metric_id,
       scope_status, created_at
FROM governed_effect_receipts
WHERE scope_status IN ('invalid_legacy', 'unverified_legacy')
ORDER BY created_at;

SELECT execution_id, tenant_id, workflow_id, action_id, started_at
FROM approval_effect_executions
WHERE authorization_snapshot_json IS NULL
   OR authorization_snapshot_digest IS NULL
ORDER BY started_at;

SELECT effect.execution_id, effect.tenant_id, effect.workflow_id,
       effect.action_id, effect.started_at,
       MAX(command.created_at) AS last_reconcile_requested_at
FROM approval_effect_executions AS effect
LEFT JOIN agent_events AS command
  ON command.agent_run_id = effect.workflow_id
 AND command.action_id = effect.action_id
 AND command.event_type = 'operator_command_reconcile_effect'
WHERE effect.status = 'uncertain'
GROUP BY effect.execution_id, effect.tenant_id, effect.workflow_id,
         effect.action_id, effect.started_at
ORDER BY effect.started_at;
SQL
```

Alert on any `invalid_legacy` or `unverified_legacy` receipt, any effect
remaining `started` for more than 15 minutes, or any `uncertain` effect
older than 15 minutes. The threshold is an initial operational default, not
proof that an external effect failed. The final query shows whether a
`reconcile_effect` command was received for the same workflow and action; it
is a request signal, not acknowledgement or proof of recovery. The durable
`approval_effect_executions` row remains the outcome authority.

There is no persisted operator-acknowledgement contract yet. Command events do
not carry approval or effect-execution identity, and effect events do not carry
the execution ID needed for a complete event-only join. Durable acknowledgement
is planned under SEC-17. Until that control is implemented, alert resolution
must be recorded in the external incident/on-call system and closed only after
the durable effect row becomes `succeeded` or an explicit operator disposition
is recorded outside this application.

#### Recovery and disposition

1. For an `uncertain` effect, inspect the exact effect-start record and bound
   provider or governed-effect evidence. Preflight recovery through:

   ```bash
   curl -X POST "$BACKEND_URL/agent-runs/$RUN_ID/commands/preflight" \
     -H "Authorization: Bearer $AGENT_TOKEN" \
     -H "Content-Type: application/json" \
     -d '{"client_id":"'"$CLIENT_ID"'","command_type":"reconcile_effect","action_id":"'"$ACTION_ID"'"}'
   ```

2. If preflight is allowed and the evidence identifiers match, submit the same
   payload to `POST /agent-runs/{run_id}/commands` with a unique
   `idempotency_key`. Reconciliation records an existing outcome; it does not
   execute the effect again.
3. Treat `invalid_legacy` as quarantined evidence. Do not promote it to
   `validated`, use it to fulfill approval, or delete it. Investigate the
   tenant/experiment/variant/source-metric relationship and retain the record
   for audit or incident response.
4. `unverified_legacy` is only a migration/previous-writer input state. The
   compatibility trigger promotes it to `validated` only when the complete
   relationship is authoritative. A row that remains unverified blocks rollout
   completion and requires investigation; do not update it manually.
5. An effect start without an authorization snapshot is legacy quarantined
   state and cannot be automatically reconciled. Confirm the provider outcome,
   prevent re-execution, and escalate for an explicit operator disposition.

#### Rollout and rollback decision

- Before rollout, record the query result sets above and quiesce governed
  workers if any migration is pending.
- Deploy migrations 044-049 in filename order, run the inspection, then deploy
  the current writer and inspect again.
- Migration 049 supports the immediately previous receipt writer only when its
  output contains a valid source metric and the full relationship resolves.
- Keep schema migrations in place during application rollback. If the rollback
  target predates that compatibility contract, quiesce governed effects first;
  otherwise it may create uncertain work or fail every promotion.
- Do not complete rollout or rollback while there are unexplained invalid,
  unverified, stale-started, or uncertain records. Preserve their rows and
  correlated events as the recovery audit trail.

---

## 3. Production Deployment

### Backend (Python Runtime)

1. Connect your GitHub repository
2. Set environment variables:
   - `LLM_PROVIDER=gemini`
   - `GOOGLE_API_KEY=your-key`
   - `GEMINI_MODEL=gemini-2.0-flash`
3. Deploy with: `uvicorn api.main:app --host 0.0.0.0 --port $PORT`

### Frontend (Vercel)

1. Connect `web/` directory
2. Set `NEXT_PUBLIC_API_URL` to your Railway backend URL
3. Set Clerk env vars (`NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY`, `CLERK_SECRET_KEY`,
   `NEXT_PUBLIC_CLERK_SIGN_IN_URL`, `NEXT_PUBLIC_CLERK_SIGN_UP_URL`,
   `NEXT_PUBLIC_CLERK_AFTER_SIGN_IN_URL`, `NEXT_PUBLIC_CLERK_AFTER_SIGN_UP_URL`)
4. Set the same high-entropy `OPERATOR_BFF_SIGNING_SECRET` on the web and API
   services. Set server-only `OPERATOR_API_URL` on the web service when the API
   has an internal address.
5. Set a distinct high-entropy `OPERATOR_COMMAND_BFF_SIGNING_SECRET` on both
   services for bounded conversational pause/resume/cancel confirmation. Do not reuse the
   read-only conversation secret; the assertion audiences are intentionally
   separate.
6. Apply migrations 058–060 and deploy the backend before enabling conversational
   cancellation in the frontend. The migration adds v3 tables and extends the
   history through separate v3 views while preserving v1/v2 rows, digests and
   original views. Rollback readers retain their original tables and views,
   which exclude v3 cancellation history.
   Migration 059 protects every durable v3 cancellation against later status
   writes, including runs without completion governance and receipts already
   created under migration 058.
   Migration 060 adds exact approve/reject review with separate v4 history views.
   Deploy backend verification of the action-bound schema-v2 assertion before
   enabling those controls in the UI. It uses the existing server-only command
   signing secret with a distinct action-review audience; no browser token or
   read assertion can authorize approval. Previous views exclude v4 history.
   Keep the database expansion during an application rollback.
7. Deploy automatically on push

### Vercel (Full‑stack) — Planned, Not Built

It is **not** currently configured to deploy the FastAPI backend on Vercel’s Python
runtime. This would require:
- Serverless adaptation of FastAPI routes.
- Replacing local SQLite with an external DB.
- Explicit Vercel config for functions.
- Runtime constraints testing for long experiment/simulation requests.

Consider this **planned** work rather than a supported deployment path today.

---

## 4. LLM Providers

Set `LLM_PROVIDER` to choose the language model:

| Provider | Environment Variables | Best For |
|----------|----------------------|----------|
| `openrouter` | `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` | Local dev (cost-effective) |
| `gemini` | `GOOGLE_API_KEY`, `GEMINI_MODEL` | Production (Gemini 2.0/3.0) |

---

## 5. Validation Runtime Terminology

The app uses two distinct validation signals in production:

1. **Synthetic validation signal**
- Provider/model-run validation jobs (BYOK).
- Modes:
  - `in_app_byok` (immediate)
  - `provider_openai_mcp` (provider-run via ChatGPT + callback)
  - `manual_fallback` (structured paste-back)
  - `provider_gemini_function` (contracted, currently not implemented at runtime)
- Purpose: fast screening and consistency checks.

2. **Observed reality signal**
- Manual/external logs of what actually surfaced on real platforms.
- Purpose: grounding and calibration of the loop.

Use observed reality signal as higher-trust evidence for rollout decisions.

### Provider-run synthetic validation env vars

Required to enable provider-run flow:
- `ENABLE_PROVIDER_VALIDATION_INTEGRATIONS=true`
- `BACKEND_PUBLIC_URL` (public backend URL used to build callback endpoint)
- `VALIDATION_CALLBACK_SIGNING_SECRET` (HMAC secret for callback signing/verification)
- `REGISTRY_APPROVAL_SIGNING_SECRET` (HMAC secret for registry ownership approval receipts; falls back to `AGENT_PRINCIPAL_SIGNING_SECRET` outside production)
- `AGENT_PRINCIPAL_SIGNING_SECRET` (HMAC secret for external/internal agent bearer tokens)

Optional:
- `VALIDATION_CALLBACK_TTL_SECONDS` (default: `900`)
- `AGENT_PRINCIPAL_TOKEN_TTL_SECONDS` (default: `3600`)
- `AGENT_PRINCIPAL_TOKEN_MAX_TTL_SECONDS` (default: `3600`)
- `AGENT_PRINCIPAL_TOKEN_AUDIENCE` (default: `agent-runtime`)
- `AGENT_PRINCIPAL_TOKEN_ISSUER` (default: `deep-dive-analysis-agentic-commerce-augmentation`)
- `OPENAI_MCP_LAUNCH_URL` (default: `https://chatgpt.com/`)
- `GEMINI_FUNCTION_LAUNCH_URL` (default: `https://gemini.google.com/`)

---

## 6. Attribution Exports

**Planned (not built):** attribution export utilities.

---

## 7. Health Checks

```bash
# Verify product search (requires client_id)
curl "http://localhost:8000/products/search?query=workspace&client_id=default"

# Verify conversation API
curl -X POST "http://localhost:8000/conversation/start" \
  -H "Content-Type: application/json" \
  -d '{"user_id": "test-user"}'

# Run test suite
make test
```

---
