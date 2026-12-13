import React from "react";
import type { WorkspaceHistory } from "../../lib/workspace";

export function RunProgress({ history, busy, refresh }: {
  history: WorkspaceHistory; busy: boolean; refresh: () => Promise<void>;
}) {
  const { actions, run, as_of, outcome, actions_has_more } = history;
  const ended = ["completed", "canceled", "cancelled"].includes(run?.status ?? "");
  const executed = actions.filter((item) => item.status === "executed").length;
  return <div className="workspace-run-progress">
    <strong>Run status: {run?.status}</strong>
    {actions.length > 0 && actions_has_more === false && <span>{executed} of {actions.length} {actions.length === 1 ? "step" : "steps"} executed</span>}
    <button type="button" disabled={busy} onClick={() => void refresh()}>Refresh run progress</button>
    {!ended && <a href="#workspace-next-step">Next step</a>}
    {(outcome || ended || run?.status === "failed") && <a href="#workspace-outcome">View saved outcome</a>}
    <small>{as_of ? `Last checked ${new Date(as_of).toLocaleString()}. ` : ""}Completion requires verified evidence.</small>
  </div>;
}
