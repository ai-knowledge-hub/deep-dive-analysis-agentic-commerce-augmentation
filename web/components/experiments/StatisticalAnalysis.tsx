/**
 * Statistical Analysis Visualization Component
 *
 * Displays statistical comparison results including:
 * - Effect size with interpretation
 * - Confidence intervals
 * - P-value with significance indicator
 * - Recommended action
 */

import React from "react";

interface StatisticalAnalysisProps {
  analysis: {
    variant_a_id: string;
    variant_b_id: string;
    metric_name: string;
    difference: number;
    effect_size: number;
    confidence_interval: [number, number];
    is_significant: boolean;
    recommended_action: string;
    evidence_strength?: string;
  };
  variantLabels?: Map<string, string>;
}

export function StatisticalAnalysis({
  analysis,
  variantLabels,
}: StatisticalAnalysisProps) {
  const getEffectSizeInterpretation = (effectSize: number): string => {
    const abs = Math.abs(effectSize);
    if (abs < 0.2) return "negligible";
    if (abs < 0.5) return "small";
    if (abs < 0.8) return "medium";
    return "large";
  };

  const getEffectSizeColor = (effectSize: number): string => {
    const abs = Math.abs(effectSize);
    if (abs < 0.2) return "var(--text-muted)"; // gray
    if (abs < 0.5) return "var(--warning)"; // yellow
    if (abs < 0.8) return "var(--caution)"; // orange
    return "var(--success)"; // green
  };

  const variantALabel =
    variantLabels?.get(analysis.variant_a_id) || analysis.variant_a_id;
  const variantBLabel =
    variantLabels?.get(analysis.variant_b_id) || analysis.variant_b_id;

  const effectInterpretation = getEffectSizeInterpretation(analysis.effect_size);
  const effectColor = getEffectSizeColor(analysis.effect_size);

  return (
    <div className="panel__card">
      <div className="panel__header">
        <h4>Evidence Summary</h4>
        <span
          className={`panel__badge ${
            analysis.is_significant
              ? "panel__badge--success"
              : "panel__badge--secondary"
          }`}
        >
          {analysis.evidence_strength
            ? `${analysis.evidence_strength} evidence`
            : analysis.is_significant
              ? "Directional"
              : "Unclear"}
        </span>
      </div>

      <div className="panel__form">
        <div className="stats-grid">
          {/* Comparison */}
          <div className="stats-section">
            <h5 className="stats-label">Comparing</h5>
            <div className="stats-comparison">
              <span className="stats-variant">{variantALabel}</span>
              <span className="stats-vs">vs</span>
              <span className="stats-variant">{variantBLabel}</span>
            </div>
          </div>

          {/* Difference */}
          <div className="stats-section">
            <h5 className="stats-label">Difference</h5>
            <div className="stats-value">
              <span className="stats-number">
                {analysis.difference > 0 ? "+" : ""}
                {(analysis.difference * 100).toFixed(1)}%
              </span>
              <span className="stats-subtext">
                {variantBLabel} {analysis.difference > 0 ? "better" : "worse"}
              </span>
            </div>
          </div>

          {/* Effect Size */}
          <div className="stats-section">
            <h5 className="stats-label">Effect Size</h5>
            <div className="stats-value">
              <span className="stats-number" style={{ color: effectColor }}>
                {analysis.effect_size.toFixed(2)}
              </span>
              <span className="stats-subtext">{effectInterpretation}</span>
            </div>
            <div className="effect-size-bar">
              <div
                className="effect-size-fill"
                style={{
                  width: `${Math.min(Math.abs(analysis.effect_size) * 50, 100)}%`,
                  backgroundColor: effectColor,
                }}
              />
            </div>
          </div>

          {/* Confidence Interval */}
          <div className="stats-section">
            <h5 className="stats-label">95% Confidence Interval</h5>
            <div className="stats-value">
              <span className="stats-number">
                [{(analysis.confidence_interval[0] * 100).toFixed(1)}%,{" "}
                {(analysis.confidence_interval[1] * 100).toFixed(1)}%]
              </span>
              <span className="stats-subtext">true difference range</span>
            </div>
            <div className="confidence-interval-bar">
              <div className="ci-marker" style={{ left: "50%" }} />
              <div
                className="ci-range"
                style={{
                  left: `${(analysis.confidence_interval[0] + 0.5) * 100}%`,
                  width: `${(analysis.confidence_interval[1] - analysis.confidence_interval[0]) * 100}%`,
                }}
              />
            </div>
          </div>
        </div>

        {/* Recommendation */}
        <div className="stats-recommendation">
          <strong>Recommendation:</strong> {analysis.recommended_action}
        </div>
      </div>

      <style jsx>{`
        .stats-grid {
          display: grid;
          grid-template-columns: 1fr;
          gap: 1.5rem;
        }

        .stats-section {
          border-bottom: 1px solid rgba(var(--ink-rgb), 0.1);
          padding-bottom: 1rem;
        }

        .stats-section:last-child {
          border-bottom: none;
        }

        .stats-label {
          font-size: 0.75rem;
          font-weight: 600;
          text-transform: uppercase;
          color: var(--text-secondary);
          margin: 0 0 0.5rem 0;
        }

        .stats-comparison {
          display: flex;
          align-items: center;
          gap: 0.75rem;
        }

        .stats-variant {
          font-weight: 600;
          color: var(--accent);
        }

        .stats-vs {
          color: var(--text-secondary);
          font-size: 0.875rem;
        }

        .stats-value {
          display: flex;
          flex-direction: column;
          gap: 0.25rem;
        }

        .stats-number {
          font-size: 1.5rem;
          font-weight: 700;
        }

        .stats-subtext {
          font-size: 0.875rem;
          color: var(--text-secondary);
        }

        .effect-size-bar {
          margin-top: 0.5rem;
          height: 8px;
          background: rgba(var(--ink-rgb), 0.1);
          border-radius: 4px;
          overflow: hidden;
        }

        .effect-size-fill {
          height: 100%;
          transition: width 0.3s ease;
        }

        .confidence-interval-bar {
          position: relative;
          margin-top: 0.5rem;
          height: 8px;
          background: rgba(var(--ink-rgb), 0.1);
          border-radius: 4px;
        }

        .ci-marker {
          position: absolute;
          top: 0;
          width: 2px;
          height: 8px;
          background: var(--text-secondary);
          transform: translateX(-50%);
        }

        .ci-range {
          position: absolute;
          top: 0;
          height: 8px;
          background: var(--accent);
          border-radius: 4px;
        }

        .stats-recommendation {
          margin-top: 1.5rem;
          padding: 1rem;
          background: rgba(var(--ink-rgb), 0.1);
          border-left: 3px solid var(--accent);
          border-radius: 4px;
          font-size: 0.875rem;
          line-height: 1.5;
        }

        .stats-recommendation strong {
          color: var(--accent);
        }
      `}</style>
    </div>
  );
}
