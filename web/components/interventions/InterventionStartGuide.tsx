"use client";

import React from "react";
import { softenOperatorText } from "../../lib/operatorDisplayLanguage";
import { focusSection, SectionLinks } from "../layout/SectionLinks";
import { formatAgentRunLabel } from "../agent-runs/agentRunLabels";
import { approvalTitle, interventionTarget } from "./interventionDisplay";
import { formatRunLabel } from "./interventionLogic";
import type { InterventionItem } from "./interventionTypes";

function describeReview(item: InterventionItem) {
  const run = formatRunLabel(item.run);
  switch (item.kind) {
    case "approval":
      return {
        title: approvalTitle(item),
        summary: item.run.objective ? formatAgentRunLabel(item.run) : `${run} is waiting for your decision.`,
        label: "Review approval",
      };
    case "retry":
      return {
        title: item.control === "start" ? "Review before resuming" : "Review the next step",
        summary: `${run} has approved work. Check what will happen before continuing.`,
        label: "Review run controls",
      };
    case "pause":
      return {
        title: "Check the active run",
        summary: `${run} is active. Review its progress before deciding whether to pause.`,
        label: "Review pause options",
      };
    case "command":
      return {
        title: "Review command history",
        summary: softenOperatorText(item.title),
        label: "Review command",
      };
    case "escalation":
      return {
        title: "Investigate an escalation",
        summary: softenOperatorText(item.title),
        label: "Review escalation",
      };
  }
}

type Props = {
  first?: InterventionItem;
  incomplete: boolean;
  sections: [string, string][];
};

export function InterventionStartGuide({ first, incomplete, sections }: Props) {
  const review = first && describeReview(first);
  return (
    <section className="next-step" aria-label="Intervention guidance">
      <div className="next-step__content">
        <div className="next-step__copy">
          {first && review ? (
            <>
              <div className="next-step__context">
                <span>Next review</span>
                <span className="next-step__status">{first.priority} priority · {first.risk} risk</span>
              </div>
              <h3>{review.title}</h3>
              <p>{review.summary}</p>
            </>
          ) : (
            <>
              <h3>{incomplete ? "Queue partially available" : "No decisions waiting"}</h3>
              <p>{incomplete
                ? "Open Runs to check individual histories or refresh the queue."
                : "Open Runs to check progress or review past work."}</p>
            </>
          )}
        </div>
        {first && review && (
          <div className="next-step__actions">
            <button type="button" className="button button--primary"
              onClick={() => focusSection(interventionTarget(first))}>
              {review.label}
            </button>
          </div>
        )}
      </div>
      {sections.length > 0 && <SectionLinks label="Queue sections" sections={sections} />}
    </section>
  );
}
