"use client";

import React from "react";
import type { AgentAction, AgentRun } from "../../lib/types";
import { formatOperatorActionName, softenOperatorText } from "../../lib/operatorDisplayLanguage";
import { focusSection, SectionLinks } from "../layout/SectionLinks";

type Props = {
  selectedRun: AgentRun;
  nextRecommendedAction: { action: AgentAction | null; guardrails: string[]; hint: string };
  loading: boolean;
  onApprove: (actionId: string) => void;
  onOpenInterventions: () => void;
  onReviewAction: (actionId: string) => void;
};

function guidance({ selectedRun, nextRecommendedAction, onOpenInterventions, onReviewAction }: Props) {
  const status = selectedRun.status?.toLowerCase();
  const { action, guardrails, hint } = nextRecommendedAction;
  if (status === "canceled" || status === "cancelled") {
    return {
      title: "Run canceled",
      summary: "This run is terminal. Its records are preserved. Continuing requires a separately authorized run.",
      label: "View cancellation record",
      follow: onOpenInterventions,
    };
  }
  if (status === "failed") {
    return {
      title: "Review the failure",
      summary: selectedRun.error || "Check what failed and which recovery options are available.",
      label: "Open interventions",
      follow: onOpenInterventions,
    };
  }
  if (status === "completed") {
    return {
      title: "Check the outcome",
      summary: "Execution has ended. Check the verified decision and any missing evidence before relying on the result.",
      label: "View outcome",
      follow: () => focusSection("run-outcome"),
    };
  }
  if (action && guardrails.length) {
    return {
      title: "Intervention needed",
      summary: guardrails[0],
      label: "Open interventions",
      follow: onOpenInterventions,
      blocked: action,
    };
  }
  if (action) {
    return {
      title: "Review the proposed action",
      summary: action.rationale || "Check the details before deciding whether to approve this action.",
      label: "Review action detail",
      follow: () => onReviewAction(action.id),
      proposal: action,
    };
  }
  if (["running", "executing", "active"].includes(status ?? "")) {
    return {
      title: "Follow this run",
      summary: "Check the latest events for progress and any steps that need your attention.",
      label: "View timeline",
      follow: () => focusSection("run-timeline"),
    };
  }
  return {
    title: status === "paused" ? "Run paused" : "Review run controls",
    summary: hint,
    label: "View controls",
    follow: () => focusSection("run-controls"),
  };
}

export function RunStartGuide(props: Props) {
  const guide = guidance(props);
  const { proposal, blocked } = guide;
  const action = proposal ?? blocked;
  const actionName = action ? formatOperatorActionName(action.capability_name) : "";
  return (
    <section id="run-guidance" tabIndex={-1} className="next-step" aria-label="Run guidance">
      <div className="next-step__content">
        <div className="next-step__copy">
          <div className="next-step__context">
            <span>Next step</span>
            <span className="next-step__status">{props.selectedRun.status || "Status unavailable"}</span>
          </div>
          <h3>{guide.title}</h3>
          <p>{action && <strong>{actionName.charAt(0).toUpperCase() + actionName.slice(1)}. </strong>}
            {softenOperatorText(guide.summary)}</p>
          {proposal && <p>Approval applies to this action only. Execution is a separate step.</p>}
        </div>
        <div className="next-step__actions">
          <button type="button" className="button button--primary" onClick={guide.follow}
            disabled={props.loading && Boolean(proposal)}>{guide.label}</button>
          {proposal && <button type="button" className="button button--ghost"
            disabled={props.loading || !proposal.id}
            onClick={() => props.onApprove(proposal.id)}>Approve next action</button>}
          {blocked && <button type="button" className="button button--ghost"
            disabled={props.loading}
            onClick={() => props.onReviewAction(blocked.id)}>Review action detail</button>}
        </div>
      </div>
      <SectionLinks label="Run sections" sections={[
        ["Run list", "run-list"], ["Chat", "run-chat"], ["Outcome", "run-outcome"],
        ["Actions", "run-actions"], ["Timeline", "run-timeline"],
      ]} />
    </section>
  );
}
