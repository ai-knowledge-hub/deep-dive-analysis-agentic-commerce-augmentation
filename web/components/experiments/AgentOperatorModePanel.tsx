"use client";

import React from "react";
import type { AgentRun } from "../../lib/types";
import { formatOperatorIdentifier } from "../../lib/operatorDisplayLanguage";

type Props = {
  latestAgentRun: AgentRun | null;
  hasSelectedExperiment: boolean;
  onOpenRuns: () => void;
};

export function AgentOperatorModePanel({
  latestAgentRun,
  hasSelectedExperiment,
  onOpenRuns,
}: Props) {
  const latestRunSummary = latestAgentRun
    ? `${latestAgentRun.status ?? "unknown"} · ${formatOperatorIdentifier(latestAgentRun.state)}`
    : "none yet";
  const runModeLabel = formatOperatorIdentifier(latestAgentRun?.run_mode ?? "plan_only");

  return (
    <details className="workspace-disclosure experiment-automation">
      <summary>Agent runs · {latestRunSummary} · Experimental</summary>
      <p className="panel__step-helper">
        Use governed automation to run approved capabilities on this experiment. The same protocol
        gates apply (saved evidence, baseline-first, approvals).
      </p>
      <div className="panel__meta-strip">
        <div>
          <strong>Run mode</strong>: {runModeLabel}
        </div>
      </div>
      <button type="button" className="button button--ghost" onClick={onOpenRuns}>
        {hasSelectedExperiment ? "View experiment runs" : "View all runs"}
      </button>
    </details>
  );
}
