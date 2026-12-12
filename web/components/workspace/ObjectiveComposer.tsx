"use client";
import React, { useRef, useState } from "react";
import { useAIProviders } from "../providers/AIProvidersContext";
import { AIProvidersDialog } from "../providers/AIProvidersDialog";
import type { useOperatorWorkspace } from "./useOperatorWorkspace";

export function ObjectiveComposer({ workspace }: { workspace: ReturnType<typeof useOperatorWorkspace> }) {
  const { busy, ready, draft, setDraft, send, proposal, history } = workspace;
  const providers = useAIProviders();
  const [setup, setSetup] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const needsProvider = process.env.NEXT_PUBLIC_SESSION_PROVIDERS_REQUIRED === "true"
    && !(providers?.session.connected && providers.session.model);
  const needsSetup = ready && needsProvider;
  const canReview = ready && !busy && !needsProvider && Boolean(draft.trim());
  const setupLabel = providers?.statusUnavailable ? "Check AI access"
    : providers?.session.connected ? "Choose a model" : "Set up AI access";

  return <>
    <form className="workspace-composer" onSubmit={(event) => {
      event.preventDefault();
      if (canReview) void send(draft.trim());
    }}>
      <label className="workspace-sr-only" htmlFor="objective">Your objective</label>
      <textarea id="objective" ref={field} value={draft} maxLength={2000} onChange={(e) => setDraft(e.target.value)}
        placeholder="What would you like Scout to compare?" rows={3} required disabled={busy} />
      <div>
        {needsSetup ? <>
          <span>{providers?.statusUnavailable ? "We couldn’t check your connection." : "Choose an OpenRouter model for this run."}</span>
          <button className="workspace-submit" type="button" disabled={busy} aria-haspopup="dialog" onClick={() => setSetup(true)}>{setupLabel}</button>
        </> : <>
          <span>Each step needs your approval</span>
          <button className="workspace-submit" type="submit" disabled={!canReview}>
            {busy ? "Preparing…" : proposal ? "Revise objective" : "Review objective"}
          </button>
        </>}
      </div>
    </form>
    {!history && !busy && !draft && <button type="button" className="workspace-example" onClick={() => {
      setDraft("Compare my new product description with the original.");
      field.current?.focus();
    }}>Try an example <span aria-hidden="true">↗</span></button>}
    {setup && <AIProvidersDialog open onClose={() => { setSetup(false); field.current?.focus(); }} />}
  </>;
}
