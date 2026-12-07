# OpenRouter session connection verification

Status: supplementary evidence; Phase 2 live acceptance remains open.

This dated report describes the original `page_session` retention policy.
Explicit `until_expiry` demo connections now have a separate lifecycle; see the
[current deployment contract](../deployment.md#openrouter-session-demo-2026-12-01).

This slice adds AI providers to the account area, OAuth PKCE connection to
OpenRouter, the user's available text models, and explicit model selection for
new Home plans. Direct OpenAI session connections are outside this slice.

## Reach and invariants

| Boundary | Authority and enforcement | Evidence |
| --- | --- | --- |
| Browser → Next → API | Current Clerk human, tenant role and login session; separate signed audience binds operation and exact body. Cross-origin BFF POSTs reject before dispatch. | Provider BFF tests and signed-provider substitution tests. |
| OAuth return → RAM | One-use owner-bound state and PKCE verifier; fixed HTTPS provider endpoints, no redirects, bounded responses. Canceled/replaced pending exchanges cannot install late credentials. | PKCE, cancellation race, transport redaction and catalog filtering tests. |
| RAM → browser | Explicit public metadata only; no provider key or verifier. Revocation-only capability can forget one exact connection after logout, with no read or spend authority. | Owner isolation, revocation replacement tests, pagehide and storage tests. |
| Plan → run | Reviewed provider/model/ceiling/fingerprint bound to immutable creation decision. Another selected model changes future defaults only. | Durable DB checks and removal/substitution matrix. |
| Run → paid request | Live connection checked before claim and dispatch, native credit-only declaration required, existing exact approval/effect/lease gates retained. Context-local credentials override cached clients without global mutation. | Runtime receipts, usage records, expired access, disconnect, dispatch race and exact-action tests. |
| Enrollment → recovery | Creation and enrollment commit separately. Missing declaration blocks execution; Verify credit budget retries setup before any approval. One dedicated key cannot enroll another run. | Failed enrollment/retry and second-run tests. |
| Legacy → new runtime | No session binding means no session rebind. New demo flags affect new Home proposals; existing acceptance keeps its original enrollment/activation path. | Legacy compatibility tests and local acceptance checkpoint comparison. |

The relevant test files are
`tests/modules/test_session_provider_connections.py`,
`web/app/api/ai-providers/route.test.ts`,
`web/components/providers/AIProviders.test.tsx`, and
`web/components/workspace-ui/useWorkspaceFocus.test.tsx`.
Existing workspace, provider usage/budget, approval and runtime suites exercise
the unchanged authority boundaries alongside them.

## Counter-review and semantic probes

The strongest hidden assumption was that a browser connection remains usable by
durable background workers. It does not: this demo requires the same single API
process and an active visibility lease. Other processes and API restarts lose
access and cannot fall back to a platform key. Existing run history is durable;
the session's execution credential is deliberately unrecoverable.

Six isolated semantic mutations were rejected by focused tests: bypass immutable
binding comparison, bypass expiration, remove owner isolation, retain a cached
platform credential, ignore the exact requested action, and omit the dispatch
recheck after revocation during budget inspection. The mutable-model substitution
uses another valid catalog model, rather than an invalid identifier. A request
already dispatched can finish; disconnect does not undo its cost or effect.

Browser inspection found a nested modal keyboard issue: navigation consumed
Escape before native dialog cancellation. The outer focus trap now defers to
an open native dialog; a regression test checks Escape and Tab are not canceled
by the outer trap. The dialog uses native modal focus and restores its opener.
The custom Clerk menu action also shares the existing account action colors,
so its text remains readable against the dark account popover.

## Operational boundary

Credentials remain only in API process memory, with a one-hour maximum lifetime
and two-minute visibility lease. Pagehide/logout erasure is best effort, bounded
by that lease. No app file, database, browser storage or Next response persists
the session provider key. RAM-only does not certify physical memory erasure, swap/crash
dump behavior or centralized proxy redaction. Deployment must exclude sensitive
headers/bodies and OAuth query strings from logging.

The native v2 budget covers instrumented OpenRouter credits and excludes upstream
provider invoices. Use an OpenRouter account without separate upstream keys;
zero historical BYOK usage cannot prove account configuration. Spend reservations,
distributed cancellation, complete billing capture and broader SEC-16/SC-07
controls remain planned. This slice changes no immutable beta exclusions.

No live OAuth grant, model inference, approval or acceptance action is performed
as part of this verification. The current 5-credit acceptance run and its
immutable creation receipt remain reserved for the existing live acceptance work.

## Completed checks

- Full backend: **1,957 passed, 1 skipped** (optional real semantic alignment).
- Frontend: **269 tests passed**; lint, typecheck, UI language, complexity and
  production build passed through `make web-verify`.
- Requirements alignment, Python lint, architecture, bloat, script entrypoints,
  safety/security traceability, documentation and `git diff --check` passed.
- All six isolated semantic probes were killed by the intended tests.
- Real Clerk-backed local browser: both account entries open AI providers;
  native Escape restores focus without closing the navigation behind it;
  custom account-menu colors remain readable. Connect launches the official
  OpenRouter authorization flow with PKCE, a 5-credit limit and one-hour expiry.
  Closing that window returns the settings to disconnected. No grant was made.
- The existing acceptance run retains nine proposed actions, zero provider
  requests, its immutable creation receipt and v2 5-credit declaration. The
  only database change from the pre-feature backup is the human principal's
  normal authentication `updated_at` refresh. The original pilot DB is unchanged.

`uv`'s macOS configuration lookup crashed inside the sandbox; the same read-only
requirements check passed outside it. No dependency manifests were changed by
this feature. Runtime sources were copied into the existing isolated demo and
rebuilt, keeping platform provider keys disabled and leaving the reserved
acceptance key file unchanged. New session connections never use that key file.

## Live callback correction

The first real authorization returned a failed connection before a session key
appeared in OpenRouter. Inspection found that OpenRouter presents a canonical
callback URL without the app's original tenant query parameter, while the app
required that parameter. New callbacks place the tenant in the path; the
existing query route remains compatible. State and PKCE are still required,
and a conflicting path/query tenant is rejected before exchange. The real
retry must establish whether any further provider validation issue remains.

The result message now decodes only fixed failure categories so a rejected
exchange, expired request, missing app authentication or budget verification
failure can be distinguished without displaying codes, keys or upstream error
text. Focused tests cover callback scope, contradictions, missing state/code,
signed tenant/identity binding and sensitive-error redaction. The current
acceptance run is not rebound to a session key or advanced by this correction.

The corrected path callback was then verified with a real user authorization:
OpenRouter connected, the capped 5-credit session and filtered catalog appeared,
and model selection received a successful server acknowledgement. Closing and
reopening settings retained the connection and initial saved selection. The
user then chose the Terra family; the saved session model is
GPT-6.1 Terra (OpenRouter ID: openai/gpt-6.1-terra). The displayed hard expiry is 22:21 Europe/London on
2026-12-01; the visibility lease can expire earlier. No page reload, disconnect
or paid inference was used during this live check. The preserved acceptance run
still has nine proposed actions, zero provider requests and its unchanged
immutable creation/budget records. Its key/model binding was not replaced.

The callback correction passed 43 focused session tests, 277 frontend tests,
the complete web verification/build and applicable repository gates. The earlier
full backend run remains the 1,957-pass checkpoint above; it was not repeated for
the callback address and failure-message correction. OAuth grant and model
selection are now live-verified; paid execution and the rest of Phase 2 acceptance
remain pending.
