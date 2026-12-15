import React from "react";
import { LabGuide } from "../layout/LabGuide";
import { focusSection } from "../layout/SectionLinks";

type Props = {
  item: string;
  providerError: boolean;
  providerHandoff: boolean;
  manualEntry: boolean;
  hasResult: boolean;
  onOpenSettings: () => void;
};

function guidance({ item, providerError, providerHandoff, manualEntry, hasResult, onOpenSettings }: Props) {
  if (hasResult) return {
    title: "Review the synthetic result",
    helper: "Check the score and rationale, then compare them with observations from real queries.",
    label: "View result",
    onReview: () => focusSection("validation-result"),
  };
  if (manualEntry) return {
    title: "Add the provider’s result",
    helper: "Review the instructions and paste the result before submitting it.",
    label: "Open result form",
    onReview: () => {
      focusSection("validation-manual");
      document.getElementById("provider-result")?.focus();
    },
  };
  if (providerHandoff) return {
    title: "Check the provider run",
    helper: "Review setup and return status before opening the provider workspace.",
    label: "View provider status",
    onReview: () => focusSection("validation-handoff"),
  };
  if (providerError) return {
    title: "Provider settings unavailable",
    helper: "Check the provider configuration in Admin before running a synthetic test.",
    label: "Open Admin",
    onReview: onOpenSettings,
  };
  return {
    title: item ? "Check the test settings" : "Choose what to validate",
    helper: item
      ? `Check the provider and mode for ${item}. In-app validation runs as soon as you create the job.`
      : "Select an experiment, simulation, query battery or copy revision to test.",
    label: item ? "Review settings" : "Select a validation item",
    onReview: () => focusSection("validation-item"),
  };
}

export function ValidationFlowHeader(props: Props) {
  const sections: [string, string][] = [
    ["Synthetic test", "validation-synthetic"],
    ["Observations", "validation-observed"],
    ["Compare variants", "validation-comparison"],
    ["Providers", "validation-defaults"],
  ];
  if (props.manualEntry) sections.push(["Manual result", "validation-manual"]);
  if (props.hasResult) sections.push(["Result", "validation-result"]);
  return <LabGuide name="Validation" {...guidance(props)} sections={sections} />;
}
