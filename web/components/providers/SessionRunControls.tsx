"use client";
import React, { useState } from "react";
import { useTenant } from "../tenant/TenantProvider";
import { providerRequest, useAIProviders } from "./AIProvidersContext";
import type { AgentRun, AgentAction } from "../../lib/types";
import { CheckpointRecoveryControls } from "./CheckpointRecoveryControls";

export function SessionRunControls({ run, actions, onRefresh }: { run: AgentRun; actions: AgentAction[]; onRefresh: () => Promise<void> }) {
  if (!run.objective?.provider_connection) return null;
  return <ConnectedRunControls run={run} actions={actions} onRefresh={onRefresh} />;
}

function ConnectedRunControls({ run, actions, onRefresh }: { run: AgentRun; actions: AgentAction[]; onRefresh: () => Promise<void> }) {
  const provider = useAIProviders(), { clientId } = useTenant();
  const [busy, setBusy] = useState(false), [error, setError] = useState<string | null>(null);
  const [budgetVerified, setBudgetVerified] = useState(false);
  const binding = run.objective?.provider_connection as { connection_id?: string; model?: string } | undefined;
  if (!binding) return null;
  const action = actions.find((item) => item.status === "approved");
  const connected = provider?.session.connected && provider.session.connection_id === binding.connection_id;
  async function step() {
    if (!action || busy) return;
    setBusy(true); setError(null);
    try { await providerRequest(clientId, { operation: "step", run_id: run.id, action_id: action.id }); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "The approved step could not run"); }
    finally { try { await onRefresh(); } catch { setError("Refresh the run to inspect its recorded outcome before continuing."); } setBusy(false); }
  }
  return <section className="workspace-session-execution" aria-label="Session model access">
    <p>Reviewed model: {binding.model}. {connected ? "Session connected." : "Session connection unavailable. Paid work is stopped; no fallback key will be used."}</p>
    {["paused", "failed"].includes(run.status ?? "") && actions.filter((a) => a.capability_name === "freeze_retrieval_protocol" && ["executing", "failed"].includes(a.status ?? "")).map((a) =>
      <CheckpointRecoveryControls key={`${clientId}:${run.id}:${a.id}`} clientId={clientId} runId={run.id} actionId={a.id} connected={Boolean(connected)} onRefresh={onRefresh} />)}
    {actions.every((item) => item.status === "proposed") && <><p>Verify the credit budget for this run before approving actions. This also retries a temporary setup failure.</p><button type="button" disabled={!connected || busy || budgetVerified} onClick={async () => {
      setBusy(true); setError(null);
      try { await providerRequest(clientId, { operation: "enroll", run_id: run.id }); setBudgetVerified(true); }
      catch (reason) { setError(reason instanceof Error ? reason.message : "Budget setup unavailable"); }
      finally { setBusy(false); }
    }}>{budgetVerified ? "Credit budget verified" : "Verify credit budget"}</button></>}
    <button type="button" disabled={!connected || !action || busy || ["paused", "failed", "completed", "canceled", "cancelled"].includes(run.status ?? "")} onClick={() => void step()}>{busy ? "Running approved step…" : "Run next approved step"}</button>
    {!action && <small>Review and approve an action before running a step.</small>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
