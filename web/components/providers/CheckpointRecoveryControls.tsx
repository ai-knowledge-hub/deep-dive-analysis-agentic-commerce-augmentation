"use client";
import React, { useEffect, useState } from "react";
import { providerRequest } from "./AIProvidersContext";

type Checkpoint = { available: boolean; reason?: string; checkpoint_digest?: string; saved_responses?: number };
type Props = { clientId: string; runId: string; actionId: string; connected: boolean; onRefresh: () => Promise<void> };

export function CheckpointRecoveryControls({ clientId, runId, actionId, connected, onRefresh }: Props) {
  const [checkpoint, setCheckpoint] = useState<Checkpoint | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    void providerRequest(clientId, { operation: "checkpoint", run_id: runId, action_id: actionId })
      .then((value) => { if (active) setCheckpoint(value); })
      .catch((reason) => { if (active) { setCheckpoint({ available: false, reason: "Saved recovery unavailable. Refresh this run." }); setError(reason instanceof Error ? reason.message : "Checkpoint unavailable"); } });
    return () => { active = false; };
  }, [clientId, runId, actionId]);
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !connected || !checkpoint?.available || !checkpoint.checkpoint_digest) return;
    setBusy(true); setError(null);
    try {
      await providerRequest(clientId, { operation: "continue", run_id: runId, action_id: actionId, checkpoint_digest: checkpoint.checkpoint_digest });
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Continuation is blocked"); }
    finally {
      try { await onRefresh(); } catch { setError("Refresh the run to inspect its recorded outcome before continuing."); }
      try { setCheckpoint(await providerRequest(clientId, { operation: "checkpoint", run_id: runId, action_id: actionId })); }
      catch { setCheckpoint({ available: false, reason: "Unable to recheck the saved action. Refresh this run before continuing." }); }
      setBusy(false);
    }
  }
  return <section aria-label="Saved action recovery">
    <p role="status">{!checkpoint ? "Checking saved paid responses…" : checkpoint.available
      ? `${checkpoint.saved_responses} paid response(s) saved. This action is waiting for billing counters; it has not completed.`
      : checkpoint.reason}</p>
    {checkpoint?.available && <form action="/api/ai-providers" method="post" onSubmit={submit} aria-label="Continue the saved action">
      <p>Continue this same action using the saved responses. Only missing model requests may be sent, under its original approval, model and credit ceiling.</p>
      <button type="submit" disabled={!connected || busy}>{busy ? "Continuing saved action…" : "Confirm and continue saved action"}</button>
    </form>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
