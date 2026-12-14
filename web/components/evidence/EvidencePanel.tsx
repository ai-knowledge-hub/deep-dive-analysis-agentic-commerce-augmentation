/**
 * Evidence Panel Component
 *
 * Main panel for displaying evidence analysis and explanation.
 */

"use client";

import React, { useState } from "react";
import type { EvidenceAnalyzeResponse, EvidenceSignalExtraction } from "../../lib/types";
import { rankEvidence } from "../../lib/evidence-ranking";
import { LabGuide } from "../layout/LabGuide";
import { EvidenceCard } from "./EvidenceCard";

type Props = {
  analysis?: EvidenceAnalyzeResponse | null;
  signalExtraction?: EvidenceSignalExtraction | null;
  targetProductId?: string;
  targetProductName?: string;
  targetProductCopy?: string;
  targetProductUrl?: string;
  sourceSessionId?: string;
  refreshedAt?: string;
  onOpenChat?: () => void;
  onOpenSimulation?: () => void;
  onOpenExperiments?: () => void;
};

export function EvidencePanel({
  analysis,
  signalExtraction,
  targetProductId,
  targetProductName,
  targetProductCopy,
  targetProductUrl,
  sourceSessionId,
  refreshedAt,
  onOpenChat,
  onOpenSimulation,
  onOpenExperiments,
}: Props) {
  const [activeTab, setActiveTab] = useState<
    "evidence" | "explanation" | "actions"
  >("evidence");
  if (!analysis?.evidence_products?.length) {
    return (
      <LabGuide
        name="Evidence"
        title="No evidence yet"
        helper="Run a query in chat to collect product evidence for a buyer’s question."
        label="Open chat for fresh evidence"
        onReview={onOpenChat}
      />
    );
  }

  const { normalizedEvidenceProducts, positions, sortedScores, scoreMap } = rankEvidence(analysis);
  const averageScore = sortedScores.length
    ? sortedScores.reduce((sum, item) => sum + item.score, 0) / sortedScores.length
    : null;

  const normalizedName = (targetProductName ?? "").toLowerCase().trim();
  const matchedProduct =
    normalizedEvidenceProducts.find((product) =>
      targetProductId ? product.id === targetProductId : false,
    ) ??
    normalizedEvidenceProducts.find((product) =>
      normalizedName
        ? product.name.toLowerCase().trim() === normalizedName
        : false,
    ) ??
    null;
  const position = matchedProduct ? positions.get(matchedProduct.id) : undefined;
  const matchedScore = position === undefined ? null : sortedScores[position].score;
  const topScore = sortedScores[0];
  const hasTarget = Boolean(targetProductId || normalizedName);
  const productLabel = matchedProduct?.name || targetProductName || "Your product";

  const matchedCapabilities =
    (scoreMap.get(matchedProduct?.id ?? "")?.matched_capabilities ?? []).filter(
      Boolean,
    );
  const winnerCapabilities =
    (scoreMap.get(topScore?.product_id ?? "")?.matched_capabilities ?? []).filter(
      Boolean,
    );
  const goalSignals = analysis?.goals ?? [];
  const intentSignals =
    signalExtraction?.intent_signals?.length
      ? signalExtraction.intent_signals
      : goalSignals;
  const copyText = (targetProductCopy ?? "").toLowerCase();
  const detectSignal = (signal: string) => {
    const tokens = signal
      .toLowerCase()
      .split(/\s+/)
      .filter((token) => token.length > 3);
    if (!tokens.length) return false;
    return tokens.every((token) => copyText.includes(token));
  };
  const detectedSignals = intentSignals.filter((signal) => detectSignal(signal));
  const missingGoalSignals = intentSignals.filter(
    (signal) => !detectedSignals.includes(signal),
  );
  const winnerSignals =
    signalExtraction?.winner_signals?.length
      ? signalExtraction.winner_signals
      : winnerCapabilities;

  const missingSignals =
    signalExtraction?.missing_signals?.length
      ? signalExtraction.missing_signals
      : winnerCapabilities.filter((cap) => !matchedCapabilities.includes(cap));
  const extraSignals =
    signalExtraction?.winner_signals?.length
      ? detectedSignals.filter((signal) => !winnerSignals.includes(signal))
      : matchedCapabilities.filter((cap) => !winnerCapabilities.includes(cap));
  const scoreDeficit = matchedScore === null ? null : topScore.score - matchedScore;
  const intentConfidence = analysis?.intent?.confidence ?? 0.6;
  const explicitnessScore = (signal: string) => {
    const hasNumber = /\d/.test(signal);
    const hasCurrency = /£|\$|€/.test(signal);
    const hasUnit = /(size|mm|cm|kg|lb|budget|price|under|within)/i.test(signal);
    const length = Math.min(signal.split(/\s+/).length / 6, 1);
    const numericBoost = hasNumber || hasCurrency ? 0.2 : 0;
    const unitBoost = hasUnit ? 0.15 : 0;
    return Math.min(1, 0.3 + length + numericBoost + unitBoost);
  };

  const intentSignalsWeighted = intentSignals.map((signal) => ({
    signal,
    weight: Math.min(1, intentConfidence * explicitnessScore(signal)),
  }));

  const evidenceSignalsWeighted = winnerSignals.map((signal) => {
    const frequency = sortedScores.filter((score) =>
      (score.matched_capabilities ?? []).includes(signal),
    ).length;
    const freqScore = sortedScores.length
      ? frequency / sortedScores.length
      : 0;
    const alignmentWeight = topScore?.score ?? 0.3;
    return {
      signal,
      weight: Math.min(1, freqScore * (0.6 + alignmentWeight * 0.4)),
    };
  });

  const copyPresenceWeighted = [
    ...new Set([...intentSignals, ...winnerSignals]),
  ].map(
    (signal) => ({
      signal,
      present: detectSignal(signal),
    }),
  );

  const specificityScore = intentSignalsWeighted.reduce(
    (sum, item) => sum + item.weight,
    0,
  );
  const breadthScore = evidenceSignalsWeighted.reduce(
    (sum, item) => sum + item.weight,
    0,
  );
  const specificityRatio =
    specificityScore + breadthScore > 0
      ? specificityScore / (specificityScore + breadthScore)
      : 0.5;

  const histogramBuckets = [
    { label: "0-20%", min: 0, max: 0.2 },
    { label: "20-40%", min: 0.2, max: 0.4 },
    { label: "40-60%", min: 0.4, max: 0.6 },
    { label: "60-80%", min: 0.6, max: 0.8 },
    { label: "80-100%", min: 0.8, max: 1.0 },
  ];
  const histogram = histogramBuckets.map((bucket) => {
    const count = sortedScores.filter(
      (score) =>
        score.score >= bucket.min && (score.score < bucket.max || (bucket.max === 1 && score.score === 1)),
    ).length;
    return { ...bucket, count };
  });
  const maxBucket = Math.max(1, ...histogram.map((b) => b.count));

  const winners = sortedScores.slice(0, 3).map((score) => {
    const product = normalizedEvidenceProducts.find(
      (item) => item.id === score.product_id,
    );
    return {
      id: score.product_id,
      name: product?.name ?? "Top result",
      score: score.score ?? 0,
      reasoning: typeof product?.metadata.alignment_reasoning === "string"
        ? product.metadata.alignment_reasoning : "No rationale provided.",
      matched: score.matched_capabilities ?? [],
    };
  });

  const scoredLabel = sortedScores.length === 1 ? "scored product" : "scored products";
  const outcome = !hasTarget
    ? topScore ? normalizedEvidenceProducts[0].name + " is the top match" : "Products found in chat"
    : !matchedProduct
      ? productLabel + " was not found in these results"
      : position === undefined
        ? productLabel + " appeared without an alignment score"
        : productLabel + " ranked #" + (position + 1) + " of " + sortedScores.length + " " + scoredLabel;
  const views = [
    ["evidence", "Products"],
    ["explanation", "Explanation"],
    ["actions", "Next actions"],
  ] as const;
  const nextView = activeTab === "evidence" ? "explanation" : "actions";
  const showActions = activeTab === "actions";

  return (
    <div className="evidence-panel">
      <LabGuide
        name="Evidence"
        context="Evidence summary"
        title={outcome}
        helper={analysis.intent?.primary_goal || analysis.goals?.join(", ") || "Compare the products returned by chat."}
        label={showActions ? "Review products" : nextView === "explanation" ? "Review explanation" : "Plan a test"}
        onReview={() => setActiveTab(showActions ? "evidence" : nextView)}
      >
        <div className="lab-summary">
          <span>{normalizedEvidenceProducts.length} found</span>
          {!hasTarget && <span>No product selected</span>}
          {matchedScore !== null && <span>{Math.round(matchedScore * 100)}% alignment</span>}
          {scoreDeficit !== null && scoreDeficit > 0 && (
            <span>{Math.round(scoreDeficit * 100)} points behind the leader</span>
          )}
          {averageScore !== null && <span>{Math.round(averageScore * 100)}% average alignment</span>}
        </div>
      </LabGuide>
      <nav className="section-links" aria-label="Evidence views">
        {views.map(([key, label]) => (
          <button key={key} type="button" aria-pressed={activeTab === key}
            onClick={() => setActiveTab(key)}>{label}</button>
        ))}
      </nav>
      <div className="evidence-meta">
        <span>Evidence source: {sourceSessionId ? "connected chat" : "not linked"}</span>
        {refreshedAt && <span>Refreshed {new Date(refreshedAt).toLocaleString()}</span>}
        {onOpenChat && (
          <button type="button" className="button button--ghost" onClick={onOpenChat}>Refresh in chat</button>
        )}
      </div>
      <div className="evidence-panel__content">
        {activeTab === "evidence" && (
            <div className="evidence-grid">
              {normalizedEvidenceProducts.map((product) => {
                const productScore = scoreMap.get(product.id);
                const whySummary = product.metadata.alignment_reasoning;
                const highlights = productScore?.matched_capabilities ?? [];
                return (
                  <EvidenceCard
                    key={product.id}
                    product={product}
                    index={positions.get(product.id)}
                    whySummary={typeof whySummary === "string" ? whySummary : undefined}
                    highlightSignals={highlights}
                  />
                );
              })}
            </div>
        )}
        {activeTab === "explanation" && (
          <div className="explanation-content">
            <div className="explain-grid">
              <div className="explain-card">
                <div className="explain-card__title">Top matches</div>
                {!winners.length && <p>No alignment scores available.</p>}
                <div className="winner-list">
                  {winners.map((winner) => (
                    <div key={winner.id} className="winner-item">
                      <div className="winner-item__header">
                        <span className="winner-item__name">{winner.name}</span>
                        <span className="winner-item__score">
                          {(winner.score * 100).toFixed(0)}%
                        </span>
                      </div>
                      <p className="winner-item__reason">{winner.reasoning}</p>
                      {winner.matched.length > 0 && (
                        <div className="signal-list">
                          {winner.matched.slice(0, 4).map((signal) => (
                            <span
                              key={signal}
                              className="signal-chip"
                              title={signal}
                            >
                              {signal}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
              <div className="explain-card">
                <div className="explain-card__title">Copy comparison</div>
                <div className="signal-columns">
                  <div>
                    <div className="signal-heading">Missing in our copy</div>
                    <div className="signal-list">
                      {(!targetProductCopy ? ["Copy unavailable"] : missingGoalSignals.length
                        ? missingGoalSignals
                        : ["No gaps detected"]
                      ).map((signal) => (
                        <span
                          key={signal}
                          className="signal-chip muted"
                          title={signal}
                        >
                          {signal}
                        </span>
                      ))}
                    </div>
                  </div>
                  <div>
                    <div className="signal-heading">Unique to our copy</div>
                    <div className="signal-list">
                      {(!targetProductCopy ? ["Copy unavailable"] : extraSignals.length
                        ? extraSignals
                        : ["No unique signals"]
                      ).map((signal) => (
                        <span
                          key={signal}
                          className="signal-chip neutral"
                          title={signal}
                        >
                          {signal}
                        </span>
                      ))}
                    </div>
                  </div>
                </div>
              </div>
              <div className="explain-card">
                <div className="explain-card__title">Your copy summary</div>
                <p className="copy-block">
                  {targetProductCopy
                    ? targetProductCopy
                    : "No stored copy found for this product yet."}
                </p>
                {targetProductUrl && (
                  <a
                    className="copy-link"
                    href={targetProductUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    Source URL →
                  </a>
                )}
                <div>
                  <div className="signal-heading">Signals detected</div>
                  <div className="signal-list">
                    {(detectedSignals.length
                      ? detectedSignals
                      : ["No clear signals detected"]
                    ).map((signal) => (
                      <span
                        key={signal}
                        className="signal-chip neutral"
                        title={signal}
                      >
                        {signal}
                      </span>
                    ))}
                  </div>
                </div>
              </div>
            </div>
            <details className="workspace-disclosure evidence-advanced">
              <summary className="panel__details-summary">
                Scoring details and signal estimates
              </summary>
              <div className="explain-grid">
                <div className="explain-card">
                  <div className="explain-card__title">Alignment score distribution</div>
                  <div className="histogram">
                    {histogram.map((bucket) => (
                      <div key={bucket.label} className="histogram__row">
                        <span className="histogram__label">{bucket.label}</span>
                        <div className="histogram__bar">
                          <span
                            className="histogram__fill"
                            style={{
                              width: `${(bucket.count / maxBucket) * 100}%`,
                            }}
                          />
                        </div>
                        <span className="histogram__count">{bucket.count}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </details>
            <details
              className="workspace-disclosure evidence-advanced"
            >
              <summary className="panel__details-summary">
                Advanced signal weighting and diagnostics
              </summary>
              <div className="explain-grid explain-grid--signals">
                <div className="explain-card">
                  <div className="explain-card__title">Intent and goal signals</div>
                  <p className="explain-card__note">
                    Derived from the clarified intent. Higher weight = more explicit in
                    the query.
                  </p>
                  <div className="signal-list">
                    {(intentSignalsWeighted.length
                      ? intentSignalsWeighted
                      : [{ signal: "No intent signals", weight: 0 }]
                    ).map((item) => (
                      <span
                        key={item.signal}
                        className="signal-chip"
                        title={item.signal}
                      >
                        {item.signal} · {Math.round(item.weight * 100)}%
                      </span>
                    ))}
                  </div>
                  <div className="signal-legend">
                    <span className="signal-legend__label">Weight</span>
                    <span className="signal-legend__detail">
                      Confidence × explicitness in the query
                    </span>
                  </div>
                </div>
                <div className="explain-card">
                  <div className="explain-card__title">Evidence signals</div>
                  <p className="explain-card__note">
                    Extracted from top-ranked products. Higher weight = more frequent
                    among winners.
                  </p>
                  <div className="signal-list">
                    {(evidenceSignalsWeighted.length
                      ? evidenceSignalsWeighted
                      : [{ signal: "No evidence signals", weight: 0 }]
                    ).map((item) => (
                      <span
                        key={item.signal}
                        className="signal-chip neutral"
                        title={item.signal}
                      >
                        {item.signal} · {Math.round(item.weight * 100)}%
                      </span>
                    ))}
                  </div>
                  <div className="signal-legend">
                    <span className="signal-legend__label">Weight</span>
                    <span className="signal-legend__detail">
                      Frequency among winners × alignment score
                    </span>
                  </div>
                </div>
                <div className="explain-card">
                  <div className="explain-card__title">Copy presence</div>
                  <p className="explain-card__note">
                    Whether our current copy already contains each signal.
                  </p>
                  <div className="signal-list">
                    {(copyPresenceWeighted.length
                      ? copyPresenceWeighted
                      : [{ signal: "No copy signals", present: false }]
                    ).map((item) => (
                      <span
                        key={item.signal}
                        className={`signal-chip ${item.present ? "" : "muted"}`}
                        title={item.signal}
                      >
                        {item.signal} · {!targetProductCopy ? "Unknown" : item.present ? "Yes" : "No"}
                      </span>
                    ))}
                  </div>
                  <div className="signal-legend">
                    <span className="signal-legend__label">Signal check</span>
                    <span className="signal-legend__detail">
                      Phrase-level coverage in current copy
                    </span>
                  </div>
                </div>
                <div className="explain-card">
                  <div className="explain-card__title">Specificity vs breadth</div>
                  <p className="explain-card__note">
                    Specificity helps you win the exact intent; breadth expands adjacent
                    discovery.
                  </p>
                  <div className="signal-list">
                    <span className="signal-chip">
                      Specificity · {Math.round(specificityRatio * 100)}%
                    </span>
                    <span className="signal-chip neutral">
                      Breadth · {Math.round((1 - specificityRatio) * 100)}%
                    </span>
                  </div>
                  <p className="summary-card__note">
                    Intent signals drive specificity; evidence signals drive breadth.
                  </p>
                  <div className="signal-legend">
                    <span className="signal-legend__label">Interpretation</span>
                    <span className="signal-legend__detail">
                      High specificity = tight intent fit; high breadth = wider reach
                    </span>
                  </div>
                </div>
              </div>
            </details>
          </div>
        )}
        {activeTab === "actions" && (
          <div className="actions-content">
            <div className="action-card">
              <div className="action-card__title">Recommended next test</div>
              <p className="action-card__text">
                {missingSignals.length
                  ? "Choose one relevant feature below. If the product supports it, compare a description that mentions it with your current copy."
                  : "Try a related buyer question in simulation and compare which products appear."}
              </p>
              <div className="signal-list">
                {missingSignals.slice(0, 4).map((signal) => (
                  <span key={signal} className="signal-chip" title={signal}>
                    {signal}
                  </span>
                ))}
              </div>
              {onOpenSimulation && (
                <button
                  type="button"
                  className="button button--primary-subtle"
                  onClick={onOpenSimulation}
                >
                  Open simulation
                </button>
              )}
              {onOpenExperiments && (
                <button
                  type="button"
                  className="button button--ghost"
                  onClick={onOpenExperiments}
                >
                  Open experiments
                </button>
              )}
            </div>
          </div>
        )}
      </div>
      <style jsx>{`
        .evidence-meta {
          display: flex;
          gap: 6px 16px;
          flex-wrap: wrap;
          align-items: center;
          padding-block: 14px;
          font-size: 13px;
          color: var(--text-secondary);
        }
        .explain-grid {
          display: grid;
          gap: 16px;
          grid-template-columns: repeat(3, minmax(0, 1fr));
        }

        .explain-grid--signals {
          margin-top: 16px;
        }

        .evidence-advanced {
          margin-top: 16px;
        }

        @media (max-width: 1200px) {
          .explain-grid {
            grid-template-columns: repeat(2, minmax(0, 1fr));
          }
        }

        @media (max-width: 720px) {
          .explain-grid {
            grid-template-columns: 1fr;
          }
        }

        .explain-card__note {
          margin: 0 0 10px;
          font-size: 0.82rem;
          color: var(--text-secondary);
          line-height: 1.45;
        }

        .signal-legend {
          margin-top: 10px;
          padding-top: 10px;
          border-top: 1px solid var(--border);
          display: flex;
          gap: 8px;
          flex-wrap: wrap;
          font-size: 0.78rem;
          color: var(--text-secondary);
        }

        .signal-legend__label {
          text-transform: uppercase;
          letter-spacing: 0.08em;
          font-size: 0.68rem;
          color: var(--text-secondary);
        }

        .summary-card__note {
          margin: 0;
          font-size: 0.78rem;
          color: var(--text-secondary);
          line-height: 1.4;
        }

        .evidence-grid {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(min(100%, 320px), 1fr));
          gap: 1.25rem;
        }

        @media (max-width: 768px) {
          .evidence-grid {
            grid-template-columns: 1fr;
          }
        }

        .explanation-content,
        .actions-content {
          max-width: 100%;
          margin: 0 auto;
          width: 100%;
        }


        .explain-card,
        .action-card {
          background: rgba(var(--ink-rgb), 0.03);
          border: 1px solid var(--border);
          border-radius: 10px;
          padding: 1.25rem;
          display: flex;
          flex-direction: column;
          gap: 0.85rem;
          min-width: 0;
        }

        .explain-card__title,
        .action-card__title {
          font-size: 0.8rem;
          text-transform: uppercase;
          letter-spacing: 0.08em;
          color: var(--text-secondary);
          font-weight: 600;
        }

        .histogram {
          display: flex;
          flex-direction: column;
          gap: 0.5rem;
        }

        .histogram__row {
          display: grid;
          grid-template-columns: 60px 1fr 30px;
          gap: 0.5rem;
          align-items: center;
          font-size: 0.75rem;
          color: var(--text-secondary);
        }

        .histogram__bar {
          height: 6px;
          border-radius: 999px;
          background: rgba(var(--ink-rgb), 0.05);
          overflow: hidden;
        }

        .histogram__fill {
          display: block;
          height: 100%;
          background: rgba(var(--ink-rgb), 0.5);
        }

        .winner-list {
          display: flex;
          flex-direction: column;
          gap: 0.75rem;
        }

        .winner-item__header {
          display: flex;
          justify-content: space-between;
          font-weight: 600;
          color: var(--text-primary);
        }

        .winner-item__reason {
          margin: 0;
          font-size: 0.85rem;
          color: var(--text-secondary);
        }

        .signal-columns {
          display: grid;
          grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
          gap: 1rem;
          align-items: start;
          flex: 1;
          min-height: 0;
        }

        .signal-columns > div {
          display: flex;
          flex-direction: column;
          min-height: 0;
        }

        .signal-heading {
          font-size: 0.75rem;
          text-transform: uppercase;
          color: var(--text-secondary);
          margin-bottom: 0.5rem;
        }

        .signal-list {
          display: flex;
          flex-wrap: wrap;
          gap: 0.4rem;
          overflow-y: auto;
          padding-right: 0.25rem;
          min-width: 0;
          align-items: flex-start;
          flex: 1;
        }

        .signal-chip {
          padding: 0.3rem 0.6rem;
          border-radius: 8px;
          background: rgba(var(--ink-rgb), 0.04);
          border: 1px solid var(--border);
          color: var(--text-primary);
          font-size: 0.75rem;
          text-transform: none;
          letter-spacing: 0.01em;
          max-width: 100%;
          white-space: normal;
          line-height: 1.35;
          overflow-wrap: anywhere;
          display: inline-flex;
          align-items: flex-start;
          text-align: left;
        }

        .signal-chip.muted {
          background: rgba(var(--ink-rgb), 0.03);
          border-color: rgba(var(--ink-rgb), 0.08);
          color: var(--text-secondary);
        }

        .signal-chip.neutral {
          background: rgba(var(--ink-rgb), 0.05);
          border-color: rgba(var(--ink-rgb), 0.12);
          color: var(--text-secondary);
        }

        .action-card__text {
          font-size: 0.9rem;
          color: var(--text-secondary);
          margin: 0;
        }

        .action-card__note {
          font-size: 0.8rem;
          color: var(--accent);
          margin: 0;
        }

        .signal-list::-webkit-scrollbar {
          width: 0;
          height: 0;
        }

        .signal-list {
          scrollbar-width: none;
        }

        .copy-block {
          margin: 0;
          font-size: 0.88rem;
          line-height: 1.6;
          color: var(--text-secondary);
          white-space: pre-wrap;
        }

        .copy-link {
          color: var(--accent);
          text-decoration: none;
          font-weight: 600;
          font-size: 0.8rem;
        }

        .copy-link:hover {
          color: var(--accent);
          text-decoration: underline;
        }

      `}</style>
    </div>
  );
}
