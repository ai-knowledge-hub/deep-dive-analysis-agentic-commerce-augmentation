import type { AgentAction, AgentRun } from "../../lib/types";
import type { OperatorCommandProposal, OperatorCommandReceipt, OperatorCommandRecord } from "../../lib/operatorConversationTypes";

// A saved review is a draft, never execution authority. Only the next still
// proposed action can bring an expired action review back into the workspace.
export function pendingOperatorDecision({ records, answer, receipt, dismissed, run, actions }: {
  records: OperatorCommandRecord[]; answer?: OperatorCommandProposal | null; receipt: OperatorCommandReceipt | null;
  dismissed: string[]; run: AgentRun | null; actions: AgentAction[];
}): OperatorCommandProposal | null {
  const terminal = Boolean(run && ["failed", "completed", "canceled", "cancelled"].includes(run.status ?? ""));
  // Terminal runs can still reconcile an existing effect; they cannot grant
  // approval or restart work through an obsolete pending control decision.
  const eligible = (proposal: OperatorCommandProposal) => !dismissed.includes(proposal.proposal_id)
    && (!terminal || proposal.command_type === "reconcile_effect");
  const live = (proposal: OperatorCommandProposal) => new Date(proposal.expires_at).getTime() > Date.now();
  const durable = records.find((record) => !record.receipt && live(record.proposal) && eligible(record.proposal));
  if (durable) return durable.proposal;
  if (answer && live(answer) && eligible(answer) && receipt?.proposal_id !== answer.proposal_id
    && !records.some((record) => record.proposal.proposal_id === answer.proposal_id && record.receipt)) return answer;
  if (!run || terminal) return null;
  const next = [...actions].sort((a, b) => a.sequence - b.sequence).find((action) => ["proposed", "approved", "executing"].includes(action.status ?? ""));
  if (next?.status !== "proposed") return null;
  return records.find((record) => !record.receipt && ["approve", "reject"].includes(record.proposal.command_type)
    && record.proposal.parameters.action_id === next.id && eligible(record.proposal))?.proposal ?? null;
}
