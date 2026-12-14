import { render, screen } from "@testing-library/react";
import React from "react";
import { describe, expect, it, vi } from "vitest";

import { LabLoopPanel, nextExperimentStep } from "./LabLoopPanel";

describe("LabLoopPanel", () => {
  it("shows guidance before optional settings and offers only working controls", () => {
    render(
      <LabLoopPanel
        labMode="lab"
        selectedExperimentId="exp-1"
        batteryLinked
        variantCount={2}
        runCount={0}
        metricCount={0}
        beliefCount={0}
        showManualControls={false}
        currentFlowStep={1}
        activeFlowSteps={[]}
        onSetup={vi.fn()} onVariants={vi.fn()} onMetrics={vi.fn()} onHistory={vi.fn()}
        lastRun={null}
        variantLabelById={new Map()}
        latestBelief={null}
        latestBeliefSummary="No beliefs yet"
        nextFlowAction={{
          label: "Save evidence set",
          helper: "Run the baseline or control variant.",
        }}
        showValidationCheckpoint={false}
        onShowManualControlsChange={vi.fn()}
        onSwitchToManual={vi.fn()}
        onOpenBeliefsTimeline={vi.fn()}
        onUseLatestBelief={vi.fn()}
        onRunNextFlowAction={vi.fn()}
        onOpenValidation={vi.fn()}
      />,
    );

    expect(screen.getByRole("button", { name: "Save evidence set" })).toBeVisible();
    expect(screen.getByText(/Lab settings/)).toBeVisible();
    expect(screen.queryByText(/Auto-run/)).not.toBeInTheDocument();
    expect(screen.getByText("Show manual controls")).not.toBeVisible();
  });
});

describe("experiment guidance", () => {
  const ready = { selected: true, hasProduct: true, batteryReady: true, variantsReady: true,
    runComplete: false, hasValidationSignals: false, running: false };

  it.each([
    [{ selected: false, hasProduct: false, batteryReady: false }, "history"],
    [{ batteryReady: false }, "setup"],
    [{ variantsReady: false }, "variants"],
    [{}, "settings"],
    [{ runComplete: true }, "validation"],
    [{ runComplete: true, hasValidationSignals: true }, "metrics"],
    [{ running: true, runComplete: true }, "settings"],
  ] as const)("directs %o to %s", (context, expected) => {
    expect(nextExperimentStep({ ...ready, ...context }).action).toBe(expected);
  });
});
