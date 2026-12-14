"use client";

import React from "react";
import type { ValidationSummary } from "../../lib/types";
import { DiagnosticPanel } from "../diagnostics/DiagnosticPanel";
import { describeValidationEvidence } from "./validationEvidence";
export { describeValidationEvidence } from "./validationEvidence";

type Props = {
  clientId?: string;
  experimentId?: string;
  hasValidationSignals: boolean;
  validationSummary: ValidationSummary | null;
  onOpenValidation: () => void;
  onBackToVariants: () => void;
};

export function ExperimentValidationPanel({
  clientId,
  experimentId,
  hasValidationSignals,
  validationSummary,
  onOpenValidation,
  onBackToVariants,
}: Props) {
  const evidence = describeValidationEvidence(validationSummary);
  return (
    <>
    {clientId && experimentId && <DiagnosticPanel clientId={clientId} experimentId={experimentId} />}
    <section className="panel__card panel__card--primary panel__card--full-row">
      <div className="panel__header">
        <h3>Step 7 · Validate synthetic and observed results</h3>
        <span
          className={`panel__badge ${
            hasValidationSignals ? "panel__badge--success" : "panel__badge--secondary"
          }`}
        >
          {evidence.status}
        </span>
      </div>
      <p className="panel__muted">
        {evidence.message}
      </p>
      <div className="panel__meta panel__meta--stack">
        <span className="panel__muted">
          Observed logs: {validationSummary?.total_logged ?? "—"} · Marked verified:{" "}
          {validationSummary?.verified_runs ?? "—"} · Accuracy:{" "}
          {(validationSummary?.verified_runs ?? 0) > 0 && typeof validationSummary?.accuracy === "number"
            ? `${Math.round(validationSummary.accuracy * 100)}%`
            : "—"}
        </span>
        <span className="panel__muted">
          Observed accuracy:{" "}
          {(validationSummary?.observed_runs_verified ?? validationSummary?.verified_runs ?? 0) > 0 && typeof validationSummary?.observed_accuracy === "number"
            ? `${Math.round(validationSummary.observed_accuracy * 100)}%`
            : "—"}
        </span>
      </div>
      <div className="panel__actions">
        <button
          type="button"
          className="panel__action panel__action--prominent"
          onClick={onOpenValidation}
        >
          Open Validation
        </button>
        <button type="button" className="panel__action panel__action--ghost" onClick={onBackToVariants}>
          Back to variants (Step 8)
        </button>
      </div>
    </section>
    </>
  );
}
