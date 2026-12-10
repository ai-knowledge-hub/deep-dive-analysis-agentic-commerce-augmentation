"use client";
import React, { useEffect, useRef, useState } from "react";
import { providerRequest } from "./AIProvidersContext";

type Review = {
  proposal_digest: string;
  proposal: { proposal_id: string; expires_at: string; proof: { completed_actions: number } };
};

export function ApprovalRenewalControls({ clientId, runId, actionId, onRefresh }: {
  clientId: string; runId: string; actionId: string; onRefresh: () => Promise<void>;
}) {
  const [available, setAvailable] = useState(false);
  const [review, setReview] = useState<Review | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [recorded, setRecorded] = useState(false);
  const [now, setNow] = useState(Date.now());
  const active = useRef(true);
  useEffect(() => {
    active.current = true;
    let checking = false;
    async function check() {
      if (checking) return;
      checking = true;
      try {
        const result = await providerRequest(clientId, { operation: "approval_renewal_state", run_id: runId, action_id: actionId });
        if (active.current) setAvailable(result.available === true);
      } catch { /* Existing execution controls still fail closed; do not conceal them. */ }
      finally { checking = false; }
    }
    void check();
    function revisit() { setNow(Date.now()); void check(); }
    const timer = setInterval(revisit, 15000);
    window.addEventListener("focus", revisit);
    document.addEventListener("visibilitychange", revisit);
    return () => { active.current = false; clearInterval(timer); window.removeEventListener("focus", revisit); document.removeEventListener("visibilitychange", revisit); };
  }, [clientId, runId, actionId]);
  async function act(confirm: boolean) {
    if (busy) return;
    setBusy(true); setError(null);
    try {
      const result = await providerRequest(clientId, { operation: confirm ? "confirm_approval_renewal" : "prepare_approval_renewal", run_id: runId, action_id: actionId,
        ...(confirm && review ? { proposal_id: review.proposal.proposal_id, proposal_digest: review.proposal_digest } : {}) });
      if (!active.current) return;
      if (confirm) { setRecorded(true); setReview(null); setAvailable(false); await onRefresh(); }
      else { setReview(result); setNow(Date.now()); }
    } catch (reason) { if (active.current) setError(reason instanceof Error ? reason.message : "Approval refresh unavailable. Saved work is unchanged."); }
    finally { if (active.current) setBusy(false); }
  }
  if (recorded) return <section aria-label="Refresh expired approval">
    <p role="status">Fresh approval request recorded. Review and approve this action before resuming execution.</p>
    <button className="button" type="button" disabled={busy} onClick={() => {
      setBusy(true); setError(null);
      void onRefresh().catch(() => { if (active.current) setError("Refresh the saved run to see its recorded approval request."); })
        .finally(() => { if (active.current) setBusy(false); });
    }}>Refresh saved run</button>
    {error && <p role="alert">{error}</p>}
  </section>;
  if (!available && !review) return null;
  const expired = review ? !(Date.parse(review.proposal.expires_at) > now) : false;
  return <section aria-label="Refresh expired approval">
    <h3>Fresh approval is needed</h3>
    <p>The previous approval expired before this action started. Completed work and recorded charges are preserved.</p>
    {review ? <>
      <p>{review.proposal.proof.completed_actions} completed action(s) will be kept. Confirming restores this same action for fresh review and approval. It does not run the action or make a model call.</p>
      <p>Review expires: {new Date(review.proposal.expires_at).toLocaleString()}.</p>
      {expired && <p role="status">This review expired. Refresh it to continue; your saved work remains available.</p>}
      <button className="button button--primary" type="button" disabled={busy || expired} onClick={() => void act(true)}>Confirm fresh approval request</button>
      <button className="button" type="button" disabled={busy} onClick={() => void act(false)}>Refresh review</button>
    </> : <button className="button button--primary" type="button" disabled={busy} onClick={() => void act(false)}>Review approval refresh</button>}
    {busy && <p role="status">Checking saved work…</p>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
