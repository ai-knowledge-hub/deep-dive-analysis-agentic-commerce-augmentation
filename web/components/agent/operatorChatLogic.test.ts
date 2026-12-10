import { describe, expect, it } from "vitest";

import { buildCommandOutcome } from "./operatorChatLogic";
import { pendingOperatorDecision } from "./pendingOperatorDecision";
import type { OperatorCommandProposal } from "../../lib/operatorConversationTypes";

describe("operatorChatLogic", () => {
  it.each(["failed", "completed", "canceled", "cancelled"].flatMap((status) => ["approve", "reject", "pause", "resume", "cancel", "retry"].map((command) => ({ status, command }))))(
    "hides obsolete $command decisions for a $status run", ({ status, command }) => {
    const proposal = { proposal_id: "old-review", expires_at: "2099-01-01", command_type: command } as OperatorCommandProposal;
    expect(pendingOperatorDecision({ records: [{ proposal, receipt: null }], answer: proposal,
      receipt: null, dismissed: [], run: { id: "saved", client_id: "tenant", status }, actions: [] })).toBeNull();
  });
  it("uses linked-work wording for generic action results", () => {
    const outcome = buildCommandOutcome("step", {
      command: {
        id: "command-1",
        run_id: "run-1",
        sequence: 1,
        event_type: "operator_command_step",
        status: "executed",
      },
      run: {
        id: "run-1",
        client_id: "client-1",
        status: "running",
      },
      action: {
        id: "action-1",
        agent_run_id: "run-1",
        sequence: 1,
        status: "executed",
        capability_name: "recommend_next_action",
        outputs: {
          recommendation: "Review next safe action",
        },
      },
    });

    expect(outcome).toContain("Inspect the action results for linked work and decision details.");
    expect(outcome).not.toContain("output payload");
    expect(outcome).not.toContain("generated artifacts");
  });
});
