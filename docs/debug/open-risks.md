# Debug Log: Open Risks / Watchlist

Purpose: track unresolved risks and monitoring items that could affect release stability.
Relationship: complements `docs/debug/incidents-fixed.md`.

---

## 1) SQLite thread-local connection lifecycle in long-running dev sessions

- Status: mitigated, monitor.
- Why it matters:
  - Per-thread connections fixed cross-thread misuse, but long-lived worker/thread churn can leave stale connection entries if runtime behavior changes.
- Trigger indicators:
  - New intermittent DB errors under concurrency.
  - Unexpected growth of DB file locks / write contention symptoms.
- Current mitigation:
  - Thread-local connection model in `shared/db/connection.py`.
  - Registry cleanup on `set_database_path`.
- Validation checks:
  1. Run repeated tenant switching + admin product listing + simulation fetches.
  2. Watch backend logs for `sqlite3.InterfaceError` / `SystemError`.

---

## 2) Legacy localStorage fallback paths

- Status: intentional temporary compatibility; cleanup pending.
- Why it matters:
  - Legacy fallback keys can mask stale data if not eventually removed.
- Trigger indicators:
  - User reports old data reappearing after upgrade/migration.
- Current mitigation:
  - Tenant-scoped primary keys with fallback read support.
- Validation checks:
  1. Fresh browser profile: verify only scoped keys are used.
  2. Existing profile with old keys: verify one-time restore then scoped writes.
- Planned follow-up:
  - Add migration version flag and remove fallback after one release cycle.

---

## 3) Incomplete backend installations and optional model availability

- Status: environment-dependent.
- Why it matters:
  - Test collection can fail when optional providers (e.g., Gemini SDK) are absent.
- Trigger indicators:
  - `ModuleNotFoundError` during `pytest` collection.
- Current mitigation:
  - The supported development environment is locked by `pyproject.toml` and
    `uv.lock`; `requirements.txt` is its hashed pip export. CI installs the full
    development environment and checks manifest agreement.
  - CI disables model downloads with `HF_HUB_OFFLINE=1` and
    `TRANSFORMERS_OFFLINE=1`, exercising the supported local/keyword fallback.
- Validation checks:
  1. Run `make requirements-check` and install the complete development environment
     before collecting the backend suite.
  2. Distinguish offline fallback verification from real embedding/provider
     acceptance. A focused run is not a substitute for full collection.

---

## 4) Multi-surface state consistency (history + page local state + tenant context)

- Status: improved, monitor.
- Why it matters:
  - App has multiple coordinated states (tenant selection, history drawer, page drafts).
- Trigger indicators:
  - Wrong session/entity shown after tenant switch.
  - Deleted items still visible in one surface.
- Current mitigation:
  - Tenant-scoped keys and history bulk-delete wiring.
- Validation checks:
  1. Tenant switch with open history drawer.
  2. Bulk delete across chat/simulation/experiment and verify immediate UI consistency.
  3. Hard refresh behavior per page.

---

## 5) API contract drift risk (frontend helper paths vs backend routes)

- Status: recurring risk in fast iteration.
- Why it matters:
  - UI 404s appear when helper paths diverge from route prefixes.
- Trigger indicators:
  - Repeated `API error 404` in panels that previously worked.
- Current mitigation:
  - Backend route tests and frontend helper-path tests in
    `web/lib/api/flow.test.ts` and `web/lib/api/core.test.ts`.
- Validation checks:
  1. Route smoke test for critical surfaces:
     - admin llm config
     - experiments list/create/run
     - validation create/run/log
     - overview summary/timeseries
  2. Retain helper-path assertions when routes change; browser smoke tests
     establish route rendering separately from API behavior.

---

## 7) Role coverage differs between operator and administrative surfaces

- Status: partially mitigated.
- Why it matters:
  - Administrative routes and tenant operator routes intentionally have different
    authority. New routes must choose and enforce the appropriate boundary.
- Trigger indicators:
  - Need to expose client-scoped operator actions to non-admin users.
- Current mitigation:
  - Added reusable RBAC hook functions:
    - `has_client_role(...)`
    - `require_client_role(...)`
  - Current admin operations remain admin-only.
  - Conversation/workspace routes already enforce current tenant roles through
    `require_client_role`; the first non-admin operator surface is implemented.
- Validation checks:
  1. Retain role, revoked-membership and tenant-substitution cases in
     `tests/test_operator_conversation_api.py` and
     `tests/modules/test_operator_workspace_review.py`.
  2. Ensure role comparisons are normalized/lowercase.

---

## 6) Browser extension/UI artifacts (spellcheck underlines, native select overlays)

- Status: non-blocking, UX-noise.
- Why it matters:
  - Can be mistaken for app defects during demos.
- Trigger indicators:
  - Red squiggles in text inputs.
  - Native select tooltips/menus that look inconsistent.
- Current mitigation:
  - Some UI simplifications already applied.
- Validation checks:
  1. Demo pass in clean browser profile/incognito.
  2. Confirm no functional errors in console for those interactions.

---

## Pre-release gate for this watchlist

1. Run tenant-switch smoke script covering all pages.
2. Run API route smoke checks (backend up, expected 200/4xx only).
3. Run frontend lint and targeted backend tests.
4. Perform one clean-browser demo pass (no cached legacy keys).
