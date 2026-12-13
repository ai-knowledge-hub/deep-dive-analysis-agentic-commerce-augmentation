"use client";

import React, { useEffect, useRef, useState } from "react";
import { getAgentRun, getAgentRunCompletion, listExperimentMetrics } from "../../lib/api";
import type { AgentRunDetailResponse, ExperimentMetric } from "../../lib/types";
import type { AgentRunCompletion } from "../../lib/completionTypes";
import { workspaceRequest } from "../../lib/workspace";

type Data = { detail: AgentRunDetailResponse; completion: AgentRunCompletion; metrics: ExperimentMetric[] };
type Props = { runId: string; experimentId: string; clientId: string; userId: string | null };

export function RunExperimentResults({ runId, experimentId, clientId, userId }: Props) {
  const scope = JSON.stringify([runId, experimentId, clientId, userId]);
  const activeScope = useRef(scope);
  activeScope.current = scope;
  const [result, setResult] = useState<{ scope: string; data: Data } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let active = true;
    setResult(null); setError(null);
    if (!clientId || !userId) return;
    void Promise.all([getAgentRun(runId, { limit: 500 }, userId), getAgentRunCompletion(runId, userId), listExperimentMetrics(experimentId, userId)])
      .then(([detail, authority, metrics]) => {
        if (!active) return;
        if (detail.run.id !== runId || detail.run.experiment_id !== experimentId || detail.run.client_id !== clientId || authority.completion.workflow_id !== runId || authority.completion.tenant_id !== clientId) throw new Error("Result scope does not match this run.");
        setResult({ scope, data: { detail, completion: authority.completion, metrics: metrics.metrics } });
      }).catch(() => { if (active) setError("This run’s saved results are unavailable. Refresh to try again."); });
    return () => { active = false; };
  }, [scope, runId, experimentId, clientId, userId, refresh]);
  const data = result?.scope === scope ? result.data : null;
  const current = data?.completion.projection.freshness === "current";
  const accepted = new Set(current ? data?.completion.accepted_results.filter((r) => r.validation_status === "accepted").map((r) => r.task_id) : []);
  const measured = data?.detail.actions.filter((a) => ["run_control_baseline", "run_variant"].includes(a.capability_name) && a.status === "executed" && Boolean(a.receipt_id) && accepted.has(a.id)) ?? [];
  const validation = data?.detail.actions.find((a) => a.capability_name === "request_synthetic_validation");
  async function returnToChat() {
    try {
      const history = await workspaceRequest<{ session_id: string }>(clientId, { operation: "open", run_id: runId, reuse_existing: true });
      if (activeScope.current !== scope) return;
      window.location.assign(`/?conversation=${encodeURIComponent(history.session_id)}`);
    } catch { if (activeScope.current !== scope) return; setError("The conversation could not be opened. Inspect the saved run or try again."); }
  }
  return <main className="workspace-main saved-results">
    <h1>Saved run results</h1>
    <p>Only accepted results linked to this run are shown. Experiment history is available separately.</p>
    <div className="panel__actions"><button type="button" className="button button--primary" onClick={() => void returnToChat()}>Back to chat</button><button type="button" className="button button--ghost" onClick={() => setRefresh((v) => v + 1)}>Refresh results</button><a href={`/runs?run_id=${encodeURIComponent(runId)}`}>Inspect run</a></div>
    {error && <p role="alert">{error}</p>}
    {(!clientId || !userId) && <p role="status">Select a tenant and sign in to view saved results.</p>}
    {clientId && userId && !data && !error && <p role="status">Loading saved results…</p>}
    {data && <>
      <p>Objective: {String(data.detail.run.objective?.goal ?? "Selected experiment")}</p>
      <p>Objective completion: {current ? data.completion.authoritative_decision?.status ?? "unavailable" : "unverified — completion view is stale"}.</p>
      {!current && <p role="status">Refresh before interpreting this run’s results.</p>}
      {current && measured.length === 0 && <p>No accepted measurements are available for this run yet.</p>}
      {measured.map((action) => {
        const metric = data.metrics.find((m) => m.id === action.outputs?.metric_id && m.experiment_id === experimentId && m.variant_id === action.outputs?.variant_id);
        const m = metric?.metrics;
        return <section className="panel" key={action.id} aria-label={action.capability_name === "run_control_baseline" ? "Control baseline" : "Candidate result"}>
          <h2>{action.capability_name === "run_control_baseline" ? "Control baseline" : "Candidate result"}</h2>
          {m ? <><dl><dt>Wins</dt><dd>{number(m.wins)} / {number(m.total_runs)}</dd><dt>Win rate</dt><dd>{typeof m.win_rate === "number" ? `${(m.win_rate * 100).toFixed(0)}%` : "Unavailable"}</dd><dt>Average score</dt><dd>{number(m.avg_score, 4)}</dd><dt>Frozen snapshot</dt><dd>{number(m.snapshot_version)}</dd><dt>Retrieval fallbacks</dt><dd>{number(m.retrieval_fallback_runs)}</dd></dl><p>Exploratory screening scores. Customer performance and independent judge agreement are not established by this measurement.</p></> : <p role="status">The accepted measurement’s exact metric record is not available in this view.</p>}
          <details><summary>Result provenance</summary><p style={{ overflowWrap: "anywhere" }}>Action {action.id} · Metric {String(action.outputs?.metric_id ?? "unavailable")} · Receipt {action.receipt_id ?? "unavailable"}</p></details>
        </section>;
      })}
      <section className="panel" aria-label="Run validation"><h2>Validation for this run</h2><p>{validation?.status === "executed" && accepted.has(validation.id) ? `Validation job linked: ${validation.validation_job_id ?? "inspect the action record"}. Review its evidence before relying on it.` : "Pending — this run has no accepted synthetic-validation result."}</p><p>Earlier experiment validation records do not verify this run.</p></section>
    </>}
    <p><a href={`/experiments?experiment_id=${encodeURIComponent(experimentId)}`}>View experiment history</a> · <a href={`/experiments?experiment_id=${encodeURIComponent(experimentId)}#product-diagnostic`}>Open buyer scenario diagnostic</a></p>
    <p>Diagnostic records cover the experiment and do not verify this run’s completion.</p>
  </main>;
}

function number(value: unknown, decimals = 0) {
  return typeof value === "number" && Number.isFinite(value) ? value.toFixed(decimals) : "Unavailable";
}
