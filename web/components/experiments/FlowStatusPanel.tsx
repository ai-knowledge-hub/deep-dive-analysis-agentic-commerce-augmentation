import React from "react";
import type { BrandBelief, ExperimentRun } from "../../lib/types";

export type FlowStep = {
  id: number;
  label: string;
  done: boolean;
};

export type NextFlowActionView = {
  label: string;
  helper: string;
  title?: string;
  action?: string;
};

type FlowStatusPanelProps = {
  labMode: "lab" | "manual";
  currentFlowStep: number;
  activeFlowSteps: FlowStep[];
  lastRun: ExperimentRun | null;
  variantLabelById?: Map<string, string>;
  latestBelief: BrandBelief | null;
  latestBeliefSummary: string;
  nextFlowAction: NextFlowActionView;
  showValidationCheckpoint: boolean;
  validationCheckpointText?: string;
  onOpenBeliefsTimeline: () => void;
  onUseLatestBelief: () => void;
  onRunNextFlowAction: () => void;
  onOpenValidation: () => void;
};

export function FlowStatusPanel({
  labMode,
  currentFlowStep,
  activeFlowSteps,
  lastRun,
  variantLabelById,
  latestBelief,
  latestBeliefSummary,
  nextFlowAction,
  showValidationCheckpoint,
  validationCheckpointText,
  onOpenBeliefsTimeline,
  onUseLatestBelief,
  onRunNextFlowAction,
  onOpenValidation,
}: FlowStatusPanelProps) {
  const lastRunVariantLabel = lastRun?.variant_id
    ? variantLabelById?.get(lastRun.variant_id) ?? "Selected variant"
    : null;

  return (
    <>
      <section className="next-step__content">
        <div className="next-step__copy">
          <div className="next-step__context">Next step</div>
          <h3>{nextFlowAction.title ?? nextFlowAction.label}</h3>
          <p>{nextFlowAction.helper}</p>
        </div>
        <div className="next-step__actions">
          <button type="button" className="button button--primary" onClick={onRunNextFlowAction}>
            {nextFlowAction.label}
          </button>
        </div>
      </section>
      {showValidationCheckpoint && (
        <div className="panel__notice panel__notice--warning lab-checkpoint">
          <strong>Validation evidence review</strong>
          <p className="panel__muted">
            {validationCheckpointText ?? "Review saved synthetic work and observed validation records before deciding whether another test is needed."}
          </p>
          {nextFlowAction.action !== "validation" && (
            <button type="button" className="button button--ghost" onClick={onOpenValidation}>Open validation</button>
          )}
        </div>
      )}
      <details className="workspace-disclosure">
        <summary>
          {labMode === "lab" ? "Lab progress" : "Experiment progress"} · {activeFlowSteps.filter(step => step.done).length} of {activeFlowSteps.length} steps done
        </summary>
        <div className="flow-rail__steps">
          {activeFlowSteps.map((step) => (
            <div
              key={step.id}
              aria-current={!step.done && step.id === currentFlowStep ? "step" : undefined}
              className={`flow-rail__step ${
                step.done ? "is-done" : step.id === currentFlowStep ? "is-current" : ""
              }`}
            >
              <span className="flow-rail__index">{step.id}</span>
              <span className="flow-rail__label">{step.label}</span>
              <span className="flow-rail__status">
                {step.done ? "Done" : step.id === currentFlowStep ? "Current" : "Pending"}
              </span>
            </div>
          ))}
        </div>
        <div className="lab-loop__summary">
          <div className="lab-loop__summary-card">
            <div className="lab-loop__summary-title">Last run</div>
            <div className="lab-loop__summary-value">
              {lastRun?.created_at
                ? new Date(lastRun.created_at).toLocaleString()
                : "No runs yet"}
            </div>
            <div className="lab-loop__summary-meta">
              {lastRunVariantLabel ? `Variant: ${lastRunVariantLabel}` : "Run a variant to start"}
            </div>
          </div>
          <div className="lab-loop__summary-card">
            <div className="lab-loop__summary-title">Last belief</div>
            <div className="lab-loop__summary-value">
              {latestBelief?.created_at
                ? new Date(latestBelief.created_at).toLocaleString()
                : "No beliefs yet"}
            </div>
            <button
              type="button"
              className="lab-loop__summary-meta lab-loop__summary-link"
              onClick={onOpenBeliefsTimeline}
              disabled={!latestBelief}
            >
              {latestBeliefSummary}
            </button>
            <div className="lab-loop__summary-actions">
              <button
                type="button"
                className="panel__action panel__action--ghost"
                onClick={onOpenBeliefsTimeline}
                disabled={!latestBelief}
              >
                View timeline
              </button>
              <button
                type="button"
                className="panel__action panel__action--ghost"
                onClick={onUseLatestBelief}
                disabled={!latestBelief}
              >
                Use latest belief
              </button>
            </div>
          </div>
        </div>
      </details>
    </>
  );
}
