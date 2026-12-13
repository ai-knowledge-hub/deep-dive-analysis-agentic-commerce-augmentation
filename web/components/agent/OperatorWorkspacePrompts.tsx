import React from "react";
import type { AgentAction, AgentRun } from "../../lib/types";
import { workspaceActionLabel } from "../../lib/workspaceDisplay";
export function OperatorWorkspacePrompts({ run, actions, busy, send }: {
  run: AgentRun | null; actions: AgentAction[]; busy: boolean; send: (question: string) => void;
}) {
  if (!run || ["completed", "canceled", "failed"].includes(run.status ?? "")) return null;
  const pending = actions.find((action) => ["approved", "executing"].includes(action.status ?? ""));
  const checkpointWaiting = run.status === "paused" && pending?.status === "executing" && run.error?.includes("Paid responses are checkpointed");
  const next = pending ? undefined : [...actions].sort((a, b) => a.sequence - b.sequence).find((action) => action.status === "proposed");
  const approvedHint = run.status === "paused"
    ? "This step is approved. Review resuming the run before execution."
    : "Approval is recorded. Use Run next approved step to execute it.";
  return <div className="workspace-run-prompts">
    {pending && <p>{pending.status === "approved" ? approvedHint : "The current action has not completed. Inspect its execution or saved recovery before reviewing later actions."}</p>}
    {next && <button type="button" className="button button--ghost" disabled={busy} onClick={() => send(`Approve action ${next.id}`)}>Review action {next.sequence}: {workspaceActionLabel(next.capability_name)}</button>}
    <details><summary>Run controls</summary><div className="panel__actions">
      {!checkpointWaiting && <button type="button" className="button button--ghost button--sm" disabled={busy} onClick={() => send(run.status === "paused" ? "Resume this run" : "Pause this run")}>{run.status === "paused" ? "Review resume" : "Review pause"}</button>}
      <button type="button" className="button button--ghost button--sm" disabled={busy} onClick={() => send("Cancel this run")}>Review cancellation</button>
      {next && <button type="button" className="button button--ghost button--sm" disabled={busy} onClick={() => send(`Reject action ${next.id}`)}>Review rejection of action {next.sequence}</button>}
    </div><p className="workspace-note">Requests prepare a proposal. Confirm the exact decision separately. Started work can finish after pause; cancellation reverses no completed effect.</p></details>
  </div>;
}
