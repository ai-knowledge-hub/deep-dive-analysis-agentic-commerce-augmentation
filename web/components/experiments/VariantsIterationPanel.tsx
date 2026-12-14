"use client";

import React, { forwardRef, type ReactNode } from "react";

type Props = {
  labMode: "lab" | "manual";
  variantCount: number;
  selectedExperimentId: string | null;
  isRecommending: boolean;
  onRecommendNextTest: () => void;
  children: ReactNode;
};

export const VariantsIterationPanel = forwardRef<HTMLElement, Props>(
  function VariantsIterationPanel(
    {
      labMode,
      variantCount,
      selectedExperimentId,
      isRecommending,
      onRecommendNextTest,
      children,
    },
    ref,
  ) {
    return (
      <section
        ref={ref}
        className="panel__card panel__card--primary panel__card--full-row"
        tabIndex={-1}
        aria-label="Variants and iteration"
      >
        <div className="panel__header">
          <h3>{labMode === "lab" ? "Variants and Iteration" : "Variants"}</h3>
          <div className="panel__meta">
            {variantCount > 0 ? <span className="panel__badge">{variantCount}</span> : null}
            <button
              type="button"
              className="panel__action panel__action--ghost"
              onClick={onRecommendNextTest}
              disabled={!selectedExperimentId || isRecommending}
            >
              {isRecommending ? "Recommending…" : "Recommend next test"}
            </button>
          </div>
        </div>
        <p className="panel__step-helper">
          Compare versions of your copy using the same test questions.
        </p>
        {children}
      </section>
    );
  },
);
