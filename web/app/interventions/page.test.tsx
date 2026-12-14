import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import React, { type ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import InterventionsPage from "./page";

const pushMock = vi.fn();
const listAgentRunsMock = vi.fn();
const getAgentRunMock = vi.fn();
const getAgentRunEventsMock = vi.fn();
const decideAgentActionMock = vi.fn();
const controlAgentRunMock = vi.fn();
const issueAgentRunCommandMock = vi.fn();
const preflightAgentRunCommandMock = vi.fn();
const listAgentRuntimeRegistryMock = vi.fn();
const listOperatorConversationCommandsMock = vi.fn();
let searchParamsValue = "";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock }),
  useSearchParams: () => new URLSearchParams(searchParamsValue),
}));

vi.mock("@clerk/nextjs", () => ({
  useUser: () => ({ user: { id: "user-a" } }),
}));

vi.mock("../../components/layout/Sidebar", () => ({
  Sidebar: () => null,
}));

vi.mock("../../components/layout/DetailHeader", () => ({
  DetailHeader: ({
    title,
    backLabel,
    onBack,
    actions,
  }: {
    title: string;
    backLabel?: string;
    onBack?: () => void;
    actions?: ReactNode;
  }) => (
    <header>
      <h1>{title}</h1>
      {backLabel && onBack ? <button onClick={onBack}>{backLabel}</button> : null}
      {actions}
    </header>
  ),
}));

vi.mock("../../lib/api", () => ({
  listAgentRuns: (...args: unknown[]) => listAgentRunsMock(...args),
  getAgentRun: (...args: unknown[]) => getAgentRunMock(...args),
  getAgentRunEvents: (...args: unknown[]) => getAgentRunEventsMock(...args),
  decideAgentAction: (...args: unknown[]) => decideAgentActionMock(...args),
  controlAgentRun: (...args: unknown[]) => controlAgentRunMock(...args),
  issueAgentRunCommand: (...args: unknown[]) => issueAgentRunCommandMock(...args),
  listAgentRuntimeRegistry: (...args: unknown[]) => listAgentRuntimeRegistryMock(...args),
  listOperatorConversationCommands: (...args: unknown[]) =>
    listOperatorConversationCommandsMock(...args),
  preflightAgentRunCommand: (...args: unknown[]) =>
    preflightAgentRunCommandMock(...args),
}));

describe("InterventionsPage", () => {
  beforeEach(() => {
    Element.prototype.scrollIntoView = vi.fn();
    pushMock.mockReset();
    listAgentRunsMock.mockReset();
    getAgentRunMock.mockReset();
    getAgentRunEventsMock.mockReset();
    decideAgentActionMock.mockReset();
    controlAgentRunMock.mockReset();
    issueAgentRunCommandMock.mockReset();
    preflightAgentRunCommandMock.mockReset();
    listAgentRuntimeRegistryMock.mockReset();
    listOperatorConversationCommandsMock.mockReset();
    listOperatorConversationCommandsMock.mockResolvedValue({
      contract: "operator-command-record-list.v1",
      run_id: "run-1",
      records: [],
      count: 0,
      total_count: 0,
      page: {
        limit: 50,
        returned_count: 0,
        total_count: 0,
        has_more: false,
        next_cursor: null,
      },
      completeness: {
        state: "complete",
        included_count: 0,
        total_count: 0,
        reason: null,
      },
    });
    searchParamsValue = "";

    listAgentRunsMock.mockResolvedValue({
      runs: [
        {
          id: "run-1",
          experiment_id: "exp-failed",
          harness_id: "safe_autonomy_b2b",
          policy_profile_id: "human_approval_required",
          run_mode: "plan_only",
          status: "failed",
          state: "validation_completed",
        },
        {
          id: "run-2",
          experiment_id: "exp-approve",
          harness_id: "safe_autonomy_b2b",
          policy_profile_id: "human_approval_required",
          run_mode: "plan_only",
          status: "planned",
          state: "variants_ready",
        },
        {
          id: "run-3",
          experiment_id: "exp-retry",
          harness_id: "safe_autonomy_b2b",
          policy_profile_id: "human_approval_required",
          run_mode: "plan_only",
          status: "planned",
          state: "variants_ready",
        },
        {
          id: "run-4",
          experiment_id: "exp-active",
          harness_id: "operator_supervised",
          policy_profile_id: "human_approval_required",
          run_mode: "auto_execute_safe",
          status: "running",
          state: "experiment_run_completed",
        },
      ],
    });

    listAgentRuntimeRegistryMock.mockResolvedValue({
      skills: [],
      tools: [],
      capabilities: [],
      skill_ids_by_tool: {},
      policy_profiles: [],
      harness_profiles: [
        {
          id: "safe_autonomy_b2b",
          name: "Safe Autonomy B2B",
          description: "Auto-executes low-risk work and escalates risky changes.",
          default_run_mode: "auto_execute_safe",
          default_policy_profile_id: "human_approval_required",
          retry_strategy: "last_safe_checkpoint",
          fallback_order: ["registry_recovery_template", "operator_intervention"],
          approval_strategy: "auto_low_risk_human_governed_high_risk",
          memory_policy: "trace_scoped",
          stopping_conditions: ["budget_exhausted", "policy_violation"],
        },
        {
          id: "operator_supervised",
          name: "Operator Supervised",
          description: "Keeps execution gated by a human operator.",
          default_run_mode: "plan_only",
          default_policy_profile_id: "human_approval_required",
          retry_strategy: "manual_review",
          fallback_order: ["operator_intervention"],
          approval_strategy: "human_approval_required",
          memory_policy: "trace_scoped",
          stopping_conditions: ["operator_pause"],
        },
      ],
    });

    getAgentRunMock.mockImplementation(async (runId: string) => {
      if (runId === "run-2") {
        return {
          run: { id: runId },
          actions: [
            {
              id: "act-approve",
              sequence: 1,
              status: "proposed",
              capability_name: "publish_copy_revision",
              rationale: "Publish the winning revision.",
            },
          ],
        };
      }
      if (runId === "run-3") {
        return {
          run: { id: runId },
          actions: [
            {
              id: "act-approved",
              sequence: 1,
              status: "approved",
              capability_name: "run_variant",
              rationale: "Ready for the next run step.",
            },
          ],
        };
      }
      return { run: { id: runId }, actions: [] };
    });

    getAgentRunEventsMock.mockImplementation(async (runId: string) => {
      if (runId === "run-1") {
        return {
          events: [
            {
              id: "evt-failed",
              status: "failed",
              note: "Validation provider failed.",
              timestamp: "2026-03-18T10:00:00Z",
            },
          ],
        };
      }
      if (runId === "run-2") {
        return {
          events: [
            {
              id: "evt-policy",
              status: "failed",
              is_policy_event: true,
              note: "Policy blocked publishing without review.",
              timestamp: "2026-03-18T11:00:00Z",
            },
          ],
        };
      }
      if (runId === "run-4") {
        return {
          events: [
            {
              id: "evt-running",
              status: "executing",
              note: "Executing active step.",
              timestamp: "2026-03-18T12:00:00Z",
            },
          ],
        };
      }
      if (runId === "run-3") {
        return {
          events: [
            {
              id: "evt-retry-proposed",
              event_type: "action_retry_proposed",
              status: "proposed",
              capability_name: "run_variant",
              effect_class: "write_low_risk",
              note: "Retry action proposed by operator chat",
              timestamp: "2026-03-18T11:30:00Z",
            },
            {
              id: "evt-recovery-proposed",
              action_id: "act-failed-source",
              event_type: "action_recovery_proposed",
              status: "proposed",
              capability_name: "recommend_next_action",
              effect_class: "recommend",
              note: "Recovery action proposed by operator change-plan command",
              anchors: {
                rollback_guidance:
                  "Low-risk writes can usually be superseded by a later action.",
                compensating_actions: [
                  {
                    label: "Ask policy for the safest compensating next action",
                    capability_name: "recommend_next_action",
                  },
                ],
              },
              timestamp: "2026-03-18T11:31:00Z",
            },
          ],
        };
      }
      return { events: [] };
    });

    decideAgentActionMock.mockResolvedValue({
      action: { id: "act-approve", status: "approved" },
    });
    controlAgentRunMock.mockResolvedValue({
      run: { id: "run-3" },
      message: "Queued control action.",
    });
    issueAgentRunCommandMock.mockResolvedValue({
      command: {
        id: "evt-command",
        run_id: "run-3",
        sequence: 0,
        event_type: "operator_command_change_plan",
        status: "completed",
      },
      run: { id: "run-3" },
    });
    preflightAgentRunCommandMock.mockResolvedValue({
      preflight: {
        allowed: true,
        command_type: "change_plan",
        risk_level: "medium",
        requires_confirmation: true,
        requires_approval: true,
        effect_class: "recommend",
        tool_id: "policy.recommend_next_action",
        skill_id: "recommend",
        side_effects: ["create_experiment_recommendation"],
        blockers: [],
        warnings: [
          "Change-plan creates a proposed recovery action for operator review.",
        ],
        rollback_guidance:
          "Low-risk writes can usually be superseded by a later action.",
        summary: "Preflight passed with medium risk.",
      },
      run: { id: "run-3" },
      action: null,
    });
  });


  it("shows the creation receipt without adding an operator command intervention", async () => {
    const base = await listOperatorConversationCommandsMock();
    searchParamsValue = "run_id=run-1";
    listOperatorConversationCommandsMock.mockResolvedValue({ ...base, creation_decision: {
      proposal: { proposal_id: "creation", session_id: "session", proposal_digest: "c".repeat(64), expires_at: "2099-01-01", preflight: {
        scope: { product: "Product", experiment: "Experiment" }, execution_posture: "Approval required",
        parameters: { objective: { goal: "Improve performance" }, experiment_id: "exp-1", budgets: { max_actions: 12, max_variant_runs: 1, max_cost_usd: 5 } }, plan: [] } },
      receipt: { receipt_id: "created", receipt_digest: "d".repeat(64), run_id: "run-1", acknowledgement: "governed_run_created" },
    } });
    render(<InterventionsPage />);
    expect(await screen.findByRole("heading", { name: "Run created" })).toBeInTheDocument();
    expect(screen.getByText(/does not mean the objective is complete/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirm and create run" })).not.toBeInTheDocument();
  });

  it("renders escalation, approval, retry, and pause queues", async () => {
    render(<InterventionsPage />);

    await waitFor(() => expect(listAgentRunsMock).toHaveBeenCalled());
    expect(listAgentRuntimeRegistryMock).toHaveBeenCalledWith("user-a");

    expect(
      (await screen.findAllByText(/Experiment exp-fail needs manual recovery/i))[0],
    ).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Queue sections" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approvals (1)" })).toBeInTheDocument();
    expect(screen.getAllByText(/Recovery/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Resume/i).length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "Review approval" })).toBeInTheDocument();
    expect(
      screen.getByText(/Experiment exp-appr · publish copy revision/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/publish_copy_revision/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Skill:/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/Tool:/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/legacy/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/unmapped/i)).not.toBeInTheDocument();
    expect(
      screen.getByText(/Execution is a separate step/i),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/publish copy revision/i).length).toBeGreaterThan(0);
    expect(
      screen.getByText(/The run will need a different next action/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Experiment exp-retr is ready to resume/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/the run continues with the approved work/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/review the run before moving it forward/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Experiment exp-retr has a retry proposal/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Experiment exp-retr has a recovery proposal/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/Signal:\s*Retry proposal/i)).toBeInTheDocument();
    expect(screen.getByText(/Signal:\s*Recovery proposal/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Status:\s*Proposed/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Risk:\s*medium/i).length).toBeGreaterThan(0);
    expect(screen.queryByText(/action_retry_proposed/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/write_low_risk/i)).not.toBeInTheDocument();
    expect(
      screen.getByText(/Recovery path: Low-risk writes can usually be superseded/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Recovery action: Ask policy for the safest/i),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/Execution posture/i)[0]).toBeInTheDocument();
    expect(screen.getAllByText(/Safe Autonomy B2B/i)[0]).toBeInTheDocument();
    expect(
      screen.getAllByText(/tool contract recovery template -> operator intervention/i)[0],
    ).toBeInTheDocument();
    expect(screen.getByText(/last safe checkpoint/i)).toBeInTheDocument();
    expect(screen.getByText(/operator pause/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Experiment exp-acti is executing/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/to hold the next step/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/end the run. Work already in progress may continue/i),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/variants ready/i).length).toBeGreaterThan(0);
    expect(screen.queryByText(/variants_ready/i)).not.toBeInTheDocument();
  });

  it.each(["pause", "resume", "cancel"] as const)("renders durable conversational proposals and exact receipts", async (commandType) => {
    listOperatorConversationCommandsMock.mockImplementation(async (runId: string) => ({
      contract: "operator-command-record-list.v1",
      run_id: runId,
      count: runId === "run-4" ? 1 : 0,
      total_count: runId === "run-4" ? 1 : 0,
      page: {
        limit: 50,
        returned_count: runId === "run-4" ? 1 : 0,
        total_count: runId === "run-4" ? 1 : 0,
        has_more: false,
        next_cursor: null,
      },
      completeness: {
        state: "complete",
        included_count: runId === "run-4" ? 1 : 0,
        total_count: runId === "run-4" ? 1 : 0,
        reason: null,
      },
      records:
        runId === "run-4"
          ? [
              {
                proposal: {
                  contract: "workflow.operator-command-proposal.v1",
                  proposal_id: "proposal-pause-1",
                  proposal_digest: "b".repeat(64),
                  tenant_id: "client-1",
                  principal_id: "human:user-a",
                  run_id: "run-4",
                  command_type: commandType,
                  parameters: {},
                  source: {
                    active_graph_revision: 1,
                    run_status: "running",
                    run_state: "active",
                    snapshot_digest: "a".repeat(64),
                  },
                  preflight: { digest: "c".repeat(64), result: { allowed: true } },
                  idempotency_key: "operator-pause:proposal-pause-1",
                  issued_at: "2026-09-30T10:00:00Z",
                  expires_at: "2026-09-30T10:05:00Z",
                  consequences: [],
                },
                receipt: {
                  contract: "workflow.operator-command-receipt.v1",
                  receipt_id: "receipt-pause-1",
                  proposal_id: "proposal-pause-1",
                  proposal_digest: "b".repeat(64),
                  run_id: "run-4",
                  command_type: commandType,
                  outcome: commandType === "cancel" ? "canceled" : commandType === "pause" ? "paused" : "planned",
                  resulting_run_status: commandType === "cancel" ? "canceled" : commandType === "pause" ? "paused" : "planned",
                  event_ids: { command: "event-command-1", lifecycle: "event-pause-1" },
                  acknowledgement: commandType === "cancel" ? "control_plane_canceled" : commandType === "pause" ? "control_plane_paused" : "control_plane_resume_eligible",
                  propagation_state: "runtime_propagation_not_certified",
                  completed_at: "2026-09-30T10:01:00Z",
                  receipt_digest: "d".repeat(64),
                },
              },
            ]
          : [],
    }));

    render(<InterventionsPage />);

    expect(await screen.findByText(new RegExp(`${commandType} command completed`, "i"))).toBeInTheDocument();
    expect(screen.getByText(/proposal-pause-1/i)).toBeInTheDocument();
    expect(screen.getByText(/receipt-pause-1/i)).toBeInTheDocument();
    expect(screen.getByText(commandType === "cancel" ? /control plane canceled/i : commandType === "pause" ? /control plane paused/i : /control plane resume eligible/i)).toBeInTheDocument();
  });

  it("loads the exact run referenced by a receipt when it is absent from the queue", async () => {
    searchParamsValue = "run_id=run-17";
    getAgentRunMock.mockImplementation(async (runId: string) => ({
      run: {
        id: runId,
        experiment_id: runId === "run-17" ? "exp-17" : `exp-${runId}`,
        harness_id: "operator_supervised",
        policy_profile_id: "human_approval_required",
        run_mode: "plan_only",
        status: "paused",
        state: "active",
      },
      actions: [],
    }));
    listOperatorConversationCommandsMock.mockImplementation(async (runId: string) => {
      const records =
        runId === "run-17"
          ? [
              {
                proposal: {
                  contract: "workflow.operator-command-proposal.v1",
                  proposal_id: "proposal-run-17",
                  proposal_digest: "b".repeat(64),
                  tenant_id: "client-1",
                  principal_id: "human:user-a",
                  run_id: "run-17",
                  command_type: "pause",
                  parameters: {},
                  source: {
                    active_graph_revision: 1,
                    run_status: "running",
                    run_state: "active",
                    snapshot_digest: "a".repeat(64),
                  },
                  preflight: { digest: "c".repeat(64), result: { allowed: true } },
                  idempotency_key: "operator-pause:proposal-run-17",
                  issued_at: "2026-09-30T10:00:00Z",
                  expires_at: "2026-09-30T10:05:00Z",
                  consequences: [],
                },
                receipt: null,
              },
            ]
          : [];
      return {
        contract: "operator-command-record-list.v1",
        run_id: runId,
        records,
        count: records.length,
        total_count: records.length,
        page: {
          limit: 50,
          returned_count: records.length,
          total_count: records.length,
          has_more: false,
          next_cursor: null,
        },
        completeness: {
          state: "complete",
          included_count: records.length,
          total_count: records.length,
          reason: null,
        },
      };
    });

    render(<InterventionsPage />);

    expect(await screen.findByText(/proposal-run-17/i)).toBeInTheDocument();
    expect(getAgentRunMock).toHaveBeenCalledWith("run-17", { limit: 50 }, "user-a");
    expect(listOperatorConversationCommandsMock).toHaveBeenCalledWith("run-17", {
      cursor: null,
    });
  });

  it("reports an unavailable durable command projection instead of hiding it", async () => {
    listOperatorConversationCommandsMock.mockRejectedValue(
      new Error("command projection unavailable"),
    );

    render(<InterventionsPage />);

    expect(
      await screen.findByText(/Durable operator command history is unavailable/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/counts may be incomplete/i)).toBeInTheDocument();
  });

  it("reports paginated durable command history instead of presenting it as complete", async () => {
    listOperatorConversationCommandsMock.mockImplementation(async (runId: string) => ({
      contract: "operator-command-record-list.v1",
      run_id: runId,
      records: [],
      count: 0,
      total_count: runId === "run-4" ? 51 : 0,
      page: {
        limit: 50,
        returned_count: 0,
        total_count: runId === "run-4" ? 51 : 0,
        has_more: runId === "run-4",
        next_cursor: runId === "run-4" ? "older-run-4" : null,
      },
      completeness: {
        state: runId === "run-4" ? "partial" : "complete",
        included_count: 0,
        total_count: runId === "run-4" ? 51 : 0,
        reason: runId === "run-4" ? "additional_pages_available" : null,
      },
    }));

    render(<InterventionsPage />);

    expect(
      await screen.findByText(/Showing only the newest durable operator commands/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/Older proposal and receipt evidence remains available/i)).toBeInTheDocument();
  });

  it("approves queued actions from the interventions queue", async () => {
    const user = userEvent.setup();
    render(<InterventionsPage />);

    await screen.findByText(/Experiment exp-appr · publish copy revision/i);
    await user.click(screen.getByRole("button", { name: "Approve" }));

    await waitFor(() => {
      expect(decideAgentActionMock).toHaveBeenCalledWith(
        "act-approve",
        { decision: "approve" },
        "user-a",
      );
    });
  });

  it("runs resume and pause controls from the interventions queue", async () => {
    const user = userEvent.setup();
    render(<InterventionsPage />);

    await screen.findByText(/Experiment exp-retr is ready to resume/i);

    await user.click(screen.getByRole("button", { name: "Resume run" }));
    await waitFor(() => {
      expect(controlAgentRunMock).toHaveBeenCalledWith("run-3", "start", "user-a");
    });

    await user.click(screen.getByRole("button", { name: "Pause run" }));
    await waitFor(() => {
      expect(controlAgentRunMock).toHaveBeenCalledWith("run-4", "pause", "user-a");
    });
  });

  it("creates recovery proposals from command-originated recommendations", async () => {
    const user = userEvent.setup();
    render(<InterventionsPage />);

    await screen.findByText(/Recovery action: Ask policy for the safest/i);
    await user.click(
      screen.getByRole("button", { name: /Create recovery proposal/i }),
    );

    await waitFor(() => {
      expect(preflightAgentRunCommandMock).toHaveBeenCalledWith(
        "run-3",
        {
          command_type: "change_plan",
          action_id: "act-failed-source",
          message: "Ask policy for the safest compensating next action",
          metadata: {
            recovery_strategy: "compensating_action",
            capability_name: "recommend_next_action",
            source_event_id: "evt-recovery-proposed",
            compensating_priority: undefined,
            compensating_rationale: undefined,
            inputs: { experiment_id: "exp-retry" },
          },
        },
        "user-a",
      );
    });
    expect(await screen.findByText(/safety check passed with medium risk/i)).toBeInTheDocument();
    expect(screen.getByText(/Click again to confirm recovery proposal creation/i)).toBeInTheDocument();
    expect(issueAgentRunCommandMock).not.toHaveBeenCalled();

    await user.click(
      screen.getByRole("button", { name: /Confirm recovery proposal/i }),
    );

    await waitFor(() => {
      expect(issueAgentRunCommandMock).toHaveBeenCalledWith(
        "run-3",
        {
          command_type: "change_plan",
          action_id: "act-failed-source",
          message: "Ask policy for the safest compensating next action",
          metadata: {
            recovery_strategy: "compensating_action",
            capability_name: "recommend_next_action",
            source_event_id: "evt-recovery-proposed",
            compensating_priority: undefined,
            compensating_rationale: undefined,
            inputs: { experiment_id: "exp-retry" },
          },
        },
        "user-a",
      );
    });
    expect(
      await screen.findByText(/Recovery proposal created for recommend next action/i),
    ).toBeInTheDocument();
    expect(
      screen.queryByText(/Recovery proposal created for recommend_next_action/i),
    ).not.toBeInTheDocument();
  });

  it("scopes interventions to the selected run when run_id is provided", async () => {
    searchParamsValue = "run_id=run-2";
    const user = userEvent.setup();
    render(<InterventionsPage />);

    expect(await screen.findByRole("button", { name: "Approvals (1)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Show all runs" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Pauses/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/for run/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/^run-2$/i)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Review approval" })).toBeInTheDocument();
    expect(screen.getByText(/Experiment exp-appr · publish copy revision/i)).toBeInTheDocument();
    expect(
      screen.queryByText(/^Experiment exp-fail needs manual recovery$/i),
    ).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Back to selected run/i }));
    expect(pushMock).toHaveBeenCalledWith("/runs?run_id=run-2");
  });

  it("focuses the exact highest-priority approval without deciding or controlling the run", async () => {
    searchParamsValue = "run_id=run-2";
    getAgentRunMock.mockImplementation(async (id) => ({
      run: { id },
      actions: id === "run-2" ? [
        { id: "other", status: "proposed", capability_name: "run_variant" },
        { id: "target", status: "proposed", capability_name: "publish_copy_revision" },
      ] : [],
    }));
    const user = userEvent.setup();
    render(<InterventionsPage />);
    await user.click(await screen.findByRole("button", { name: "Review approval" }));
    expect(screen.getByRole("article", { name: /publish copy revision/i })).toHaveFocus();
    expect(decideAgentActionMock).not.toHaveBeenCalled();
    expect(controlAgentRunMock).not.toHaveBeenCalled();
    expect(issueAgentRunCommandMock).not.toHaveBeenCalled();
    expect(pushMock).not.toHaveBeenCalled();
  });

  it.each([
    ["run-1", "Review escalation", /manual recovery/i],
    ["run-3", "Review run controls", /ready to resume/i],
    ["run-4", "Review pause options", /is executing/i],
  ] as const)("reviews %s without executing work", async (id, label, title) => {
    searchParamsValue = `run_id=${id}`;
    getAgentRunEventsMock.mockResolvedValue({ events: [] });
    const user = userEvent.setup();
    render(<InterventionsPage />);
    await user.click(await screen.findByRole("button", { name: label }));
    expect(screen.getByRole("article", { name: title })).toHaveFocus();
    expect(controlAgentRunMock).not.toHaveBeenCalled();
    expect(issueAgentRunCommandMock).not.toHaveBeenCalled();
    expect(preflightAgentRunCommandMock).not.toHaveBeenCalled();
  });

  it("reviews a recovery command without starting a proposal", async () => {
    searchParamsValue = "run_id=run-3";
    getAgentRunMock.mockImplementation(async (id) => ({ run: { id }, actions: [] }));
    const user = userEvent.setup();
    render(<InterventionsPage />);
    await user.click(await screen.findByRole("button", { name: "Review command" }));
    expect(screen.getByRole("article", { name: /has a retry proposal/i })).toHaveFocus();
    expect(issueAgentRunCommandMock).not.toHaveBeenCalled();
    expect(preflightAgentRunCommandMock).not.toHaveBeenCalled();
  });

  it("keeps an unavailable command history distinct from an empty queue", async () => {
    listAgentRunsMock.mockResolvedValue({ runs: [{ id: "completed", status: "completed" }] });
    listOperatorConversationCommandsMock.mockRejectedValueOnce(new Error("unavailable"));
    const user = userEvent.setup();
    render(<InterventionsPage />);
    expect(await screen.findByText("Queue partially available")).toBeInTheDocument();
    expect(screen.queryByText("No decisions waiting")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByText("No decisions waiting")).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Queue sections" })).not.toBeInTheDocument();
  });

  it("does not offer stale decisions after a failed refresh", async () => {
    const user = userEvent.setup();
    render(<InterventionsPage />);
    await screen.findByRole("button", { name: "Review approval" });
    listAgentRunsMock.mockRejectedValueOnce(new Error("Queue unavailable"));
    await user.click(screen.getByRole("button", { name: "Refresh" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Queue unavailable");
    expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
    expect(screen.queryByText("No decisions waiting")).not.toBeInTheDocument();
  });
});
