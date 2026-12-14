import React from "react";
import type { AgentRun } from "../../lib/types";
import { formatOperatorIdentifier } from "../../lib/operatorDisplayLanguage";
import { formatAgentRunLabel } from "./agentRunLabels";
import { runAttentionLabel } from "./runAttention";

type RunCounters = {
  total: number;
  running: number;
  planned: number;
  failed: number;
  completed: number;
  approvals: number;
};

type RunSelectionRailProps = {
  runs: AgentRun[];
  selectedRunId: string | null;
  runCounters: RunCounters;
  onSelectRun: (runId: string) => void;
};

export function RunSelectionRail({
  runs,
  selectedRunId,
  runCounters,
  onSelectRun,
}: RunSelectionRailProps) {
  return (
    <div id="run-list" tabIndex={-1} className="control-surface control-surface--flat">
      <section className="control-section">
        <div className="control-section__header">
          <h3 className="control-section__title">Runs ({runCounters.total})</h3>
          <span className="panel__muted">Needs attention first</span>
        </div>
        <div className="control-data-list">
          {runs.map((run) => {
            const active = run.id === selectedRunId;
            const attentionLabel = runAttentionLabel(run);
            return (
              <button
                key={run.id}
                aria-current={active ? "true" : undefined}
                type="button"
                className={`control-data-row ${active ? "is-active" : ""}`}
                onClick={() => onSelectRun(run.id)}
              >
                <div className="control-data-row__main">
                  <div className="control-data-row__title">{formatAgentRunLabel(run)}</div>
                  <div className="control-data-row__meta">
                    {run.status ?? "unknown"} · {formatOperatorIdentifier(run.state)}
                  </div>
                </div>
                {attentionLabel ? (
                  <span
                    className={`control-chip ${
                      attentionLabel === "Critical" ? "control-chip--attention" : ""
                    }`}
                  >
                    {attentionLabel}
                  </span>
                ) : null}
              </button>
            );
          })}
          {runs.length === 0 && <div className="panel__muted">No agent runs yet.</div>}
        </div>
      </section>

      <details className="workspace-disclosure">
        <summary>Summary of loaded runs</summary>
        <div className="control-stat-strip">
          <div className="control-stat">
            <span className="control-stat__value">{runCounters.total}</span>
            <span className="control-stat__label">Total</span>
          </div>
          <div className="control-stat">
            <span className="control-stat__value">{runCounters.running}</span>
            <span className="control-stat__label">Running</span>
          </div>
          <div className="control-stat">
            <span className="control-stat__value">{runCounters.approvals}</span>
            <span className="control-stat__label">Approvals</span>
          </div>
          <div className="control-stat">
            <span className="control-stat__value">{runCounters.planned}</span>
            <span className="control-stat__label">Planned</span>
          </div>
          <div className="control-stat">
            <span className="control-stat__value">{runCounters.completed}</span>
            <span className="control-stat__label">Completed</span>
          </div>
          <div className="control-stat">
            <span className="control-stat__value">{runCounters.failed}</span>
            <span className="control-stat__label">Failed</span>
          </div>
        </div>
      </details>
    </div>
  );
}
