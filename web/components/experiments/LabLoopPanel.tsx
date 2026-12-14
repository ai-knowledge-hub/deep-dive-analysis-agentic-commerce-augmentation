"use client";

import React from "react";
import { SectionLinks } from "../layout/SectionLinks";
import type { BrandBelief, ExperimentRun } from "../../lib/types";
import {
  FlowStatusPanel,
  type FlowStep,
  type NextFlowActionView,
} from "./FlowStatusPanel";

type StepContext = {
  hasProduct: boolean;
  selected: boolean;
  batteryReady: boolean;
  variantsReady: boolean;
  runComplete: boolean;
  hasValidationSignals: boolean;
  validationMessage?: string;
  running: boolean;
};

export function nextExperimentStep(context: StepContext) {
  if (context.running) return {
    action: "settings", label: "View test progress", title: "A variant test is running",
    helper: "Check the active variant and its run settings.",
  } as const;
  if (context.selected && context.runComplete) {
    if (!context.hasValidationSignals) return {
      action: "validation", label: "Open validation", title: "Check the results",
      helper: context.validationMessage ?? "Review the evidence before choosing a new variant.",
    } as const;
    return {
      action: "metrics", label: "Review metrics", title: "Compare the results",
      helper: "Check the scores and validation evidence before choosing your next test.",
    } as const;
  }
  if (!context.hasProduct && !context.batteryReady) {
    return context.selected ? {
      action: "metrics", label: "Review metrics", title: "Review this saved experiment",
      helper: "Select its product in the workspace to edit the setup.",
    } as const : {
      action: "history", label: "Browse experiments", title: "Choose an experiment",
      helper: "Open a saved experiment or select a product in your workspace to start a new one.",
    } as const;
  }
  if (!context.batteryReady) return {
    action: "setup", label: "Open setup", title: "Prepare your test questions",
    helper: "Create or choose a query battery, then generate and save the questions to test.",
  } as const;
  if (!context.selected || !context.variantsReady) return {
    action: "variants", label: "Review variants", title: "Prepare a comparison",
    helper: "Check the baseline and add a variant for the idea you want to test.",
  } as const;
  return {
    action: "settings", label: "Choose a variant", title: "Review the test settings",
    helper: "Check the execution mode and choose which variant to run across your questions.",
  } as const;
}

type Props = {
  labMode: "lab" | "manual";
  selectedExperimentId: string | null;
  batteryLinked: boolean;
  variantCount: number;
  runCount: number;
  metricCount: number;
  beliefCount: number;
  showManualControls: boolean;
  currentFlowStep: number;
  activeFlowSteps: FlowStep[];
  onSetup: () => void;
  onVariants: () => void;
  onHistory: () => void;
  onMetrics: () => void;
  lastRun: ExperimentRun | null;
  variantLabelById: Map<string, string>;
  latestBelief: BrandBelief | null;
  latestBeliefSummary: string;
  nextFlowAction: NextFlowActionView;
  showValidationCheckpoint: boolean;
  validationCheckpointText?: string;
  onShowManualControlsChange: (value: boolean) => void;
  onSwitchToManual: () => void;
  onOpenBeliefsTimeline: () => void;
  onUseLatestBelief: () => void;
  onRunNextFlowAction: () => void;
  onOpenValidation: () => void;
};

export function LabLoopPanel({
  labMode,
  selectedExperimentId,
  batteryLinked,
  variantCount,
  runCount,
  metricCount,
  beliefCount,
  showManualControls,
  currentFlowStep,
  activeFlowSteps,
  onSetup, onVariants, onHistory, onMetrics,
  lastRun,
  variantLabelById,
  latestBelief,
  latestBeliefSummary,
  nextFlowAction,
  showValidationCheckpoint,
  validationCheckpointText,
  onShowManualControlsChange,
  onSwitchToManual,
  onOpenBeliefsTimeline,
  onUseLatestBelief,
  onRunNextFlowAction,
  onOpenValidation,
}: Props) {
  return (
    <section className="experiment-guide" aria-label="Experiment guidance">
      <FlowStatusPanel
        labMode={labMode}
        currentFlowStep={currentFlowStep}
        activeFlowSteps={activeFlowSteps}
        lastRun={lastRun}
        variantLabelById={variantLabelById}
        latestBelief={latestBelief}
        latestBeliefSummary={latestBeliefSummary}
        nextFlowAction={nextFlowAction}
        showValidationCheckpoint={showValidationCheckpoint}
        validationCheckpointText={validationCheckpointText}
        onOpenBeliefsTimeline={onOpenBeliefsTimeline}
        onUseLatestBelief={onUseLatestBelief}
        onRunNextFlowAction={onRunNextFlowAction}
        onOpenValidation={onOpenValidation}
      />
      <SectionLinks label="Experiment sections" sections={[
        ["Setup", onSetup], ["Variants", onVariants], ["History", onHistory],
        ["Metrics", onMetrics], ["Schedule", "experiment-schedule"],
      ]} />
      <p className="lab-loop__meta">
        {selectedExperimentId && (batteryLinked ? "Battery linked · " : "No battery linked · ")}
        {variantCount} variants · {runCount} runs · {metricCount} metrics · {beliefCount} beliefs
      </p>
      {labMode === "lab" ? (
        <details className="workspace-disclosure lab-contract">
          <summary>Lab settings · {showManualControls ? "Manual controls visible" : "Guided setup"}</summary>
          <p>Use manual controls to edit queries and prepare your own variants.</p>
          <div className="panel__actions">
            <button
              type="button"
              className="panel__action panel__action--ghost"
              onClick={() => onShowManualControlsChange(!showManualControls)}
            >
              {showManualControls ? "Hide manual controls" : "Show manual controls"}
            </button>
            <button
              type="button"
              className="panel__action panel__action--ghost"
              onClick={onSwitchToManual}
            >
              Switch to Manual for this experiment
            </button>
          </div>
        </details>
      ) : null}
    </section>
  );
}
