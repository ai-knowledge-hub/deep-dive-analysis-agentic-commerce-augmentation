"use client";
import React, { useEffect, useState } from "react";
import { useTenant } from "../tenant/TenantProvider";
import { providerRequest, useAIProviders } from "./AIProvidersContext";
import type { AgentRun, AgentAction } from "../../lib/types";
import { CheckpointRecoveryControls } from "./CheckpointRecoveryControls";
import { workspaceActionLabel } from "../../lib/workspaceDisplay";
import { SavedRunAccess, type RenewalState } from "./SavedRunResume";
import { ApprovalRenewalControls } from "./ApprovalRenewalControls";

export function SessionRunControls({ run, actions, onRefresh }: { run: AgentRun; actions: AgentAction[]; onRefresh: () => Promise<void> }) {
  if (["completed", "canceled", "cancelled"].includes(run.status ?? "")) return null;
  if (!run.objective?.provider_connection) return null;
  return <SessionRunWithRenewal run={run} actions={actions} onRefresh={onRefresh} />;
}

function SessionRunWithRenewal({ run, actions, onRefresh }: { run: AgentRun; actions: AgentAction[]; onRefresh: () => Promise<void> }) {
  const { clientId } = useTenant();
  const next = actions.find((item) => item.status !== "executed");
  return <>
    {next && ["failed", "paused", "running", "planned"].includes(run.status ?? "") && <ApprovalRenewalControls
      key={`${clientId}:${run.id}:${next.id}:${next.status}:${run.status}`} clientId={clientId} runId={run.id} actionId={next.id} onRefresh={onRefresh} />}
    <ConnectedRunControls run={run} actions={actions} onRefresh={onRefresh} />
  </>;
}

function ConnectedRunControls({ run, actions, onRefresh }: { run: AgentRun; actions: AgentAction[]; onRefresh: () => Promise<void> }) {
  const provider = useAIProviders(), { clientId } = useTenant();
  const [busy, setBusy] = useState(false), [error, setError] = useState<string | null>(null);
  const [budgetVerified, setBudgetVerified] = useState(false);
  const [access, setAccess] = useState<{ connection_id?: string; model?: string } | null>(null);
  const [accessVersion, setAccessVersion] = useState(0);
  const [authorizationValid, setAuthorizationValid] = useState(false);
  const [accessError, setAccessError] = useState(false);
  const [renewal, setRenewal] = useState<RenewalState | null>(null);
  const actionProgress = actions.map((item) => `${item.id}:${item.status}`).join("|");
  useEffect(() => {
    let active = true;
    setAccess(null);
    setAuthorizationValid(false); setRenewal(null); setAccessError(false);
    void providerRequest(clientId, { operation: "access", run_id: run.id })
      .then((value) => { if (active) { setAccess(value.binding ?? null); setAuthorizationValid(value.authorization_valid !== false); setRenewal(value.renewal ?? null); } })
      .catch(() => { if (active) { setAccess(null); setAccessError(true); } });
    return () => { active = false; };
  }, [clientId, run.id, run.status, actionProgress, provider?.session.connection_id, accessVersion]);
  async function refreshAccess() { setAccessVersion((value) => value + 1); await onRefresh(); }
  const binding = access ?? run.objective?.provider_connection as { connection_id?: string; model?: string } | undefined;
  if (!binding) return null;
  const action = actions.find((item) => item.status === "approved");
  const terminal = ["failed", "completed", "canceled", "cancelled"].includes(run.status ?? "");
  const currentAction = actions.find((item) => item.status === "executing") ?? actions.find((item) => item.status === "failed") ?? action;
  const connected = authorizationValid && provider?.session.connected && provider.session.connection_id === binding.connection_id;
  async function step() {
    if (!action || busy) return;
    setBusy(true); setError(null);
    try { await providerRequest(clientId, { operation: "step", run_id: run.id, action_id: action.id }); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "The approved step could not run"); }
    finally { try { await onRefresh(); } catch { setError("Refresh the run to inspect its recorded outcome before continuing."); } setBusy(false); }
  }
  return <section className="workspace-session-execution" aria-label="Session model access">
    {currentAction && <h3>Action {currentAction.sequence}: {workspaceActionLabel(currentAction.capability_name)}</h3>}
    <p className="workspace-note">Reviewed model: {binding.model}. {provider?.statusUnavailable ? "Connection status is unavailable. Paid work is stopped until access is verified." : connected ? "Session connected." : provider?.session.connected ? "Provider connected; this run needs recovery authorization." : "Connect AI providers to authorize model access. Paid work is stopped."}</p>
    {provider?.statusUnavailable && <button className="button" type="button" disabled={provider.busy} onClick={() => void provider.refresh?.()}>Retry connection status</button>}
    <SavedRunAccess clientId={clientId} runId={run.id} state={renewal} connected={Boolean(connected)} terminal={terminal} unavailable={accessError} onRetry={() => setAccessVersion((value) => value + 1)} onRefresh={refreshAccess} />
    {["paused", "failed"].includes(run.status ?? "") && actions.filter((a) => a.capability_name === "freeze_retrieval_protocol" && ["executing", "failed"].includes(a.status ?? "")).map((a) =>
      <CheckpointRecoveryControls key={`${clientId}:${run.id}:${a.id}:${provider?.session.connection_id ?? "none"}`} clientId={clientId} runId={run.id} actionId={a.id} connected={Boolean(connected)} sessionConnected={Boolean(provider?.session.connected)} statusUnavailable={provider?.statusUnavailable} onRefresh={refreshAccess} />)}
    {actions.length > 0 && actions.every((item) => item.status === "proposed") && <><p>{budgetVerified ? "Review each step before you approve it." : "Check the budget before approving the first step. This check runs no model."}</p><button type="button" className={budgetVerified ? "button workspace-budget-verified" : "button button--primary"} disabled={!connected || busy || budgetVerified} onClick={async () => {
      setBusy(true); setError(null);
      try { await providerRequest(clientId, { operation: "enroll", run_id: run.id }); setBudgetVerified(true); }
      catch (reason) { setError(reason instanceof Error ? reason.message : "Budget setup unavailable"); }
      finally { setBusy(false); }
    }}>{budgetVerified ? "Credit budget verified" : busy ? "Checking budget…" : "Verify credit budget"}</button></>}
    {terminal && <p>This run is stopped. Its evidence remains available. Use an offered recovery review to continue eligible saved work; other failures need a separately reviewed recovery plan.</p>}
    {!terminal && action && run.status !== "paused" && <>
      {!connected && <p>Connect the reviewed session before executing this approved action.</p>}
      <button className="button button--primary" type="button" disabled={!connected || busy} onClick={() => void step()}>{busy ? "Running approved step…" : "Run next approved step"}</button>
    </>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
