# Saved-run smoke and acceptance review — 13 December 2026

Status: core saved-run smoke passed; both presentation findings addressed locally; Phase 2 acceptance remains open.
Baseline: merged `main` at `d268889` (PRs 182 and 184).
Branch: `codex/saved-run-acceptance`, in a separate Git worktree.

## Scope and containment

The in-app browser exercised the production-built frontend and real application
read routes against a SQLite backup of the original saved run. No result API
responses were mocked. Authentication used the saved owner's mock identity on
the isolated copy; this was not a fresh Clerk acceptance session. The UI work
checkout, its preview processes and its uncommitted files were not changed.

The preview used ports 3104/18764, fresh process-local signing secrets, no
provider credentials, no worker, an API wrapper rejecting mutation operations,
and blocked outgoing API sockets. Original database access was read-only.

## Saved execution evidence

Run: `459c7d29-05fa-42a4-a465-208a1c1b6d31`.
Conversation: `787bfea5-658e-4341-95a3-033d90f983f5`.
Experiment: `a36cece4-5354-432f-847e-a6e2fd80ef0c`.

| Independent persisted check | Result |
| --- | --- |
| Actions and effects | 9/9 actions executed with receipt references; 9/9 effects succeeded |
| Completion | Authoritative projection `complete`; outcome reader `current`, verified true |
| Requested and reported model | “openai/gpt-6.1-terra” for all 10 recorded requests |
| Charges | 10/10 observations reported; total **0.02014525 OpenRouter credits** |
| Original declared ceiling | 4.99 credits, within the requested 5-credit limit |
| Terminal budget seal | Absent; four access grants exist. Recorded charges are not a certified total invoice or hard-cap guarantee |
| Source preservation | All 120 original database table fingerprints unchanged |
| Isolated copy preservation | Only `principals` changed during identity resolution; execution, approvals, responses, accounting and completion tables unchanged |
| Network and execution | Zero attempted outbound API socket connections; no mutation request reached the preview API |

The reader verified the existing completion decision established by the earlier
receipt-only closure. No closure, approval, recovery, action or paid response was
repeated. Control and candidate each have three screened queries and zero wins;
their displayed average scores are 0.2983 and 0.3243. This is internal screening
and synthetic validation, not evidence of real buyer or merchant improvement.

## Browser and export checks

- Saved conversation renders its verified outcome, exact charges and explicit
  uncertainty without a provider connection. Reload and progress refresh retain it.
- The outcome jump focuses the outcome. Its heading landed at approximately
  232px on desktop (1280x720) and 147px on mobile (390x844), inside the viewport.
- The diagnostic link opens the exact saved experiment. Its diagnostic receives
  focus after loading; the
  heading landed at approximately 41px desktop and 35px mobile. No horizontal
  overflow was observed on either route at either tested width.
- Back to chat returns to the same outcome. An unsent draft survives the round
  trip; the test draft was cleared without sending it.
- **No diagnostic is frozen for this saved experiment.** The screen states that
  explicitly and offers no report download. No diagnostic was invented or frozen.
- A separate existing experiment (`59e043b2-6445-4b9f-bed1-de99c19bbfa7`) has an
  authored diagnostic with six authored assessments in three pairs. Its screen
  and 13,304-character API text export retain the authored-example label,
  unknown/unobserved stages, effective representations and independence limits.
  This is separate fixture evidence, not this run's diagnostic or real captures.
- The existing export button was activated. The in-app download event wait
  stalled and reset the automation context; a later direct activation completed,
  but no new file was observed in Downloads. **Browser file delivery remains
  unverified.** The application API's export payload was verified independently.

## Initial findings and acceptance gaps

1. **P2 — Label the experiment outcome score accurately.**
   `web/components/experiments/ExperimentOutcomeReview.tsx:48` displays
   `latestMetric.posterior` as `Confidence: 0.3144`. This run's metric identifies
   a heuristic belief score with `is_calibrated: false`; the neighboring variant
   card already uses the heuristic label. The existing component test explicitly
   expects `Confidence`, so passing it preserves the misleading label. Render
   the metric's score semantics and calibration limits consistently. Evidence:
   actual saved-data browser reproduction plus direct component inspection.
2. **P2 — Distinguish completed synthetic work from missing validation logs.**
   The chat correctly reports one completed synthetic validation job. The
   experiment screen still says no validation evidence is logged and recommends
   adding synthetic and/or observed validation. `web/app/experiments/ExperimentHistoryWorkspace.tsx:1262`
   and `web/components/experiments/FlowStatusPanel.tsx:161` derive this guidance from the separate experiment
   validation-log summary. Users can infer that the paid synthetic work must be
   repeated. Show completed synthetic jobs separately from missing observed or
   independent confirmation; do not promote synthetic completion to real-world
   evidence. Evidence: settled browser state and inspection of the separate readers.

The missing diagnostic is an evidence gap rather than a request to repeat this
completed run. Freeze/capture work requires a separately agreed scope. The
authored report cannot fill this gap or establish commercial improvement.

## Acceptance decision and next step

The saved execution and its read-only handoff have bounded operational evidence.
Full Phase 2 exit is not established: fresh Clerk read acceptance, actual browser
file delivery, the planned 5–7 human usability sessions, a saved-run diagnostic
with appropriate evidence, and independent/commercial confirmation remain open.
No new provider call is needed to address the two findings or test comprehension.
Review the two local evidence-presentation fixes, resolve browser export
verification, then run the human study while merchant discovery continues separately.

Local audit material is under
`runtime-path:/private/tmp/saved-run-acceptance-2026-12-13/`. It includes the
before/after table fingerprints, API request inventory, scoped read responses
and export payload. Raw databases, prompts, private identity and signing material
are not committed. The production build passed; this bounded smoke did not
rerun the full automated suites or make a live-provider acceptance call.

The initial smoke changed only this review, its inventory entry and the link
from the earlier pilot record. The following implementation was subsequently
authorized and remains isolated from the UI work branch.


## Follow-up fixes — 13 December 2026

Both initial findings are addressed in this branch. Outcome metrics now use the
same legacy/heuristic belief labels as the variant cards, including an explicit
calibration limit. The experiment validation summary counts completed synthetic
jobs with saved synthetic results in the exact tenant and experiment, independent
of recent-list limits. Duplicate results do not multiply job counts. Pending,
failed, result-less, observed and unclassified records do not become completed
synthetic evidence.

The next-action guidance, checkpoint, compact outcome and validation panel now
show that saved synthetic work separately from observed logs. Missing summary
or old-server synthetic metadata stays unknown. Independent confirmation remains
unverified. Existing observed-learning thresholds, execution-state phase gates,
approvals, effects, completion, budgets and provider execution are unchanged.
The shared validation-summary type was extracted without changing its existing
import path or increasing a size/complexity limit. No migration is required.

Verification: 414 frontend tests and production build passed; final focused
presentation rerun, lint and TypeScript checks passed. Three new backend
regressions plus 21 existing experiment, validation-linkage and outcome tests
passed. Four mocked desktop/mobile diagnostic handoff regressions also passed.
Two semantic mutations (tenant relationship deletion and source-class
weakening) were detected. Requirements, lint, architecture, bloat, entrypoints,
safety/security traceability and documentation gates passed. The fixed screen
was checked on the original-record copy at desktop and 390px mobile width; both
corrections were visible with no horizontal overflow. Saved completion remained
verified and charges remained 0.02014525 credits for ten requests. Full backend
suite, fresh Clerk acceptance and browser export delivery remain outside this
verification; the acceptance gaps above are not closed by these fixes.
