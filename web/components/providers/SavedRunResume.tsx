"use client";
import React, { useState } from "react";
import { providerRequest, useAIProviders } from "./AIProvidersContext";
import { useReviewExpiry } from "./useReviewExpiry";

export type RenewalState = { available: boolean; reason?: string; action_id?: string; completed_actions?: number;
  recorded_charge?: string; original_ceiling?: string; maximum_replacement_ceiling?: string; previous_key_expires_at?: string };
type Review = { proposal_digest: string; proposal: { proposal_id: string; expires_at: string;
  binding: { model: string; ceiling: string }; funding: { original_ceiling: string; recorded_charge: string; remaining_credits: string } } };

export function SavedRunAccess({ clientId, runId, state, connected, terminal, unavailable, onRetry, onRefresh }: {
  clientId: string; runId: string; state: RenewalState | null; connected: boolean; terminal: boolean; onRefresh: () => Promise<void>;
  unavailable: boolean; onRetry: () => void;
}) {
  const provider = useAIProviders();
  if (terminal || connected || provider?.statusUnavailable) return null;
  if (unavailable) return <div><p role="status">Saved run access could not be checked. Paid work is stopped; your progress remains saved.</p><button className="button" type="button" onClick={onRetry}>Retry saved run access</button></div>;
  if (!state) return null;
  if (!state.available) return <p>{state.reason}</p>;
  return <SavedRunResume key={`${clientId}:${runId}:${provider?.session.connection_id ?? "none"}:${provider?.session.model ?? "none"}`}
    clientId={clientId} runId={runId} state={state} connected={Boolean(provider?.session.connected)} onRefresh={onRefresh} />;
}

export function SavedRunResume({ clientId, runId, state, connected, onRefresh }: {
  clientId: string; runId: string; state: RenewalState; connected: boolean; onRefresh: () => Promise<void>;
}) {
  const [review, setReview] = useState<Review | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState<string | null>(null);
  const expired = useReviewExpiry(review?.proposal.expires_at);
  async function request(confirm: boolean) {
    if (busy || !connected || !state.action_id || (confirm && !review)) return;
    setBusy(true); setError(null);
    try {
      const result = await providerRequest(clientId, { run_id: runId, action_id: state.action_id,
        ...(confirm && review ? { operation: "confirm_connection_renewal", proposal_id: review.proposal.proposal_id, proposal_digest: review.proposal_digest }
          : { operation: "prepare_connection_renewal" }) });
      if (confirm) { setReview(null); await onRefresh(); }
      else setReview(result);
    } catch (reason) {
      setReview(null); setError(reason instanceof Error ? reason.message : "Reconnection unavailable");
      if (confirm) { try { await onRefresh(); } catch { setError("Refresh this saved run to check whether reconnection was recorded."); } }
    }
    finally { setBusy(false); }
  }
  return <section aria-label="Resume saved work">
    <h3>Resume saved work</h3>
    <p>Your progress is saved. {state.completed_actions} action(s) completed. Completed work will not be repeated.</p>
    <p>Recorded charges: {state.recorded_charge} of {state.original_ceiling} credits.</p>
    <p>Reconnect to continue this same run, then review the pending action. Reconnection grants no action approval and does not execute work.</p>
    {!connected && <p>Open AI providers and select the original model. A replacement key must have a cap of {state.maximum_replacement_ceiling} credits or less. {state.previous_key_expires_at && `Replacement is available after the previous key expires: ${new Date(state.previous_key_expires_at).toLocaleString()}.`}</p>}
    {connected && !review && <button className="button button--primary" type="button" disabled={busy} onClick={() => void request(false)}>Review reconnection</button>}
    {review && <form action="/api/ai-providers" method="post" aria-label="Confirm saved run reconnection" onSubmit={(event) => { event.preventDefault(); void request(true); }}>
      <p>Model: {review.proposal.binding.model}. Selected key cap: {review.proposal.binding.ceiling} credits. Remaining original budget: {review.proposal.funding.remaining_credits}.</p>
      <p>This access decision expires for review at {new Date(review.proposal.expires_at).toLocaleTimeString()}. If it expires, review again here; your saved run remains intact.</p>
      {expired && <p role="status">This review expired. Refresh the reconnection review to continue here.</p>}
      <button className="button button--primary" type="submit" disabled={!connected || busy || expired}>{busy ? "Reconnecting…" : "Confirm reconnection"}</button>
      <button className="button" type="button" disabled={busy} onClick={() => void request(false)}>Refresh reconnection review</button>
    </form>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
