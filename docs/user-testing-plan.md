# User Testing Plan

Status: current
Last updated: 2026-12-12

This plan validates the chat-first operator journey before broader platform
development. The saved-outcome tasks below are the current primary study;
control-plane tasks remain useful comparison and drilldown exercises.

## Goal

Validate whether a new operator can understand and use the primary conversation
loop without needing to understand internal runtime mechanics.

The loop under test is:

```text
Conversation -> Review plan -> Approve a step -> Return to saved work -> Review outcome
```

## What We Need To Learn

1. Can a new operator tell what needs attention within 10 seconds?
2. Can they identify the recommended next action without scanning every panel?
3. Can they explain what the agent is doing and why?
4. Can they approve, reject, retry, or pause work with confidence?
5. Can they find supporting evidence or validation context when needed?
6. Do internal terms still leak into the primary workflow?
7. Does Lab feel like an advanced workspace rather than the product front door?

## Participants

Use 5-7 sessions before the next major platform slice:

- 2 commerce/growth operators
- 1 product or merchandising stakeholder
- 1 technical operator or solutions engineer
- 1 less technical user who understands the business goal but not the system

If only internal testers are available, separate them into:

- people familiar with the codebase
- people unfamiliar with the current UI

## Setup

Use seeded data that includes:

- at least one active run
- at least one failed or blocked run
- at least one approval-needed action
- at least one recovery proposal
- at least one validation result
- at least one insight/follow-up item

Avoid explaining backend concepts before the test. Give only the business
context:

> This product helps a commerce team supervise agent-run work that improves how
> products are represented, discovered, validated, and monitored.

## Tasks

### Task 1: First Landing

Start on `/`.

Ask:

- What do you think needs attention?
- Where would you click first?
- What do you expect will happen?

Pass signal:

- User can choose Inbox, Runs, Interventions, or Insights for a clear reason.

### Task 2: Triage Work

Open Inbox.

Ask the user to find the most important item and describe why it matters.

Pass signal:

- User can distinguish critical, review, and watching items without help.

### Task 3: Understand A Run

Open Runs and select an active or failed run.

Ask:

- What is the agent doing?
- What already happened?
- What is the next safe action?

Pass signal:

- User uses run state, action review, timeline, and chat without needing a
  technical explanation of registry, harness, receipts, or payloads.

### Task 4: Make A Human Decision

Open Interventions.

Ask the user to approve, reject, retry, or pause one item.

Pass signal:

- User can explain the risk and expected result before acting.

### Task 5: Review Outcome And Learning

Open Insights.

Ask:

- What changed?
- What should the team do next?

Pass signal:

- User can identify one useful follow-up without reading raw audit context.

### Task 6: Advanced Drilldown

Ask the user to find deeper simulation, evidence, experiment, or validation
context only after they request more detail.

Pass signal:

- User understands that Lab is available for deeper investigation, not required
  for every task.

## Observation Checklist

Record each issue with:

- screen
- task
- quote or behavior
- severity
- whether it blocks the primary loop

Severity:

- `P0`: user cannot continue
- `P1`: user chooses a risky or wrong action
- `P2`: user hesitates or needs explanation
- `P3`: wording or layout polish issue

## Metrics

Track:

- time to first correct click from `/`
- whether the user finds the highest-priority intervention
- whether the user can explain a selected run in their own words
- number of internal terms the user asks about
- number of times the user opens Lab before it is needed
- confidence rating after each task, 1-5

## Decision Gate

Before the next major platform slice:

- Fix all `P0` and `P1` findings.
- Batch `P2` findings into a focused UX cleanup PR.
- Keep `P3` findings for polish unless they repeat across users.

The next platform slice is safe to start only when users can complete the current
saved-outcome tasks and objective-to-supervision journey without moderator
explanation of internal runtime concepts.

## Phase 2.6 objective-to-supervision journey

Start at `/` with two tenant-owned experiments and enabled query batteries. Ask
participants to improve product performance without opening Lab. Observe whether
they choose the exact experiment, explain the reviewed plan and limits, and
understand that confirmation creates work without approving its actions. Reload
the saved conversation, locate the same creation receipt in Runs/Interventions,
approve a single action and explain its effect versus objective completion.
Challenge an expired proposal, missing query setup and a read-only participant.
Measure time to the next action and mistakes in scope/approval interpretation.
Automated browser acceptance is not participant evidence: retain the 5–7-session
usability gate and collect an approved end-to-end objective before Phase 3.

## Current saved-outcome tasks

Use a labelled demonstration with one completed run, one incomplete or
unavailable outcome, and partial accounting evidence. No participant needs to
make a paid call to test result comprehension. Explain which screens use
fixtures; keep any live-provider acceptance and participant evidence separate.

1. Open the saved conversation and find its outcome without visiting Lab.
2. Explain what finished, which control/candidate measurements belong to this
   run, and whether the findings establish actual buyer or merchant behaviour.
3. Explain the recorded charge and what a pending or missing charge means.
4. Find the uncertainty and choose a next decision. Ask whether that choice
   starts work or requires another reviewed plan.
5. Open the buyer diagnostic, distinguish its evidence from this run, and find
   its export. Explain what private prompts/responses an export may include.
6. Leave and return to the same conversation. Refresh progress and check that
   completed work, evidence and charges remain available without reconnection.

Record time to find the outcome, unaided explanation of scope/uncertainty/cost,
mistaken completion or lift claims, moderator interventions and the next step
chosen. A stale/unavailable summary must lead to refresh or investigation,
not repetition of paid work. Passing requires an unaided explanation of the
result, its limitations, recorded cost and next step. Automated tests or an
agent walkthrough do not count toward the 5–7 human sessions.
