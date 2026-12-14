import React from "react";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ExperimentValidationPanel, describeValidationEvidence } from "./ExperimentValidationPanel";
import { LabLoopPanel, nextExperimentStep } from "./LabLoopPanel";
import type { ValidationSummary } from "../../lib/types";

const base: ValidationSummary = { total_logged: 0, verified_runs: 0, correct_runs: 0, accuracy: 0,
  unlock_ready: false, progress: 0, accuracy_target: 0.75, synthetic_jobs_completed: 1 };
it("shows existing synthetic work separately from missing observed evidence in both panels", () => {
  const guidance = describeValidationEvidence(base);
  render(<><ExperimentValidationPanel hasValidationSignals={false} validationSummary={base}
    onOpenValidation={vi.fn()} onBackToVariants={vi.fn()} />
    <LabLoopPanel labMode="lab" currentFlowStep={7} activeFlowSteps={[]}
      selectedExperimentId="saved" batteryLinked variantCount={2} runCount={1} metricCount={1}
      beliefCount={0} showManualControls={false}
      onSetup={vi.fn()} onVariants={vi.fn()} onHistory={vi.fn()} onMetrics={vi.fn()}
      onShowManualControlsChange={vi.fn()} onSwitchToManual={vi.fn()}
      variantLabelById={new Map()} lastRun={null} latestBelief={null} latestBeliefSummary="No beliefs yet"
      nextFlowAction={nextExperimentStep({ selected: true, hasProduct: false, batteryReady: true,
        variantsReady: true, runComplete: true, hasValidationSignals: false, running: false,
        validationMessage: guidance.message })}
      validationCheckpointText={guidance.message} showValidationCheckpoint
      onOpenBeliefsTimeline={vi.fn()} onUseLatestBelief={vi.fn()} onRunNextFlowAction={vi.fn()} onOpenValidation={vi.fn()} /></>);
  expect(screen.getAllByText(/1 completed synthetic validation job with saved results/)).toHaveLength(3);
  expect(screen.getAllByText(/No observed validation is logged/)).toHaveLength(3);
  expect(screen.getAllByText(/Independent confirmation remains unverified/)).toHaveLength(3);
  expect(screen.getByText("Synthetic complete · independent confirmation unverified")).toBeInTheDocument();
  expect(screen.queryByText(/Complete synthetic and\/or observed validation/)).not.toBeInTheDocument();
  expect(screen.queryByText(/Accuracy: 0%/)).not.toBeInTheDocument();
});
it.each([
  [null, "Validation evidence is unavailable"],
  [{ ...base, synthetic_jobs_completed: undefined }, "Synthetic job history is unavailable"],
  [{ ...base, synthetic_jobs_completed: 0 }, "No completed synthetic validation results are recorded"],
  [{ ...base, observed_signals_logged: 2, verified_runs: 1 }, "2 observed validation logs recorded"],
])("preserves unknown, empty and observed partitions", (summary, text) => {
  render(<ExperimentValidationPanel hasValidationSignals={Boolean(summary?.verified_runs)}
    validationSummary={summary} onOpenValidation={vi.fn()} onBackToVariants={vi.fn()} />);
  expect(screen.getByText(new RegExp(text))).toBeInTheDocument();
  expect(screen.queryByText(/independent confirmation verified/i)).not.toBeInTheDocument();
});
