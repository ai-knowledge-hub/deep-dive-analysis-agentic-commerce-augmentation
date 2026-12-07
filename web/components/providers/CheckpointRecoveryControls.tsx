"use client";
import React, { useEffect, useRef, useState } from "react";
import { providerRequest } from "./AIProvidersContext";
import { RecoveryAuthorization } from "./RecoveryAuthorization";

type Checkpoint = { available: boolean; reason?: string; checkpoint_digest?: string; saved_responses?: number; maximum_replacement_ceiling?: string; recorded_charge?: string; original_ceiling?: string; authorization_required?: boolean };
type Props = { clientId: string; runId: string; actionId: string; connected: boolean; sessionConnected?: boolean; statusUnavailable?: boolean; onRefresh: () => Promise<void> };

export function CheckpointRecoveryControls({ clientId, runId, actionId, connected, sessionConnected = connected, statusUnavailable = false, onRefresh }: Props) {
  const [checkpoint, setCheckpoint] = useState<Checkpoint | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState<string | null>(null);
  const button = useRef<HTMLButtonElement>(null), focusAfterAuthorization = useRef(false);
  const needsAuthorization = !connected || Boolean(checkpoint?.authorization_required);
  useEffect(() => {
    let active = true;
    void providerRequest(clientId, { operation: "checkpoint", run_id: runId, action_id: actionId })
      .then((value) => { if (active) setCheckpoint(value); })
      .catch((reason) => { if (active) { setCheckpoint({ available: false, reason: "Saved recovery unavailable. Refresh this run." }); setError(reason instanceof Error ? reason.message : "Checkpoint unavailable"); } });
    return () => { active = false; };
  }, [clientId, runId, actionId]);
  useEffect(() => {
    if (!needsAuthorization && focusAfterAuthorization.current) { button.current?.focus(); focusAfterAuthorization.current = false; }
  }, [needsAuthorization]);
  async function refresh() {
    await onRefresh();
    setCheckpoint(await providerRequest(clientId, { operation: "checkpoint", run_id: runId, action_id: actionId }));
  }
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || statusUnavailable || needsAuthorization || !checkpoint?.available || !checkpoint.checkpoint_digest) return;
    setBusy(true); setError(null);
    try {
      await providerRequest(clientId, { operation: "continue", run_id: runId, action_id: actionId, checkpoint_digest: checkpoint.checkpoint_digest });
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Continuation is blocked"); }
    finally {
      try { await refresh(); } catch { setError("Refresh the run to inspect its recorded outcome before continuing."); setCheckpoint(null); }
      setBusy(false);
    }
  }
  return <section aria-label="Saved action recovery">
    <p role="status">{!checkpoint ? "Checking saved paid responses…" : checkpoint.available
      ? `${checkpoint.saved_responses} paid response(s) saved. Continue from this checkpoint without repeating them.`
      : checkpoint.reason}</p>
    {checkpoint?.available && <>
      <p className="workspace-note">Recorded charges: {checkpoint.recorded_charge ?? "not yet loaded"} of {checkpoint.original_ceiling ?? "the original budget"} credits.</p>
      {statusUnavailable ? <p>Check provider connection status before continuing. The saved responses remain intact.</p> : needsAuthorization ? <>
        <h4>1. Authorize recovery</h4>
        {!sessionConnected && <p>Open AI providers to connect a session with the original model. {checkpoint.maximum_replacement_ceiling && `A replacement key must have a cap of ${checkpoint.maximum_replacement_ceiling} credits or less.`}</p>}
        {sessionConnected && <RecoveryAuthorization clientId={clientId} runId={runId} actionId={actionId} connected onConfirmed={async () => { focusAfterAuthorization.current = true; await refresh(); }} />}
        <p className="workspace-note">The continuation button appears after recovery authorization is confirmed.</p>
      </> : <form action="/api/ai-providers" method="post" onSubmit={submit} aria-label="Continue the saved action">
        <h4>Continue saved work</h4>
        <p>Saved responses will be reused. Only missing model requests may be sent, within the remaining approved budget.</p>
        <button ref={button} className="button button--primary" type="submit" disabled={busy}>{busy ? "Continuing saved action…" : "Confirm and continue saved action"}</button>
      </form>}
    </>}
    {error && <p role="alert">{error}</p>}
  </section>;
}
