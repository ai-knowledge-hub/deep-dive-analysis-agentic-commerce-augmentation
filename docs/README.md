# Documentation Index

Status: current
Last verified: 2026-11-28
Owner: platform architecture
Baseline: local checkpoint over `d8298cf`; individual rows retain their own verification scope.

This is the authoritative documentation inventory. Every file under `docs/`
must appear exactly once below. A category defines how a document may be used;
status does not turn a reference or research snapshot into current authority.

## Category semantics

- `canonical-plan`: current delivery sequence and product/architecture scope.
- `durable-decision`: accepted decisions authoritative until superseded.
- `executable-governance`: normative safety, security, or quality material enforced by CI.
- `current-implementation`: verified description of code that exists now.
- `current-product-guide`: current operator, UX, or product behavior.
- `reference-design`: useful guidance that is not current implementation authority.
- `research-snapshot`: dated evidence; revalidate before using as current fact.
- `operational-record`: deployment, incident, or risk information.
- `historical`: retained context that must not direct current work.

Authority namespaces are closed by default: files under `docs/decisions/`
must be durable decisions, files under `docs/safety/` and `docs/security/`
must remain executable governance, and files under `docs/history/` must remain
historical. The first agentification checkpoint and completed cleanup plan are
also pinned as historical; moving them back into current authority requires an
explicit contract change, not an inventory edit.

## Authoritative inventory

The verification and baseline columns are mandatory for every non-historical
entry. The inventory row is the canonical metadata record; a document may
repeat that metadata in its own header for readability. `make docs-check`
validates this inventory and repository-local links.

| Path | Category / authority | Status | Purpose | Owner | Last verified | Baseline / supersession |
| --- | --- | --- | --- | --- | --- | --- |
| `docs/README.md` | executable-governance | current | Authoritative documentation inventory and category policy. | platform architecture | 2026-11-28 | Checkpoint inventory and local link verification; document-specific evidence remains scoped below. |
| `docs/agent-capability-map.md` | reference-design | reference | Map product verbs to agent skills, tools, and intended capabilities. | product and agent runtime | 2026-09-05 | Recheck implementation statuses before use. |
| `docs/design/agent-character-art-brief-v1.md` | reference-design | reference | Define original character concept prompts, editable asset handoff and a proposed Rive pilot. | product and design | 2026-10-14 | Issue 170 design exploration; final art, rig, model choice and editor connection remain unverified. |
| `docs/agent-first-modular-architecture-v1.md` | reference-design | reference | Describe the target modular agent-first architecture. | platform architecture | 2026-09-05 | Subordinate to Plan v2 and accepted ADRs. |
| `docs/agentic-layer.md` | current-implementation | current | Describe the implemented agent-runtime layer and remaining roadmap. | agent runtime | 2026-09-05 | `origin/main@96a1c23` |
| `docs/agentification-checkpoint.md` | historical | historical | Preserve the first agentification implementation checkpoint. | platform architecture | 2026-06-17 | Superseded by `docs/platform-modernisation-plan-v2.md`. |
| `docs/app-architecture.md` | current-implementation | current | Describe current application modules, data, and runtime boundaries. | platform architecture | 2026-11-28 | Entry points and grouped adapters rechecked against local Phase 2 workspace/result changes; existing completion lifecycle/API description retained. |
| `docs/architecture-learning-loop.md` | reference-design | reference | Explain the intended evidence, belief, memory, and calibration loop. | learning loop | 2026-12-03 | Implemented observation identity and heuristic-score contract; broader design remains reference. |
| `docs/chat-led-operator-console-spec.md` | reference-design | future-spec | Define the future chat-led operator-console interaction model. | product and design | 2026-09-05 | Current behavior lives in `docs/operator-experience.md`. |
| `docs/codebase-cleanup-and-modularisation-plan.md` | historical | historical | Preserve the completed cleanup and modularisation sequence. | platform architecture | 2026-05-06 | Superseded by `docs/platform-modernisation-plan-v2.md`. |
| `docs/debug/incidents-fixed.md` | operational-record | maintained | Retain resolved incidents and reusable failure lessons. | engineering operations | 2026-09-05 | Append-only operational context. |
| `docs/debug/2026-10-02-conversational-resume-verification.md` | operational-record | maintained | Record bounded Issue 158 review, tests, mutations and local browser evidence. | agent runtime | 2026-10-02 | Local resume implementation based on merged PR 157 at `54f9a66c3db9bd1983a08db2e99963359d2f94b3`; production deployment unverified. |
| `docs/debug/2026-10-03-conversational-cancel-verification.md` | operational-record | maintained | Record Issue 160 cancellation contracts, failure-space tests, review and local browser/restart evidence. | agent runtime | 2026-10-03 | Local branch based on merged PR 159 at `5de4a58904e82ae96626578e260ba0b70c5e33a0`; production rollout unverified. |
| `docs/debug/2026-10-04-conversational-action-review-verification.md` | operational-record | maintained | Record Issue 162 exact action review, atomic approval receipts, tests, mutations and browser/restart evidence. | agent runtime | 2026-10-04 | Local branch based on merged PR 161 at `cfc09b3d1458344b16acf09710b8f7724161a960`; production rollout unverified. |
| `docs/debug/2026-10-05-conversational-retry-verification.md` | operational-record | maintained | Record Issue 164 same-action retry, atomic receipts, effect-family and reconciliation fences, tests, mutations and browser evidence. | agent runtime | 2026-10-05 | Local branch based on merged PR 163 at `933082cafba533e5d93c68705d827107acdcd9a9`; production rollout unverified. |
| `docs/debug/2026-10-06-conversational-reconciliation-verification.md` | operational-record | maintained | Record Issue 166 exact historical evidence, atomic recovery receipts, failure-space tests, mutations and browser evidence. | agent runtime | 2026-10-08 | Local branch based on merged PR 165 at `813980b24ae272d4565e23b566146eff29114788`; production rollout unverified. |
| `docs/debug/2026-10-11-conversation-workspace-verification.md` | operational-record | maintained | Record Issue 168 workspace creation authority, atomic persistence, failure-space tests and browser evidence. | agent runtime | 2026-10-11 | Branch based on merged PR 167 at `0c55ed8f70526ec5cac7a70a4250d2a39d43692b`; local backend/frontend/gates and isolated browser acceptance verified; participant usability and production rollout unverified. |
| `docs/debug/2026-10-13-conversation-workspace-rereview.md` | operational-record | maintained | Record Issue 168 multi-tenant membership, control prerequisites and paginated conversation evidence fixes. | agent runtime | 2026-10-13 | Backend/frontend/gates and six bounded semantic mutations verified; providers, billing, browser acceptance and human usability unverified. |
| `docs/debug/open-risks.md` | operational-record | maintained | Track unresolved runtime and release risks. | engineering operations | 2026-09-05 | Review before release decisions. |
| `docs/debug/2026-10-15-workspace-integration-verification.md` | operational-record | maintained | Record live Home shell integration, authority parity, failure-space tests, isolated browser evidence and rollback. | product design and agent runtime | 2026-10-15 | Local integration; real provider objective and human usability remain pending. |
| `docs/debug/2026-10-14-workspace-screen-verification.md` | operational-record | maintained | Record isolated Issue 170 screens, interaction invariants and verification evidence. | product design and agent runtime | 2026-10-14 | Screen milestone; production integration, live objective and human usability remain pending. |
| `docs/debug/2026-10-24-phase2-live-pilot.md` | operational-record | maintained | Preserve the bounded live pilot, recovery and run-scoped result evidence. | agent runtime and product design | 2026-12-02 | Consolidated live outcomes, protected run identities, recovery constraints and local evidence locations; Phase 2 acceptance remains incomplete. |
| `docs/debug/2026-12-01-session-provider-verification.md` | operational-record | maintained | Record OpenRouter RAM session connections, reviewed model/budget binding, failure tests and local browser evidence. | agent runtime and product design | 2026-12-01 | Local backend/frontend, semantic probes and browser launch verified; live OAuth grant, inference and Phase 2 acceptance remain pending. |
| `docs/debug/2026-12-02-provider-accounting-boundary.md` | operational-record | maintained | Record provider-neutral accounting ports, the OpenRouter compatibility adapter and billing-pending classification. | agent runtime and platform architecture | 2026-12-02 | Offline provider substitution, legacy policy preservation and failure-space verification; no live acceptance certification. |
| `docs/debug/2026-12-13-saved-run-acceptance.md` | operational-record | maintained | Record merged-main saved-run preservation, browser handoff and remaining acceptance gaps. | agent runtime and product research | 2026-12-13 | Original-record copy, nine completed effects, ten reported charges, two presentation findings and explicit limits; no repeated paid calls. |
| `docs/decisions/0001-workflow-task-delegation-schema.md` | durable-decision | accepted | Define workflow, revision, task, attempt, delegation, result, and checkpoint semantics. | platform architecture and agent runtime | 2026-09-23 | Accepted Phase 1 contract; orchestration patterns selected by ADR 0003. |
| `docs/decisions/0002-evidence-result-completion-contracts.md` | durable-decision | accepted | Define exact evidence, validated result, independent criteria, completion decision, and lag-aware projection semantics. | platform architecture and agent runtime | 2026-09-23 | Slice 6a contract with Slices 6b-6d persistence, lifecycle, API, and control-plane integration. |
| `docs/decisions/0003-workflow-orchestration-pattern-adoption.md` | durable-decision | accepted | Adopt first-party graph-state projection and durable-history integrity patterns over portable workflow authority. | platform architecture, workflow kernel, and agent runtime | 2026-09-23 | Evidence-led Phase 1 decision at `origin/main@3264ce06641a80925b23d05c34da599928bfe837`. |
| `docs/decisions/README.md` | durable-decision | current | Index accepted architecture decisions. | platform architecture | 2026-09-23 | ADRs are authoritative until superseded. |
| `docs/decisions/0004-conversation-workspace-interaction.md` | durable-decision | accepted | Select the conversation-first workspace, assistant identity and optional inspector without changing execution authority. | product design and agent runtime | 2026-10-14 | Approved monochrome direction integrated locally with Home; provider and human acceptance remain pending. |
| `docs/deployment.md` | operational-record | current | Explain supported environments, migrations, rollout, and runtime operations. | engineering operations | 2026-12-04 | Guided capture API-before-web rollout and export privacy documented alongside migrations 066–067; deployment/provider acceptance remains unverified. |
| `docs/external-agent-job-contracts.md` | reference-design | current-contract | Describe the current machine-facing external-agent job API. | agent runtime and API | 2026-09-05 | Verify endpoint details against routes and tests. |
| `docs/external-integrations.md` | reference-design | reference | Inventory provider and protocol integrations. | integrations | 2026-09-05 | Some future sections remain explicitly planned. |
| `docs/history/README.md` | historical | historical | Index retained historical documents. | platform architecture | 2026-09-05 | Current authority begins at `docs/README.md`. |
| `docs/history/agent-first-migration-slice-rfc.md` | historical | historical | Preserve rationale for the first agent-first migration slice. | agent runtime | 2026-05-06 | Implemented and superseded by current runtime docs. |
| `docs/history/app-workflows.md` | historical | historical | Preserve the former lab-first workflow map. | product | 2026-05-06 | Superseded by `docs/operator-experience.md`. |
| `docs/history/experiment-flow-detailed.md` | historical | historical | Preserve detailed legacy experiment-flow behavior. | experiments | 2026-05-06 | Reference only. |
| `docs/history/pitch-deck.html` | historical | historical | Preserve the historical product presentation. | product | 2026-05-06 | Not engineering authority. |
| `docs/history/user-guide-complete.md` | historical | historical | Preserve the former human-led user guide. | product | 2026-05-06 | Superseded by `docs/operator-experience.md`. |
| `docs/operator-experience.md` | current-product-guide | current | Describe current operator behavior and intervention surfaces. | product and design | 2026-09-05 | `origin/main@96a1c23` |
| `docs/merchant-diagnostic-pilot.md` | reference-design | evaluation-plan | Define the merchant diagnostic offer, public TV demonstration, observed comparison and discovery/evidence contract. | product research | 2026-12-04 | Guided capture, provenance/review and compatibility documented; three supplied-packet assistant pairs retain unresolved evidence. Merchant discovery, independent confirmation and Phase 2 acceptance remain pending. |
| `docs/platform-modernisation-plan-v2.md` | canonical-plan | canonical | Define scope, beta boundaries, architecture direction, and delivery order. | platform architecture | 2026-11-28 | Sole forward execution plan; Home integration reconciled with Phase 2 acceptance still incomplete. |
| `docs/research/agent-harness-orchestration-notes-v1.md` | research-snapshot | snapshot | Record research on recursive, parallel, long-running, and continual harnesses. | platform architecture | 2026-08-10 | Revalidate external claims before decisions. |
| `docs/research/current-platform-whole-system-map-v1.md` | research-snapshot | snapshot | Preserve the pre-PR #120 whole-system map and post-#120 delta. | platform architecture | 2026-09-05 | Snapshot at 2026-08-25 plus delta at `origin/main@96a1c23`. |
| `docs/research/workflow-framework-portability-spike-v1.md` | research-snapshot | snapshot | Record the independent Slice 7d benchmark contract and measured framework evidence. | platform architecture and agent runtime | 2026-09-23 | Completed at `origin/main@3264ce06641a80925b23d05c34da599928bfe837`; decision accepted in ADR 0003. |
| `docs/safety/README.md` | executable-governance | current | Index the STPA analysis and executable safety catalog. | safety and platform architecture | 2026-09-05 | Enforced by `make safety-traceability-check`. |
| `docs/safety/safety-controls-v1.yaml` | executable-governance | normative | Define machine-checked safety traceability. | safety and platform architecture | 2026-09-05 | Schema v1, enforced by CI. |
| `docs/safety/stpa-workflow-control-analysis-v1.md` | executable-governance | accepted | Explain the STPA control structure, hazards, scenarios, and constraints. | safety and platform architecture | 2026-09-05 | Phase 1 safety baseline. |
| `docs/security/README.md` | executable-governance | current | Index the threat model, immutable authority, and security catalog. | security and platform architecture | 2026-09-05 | Enforced by `make security-traceability-check`. |
| `docs/security/agent-workflow-threat-model-v1.md` | executable-governance | accepted | Explain threats, boundaries, controls, release decisions, and response. | security and platform architecture | 2026-09-05 | Phase 1 security baseline. |
| `docs/security/security-controls-v1.yaml` | executable-governance | normative | Define machine-checked security traceability and owned gaps. | security and platform architecture | 2026-09-05 | Schema v1, enforced by CI. |
| `docs/terminology.md` | current-implementation | current | Define canonical platform and runtime vocabulary. | platform architecture | 2026-11-28 | Quick-start commands and primary routes reconciled; vocabulary retains its earlier baseline. |
| `docs/ui-control-plane-simplification-plan.md` | reference-design | remaining-roadmap | Retain completed UI context and the remaining roadmap. | product and design | 2026-11-28 | Routing-only Home proposal explicitly superseded by ADR 0004 and Plan v2; other design rationale retained. |
| `docs/ui-style-direction.md` | reference-design | current-rules | Define visual rules for the control-plane UI. | product and design | 2026-09-05 | Apply with the usability gate. |
| `docs/usability-simplification-gate.md` | executable-governance | current | Define UX review rules that hide runtime complexity by default. | product and design | 2026-09-05 | Used by `make web-ui-language-check`. |
| `docs/user-testing-plan.md` | reference-design | evaluation-plan | Define usability evaluation for the operator loop. | product and design | 2026-09-05 | Execute when evaluating UI changes. |
| `docs/ux-flow-schema.md` | reference-design | current-contract | Define cross-surface UX modes and operator/agent transitions. | product and design | 2026-11-28 | Conversation entry and separate creation/action confirmation reconciled with current Home; no new runtime authority. |

## Reading order

For forward work, start with the canonical plan, then the relevant ADR and
executable safety/security governance. Current implementation docs locate code.
Reference designs and research cannot override those authorities. Historical
documents preserve rationale only.

Repository links must be relative so they work in GitHub and every checkout.
Code-spanned paths are also checked for existence. When an incident or migration
record must name a path that no longer exists, prefix it explicitly with
`historical-path:` (for example,
`historical-path:infrastructure/db/old_adapter.py`).
Use `runtime-path:` for an operational location created outside the repository
(for example, `runtime-path:./tmp/local.db`). Unprefixed `./` and `../` values
are always treated as document-relative repository paths, including
extensionless files and directories.

The UX documents have deliberately separate responsibilities:

- `operator-experience.md`: current operator behavior;
- `usability-simplification-gate.md`: review and acceptance rules;
- `chat-led-operator-console-spec.md`: future chat-led interaction reference;
- `ui-control-plane-simplification-plan.md`: remaining UI roadmap only;
- `ux-flow-schema.md`: cross-surface interaction contract;
- `user-testing-plan.md`: evaluation method; and
- `ui-style-direction.md`: visual rules.
