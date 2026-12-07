"use client";
import React, { useState } from "react";
import { providerRequest } from "./AIProvidersContext";

type Proposal = {
  proposal_digest: string;
  proposal: { proposal_id: string; expires_at: string; binding: { model: string; ceiling: string };
    checkpoint: { saved_responses: number }; funding: { original_ceiling: string; recorded_charge: string; remaining_credits: string } };
};

export function RecoveryAuthorization({ clientId, runId, actionId, connected, onConfirmed }: {
  clientId: string; runId: string; actionId: string; connected: boolean; onConfirmed: () => Promise<void>;
}) {
  const [review, setReview] = useState<Proposal | null>(null);
  const [busy, setBusy] = useState(false), [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function request(confirm: boolean) {
    if (busy || !connected || (confirm && !review)) return;
    setBusy(true); setError(null); setMessage(null);
    try {
      const result = await providerRequest(clientId, { run_id: runId, action_id: actionId,
        ...(confirm && review ? { operation: "confirm_reauthorization", proposal_id: review.proposal.proposal_id, proposal_digest: review.proposal_digest }
          : { operation: "prepare_reauthorization" }) });
      if (confirm) { setReview(null); setMessage("Recovery authorized. Review and continue the saved action below; no model calls were made."); await onConfirmed(); }
      else setReview(result);
    } catch (reason) { setReview(null); setError(reason instanceof Error ? reason.message : "Recovery authorization unavailable"); }
    finally { setBusy(false); }
  }
  return <section aria-label="Renew saved action authorization">
    <p>If the session or approval expired, connect with a suitable cap, select the original model, then review a fresh recovery decision.</p>
    {!review && !message && <button className="button button--primary" type="button" disabled={!connected || busy} onClick={() => void request(false)}>Review recovery authorization</button>}
    {review && <form action="/api/ai-providers" method="post" aria-label="Confirm recovery authorization" onSubmit={(event) => { event.preventDefault(); void request(true); }}>
      <p>Resume the same action with {review.proposal.checkpoint.saved_responses} saved paid response(s) and model {review.proposal.binding.model}.</p>
      <p>Original budget: {review.proposal.funding.original_ceiling} credits. Recorded charges: {review.proposal.funding.recorded_charge}. Remaining: {review.proposal.funding.remaining_credits}. Selected key cap: {review.proposal.binding.ceiling}.</p>
      <p>This renews permission for missing work and binds this session to the remaining run. Later actions still require their own approvals. Review expires {new Date(review.proposal.expires_at).toLocaleTimeString()}.</p>
      <button className="button button--primary" type="submit" disabled={!connected || busy}>{busy ? "Confirming recovery…" : "Confirm recovery authorization"}</button>
    </form>}
    {message && <p role="status">{message}</p>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
