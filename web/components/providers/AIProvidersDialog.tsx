"use client";
import React, { useEffect, useId, useRef, useState } from "react";
import { useAIProviders } from "./AIProvidersContext";
import "./providers.css";

export function AIProvidersDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const providers = useAIProviders();
  const dialog = useRef<HTMLDialogElement>(null), title = useId(), modelId = useId(), limitId = useId();
  const [query, setQuery] = useState(""), [model, setModel] = useState(""), [ceiling, setCeiling] = useState("5");
  useEffect(() => { if (open && !dialog.current?.open) dialog.current?.showModal(); else if (!open && dialog.current?.open) dialog.current?.close(); }, [open]);
  useEffect(() => { setModel(providers?.session.model ?? ""); }, [providers?.session.model]);
  const session = providers?.session;
  const models = (session?.models ?? []).filter((item) => `${item.name} ${item.id}`.toLowerCase().includes(query.toLowerCase()));
  const selected = session?.models?.find((item) => item.id === model);
  return <dialog ref={dialog} className="ai-providers-dialog" aria-labelledby={title} onClose={() => { setQuery(""); onClose(); }}>
    <header><div><p className="provider-eyebrow">Your model access</p><h1 id={title}>AI providers</h1></div><button type="button" autoFocus onClick={() => dialog.current?.close()} aria-label="Close AI providers">Close</button></header>
    <p>Connect your account and choose a model for a new run or to resume saved work. Existing runs keep their reviewed provider, model and original budget. Review reconnection in the saved run before continuing.</p>
    <section className="provider-connection"><div className="provider-heading"><h2>OpenRouter</h2><span>{session?.connected ? "Connected for this session" : "Not connected"}</span></div>
      <p>You pay OpenRouter directly for model usage. Connecting and listing models runs no inference.</p>
      {providers?.statusUnavailable ? <>
        <p role="status">Connection status could not be checked. Paid work is stopped; checking again will not create a key or run a model.</p>
        <button type="button" className="provider-primary" disabled={providers.busy} onClick={() => void providers.refresh?.()}>Retry connection status</button>
        {session?.connection_id && <button type="button" disabled={providers.busy} onClick={() => void providers.disconnect()}>Disconnect OpenRouter</button>}
      </> : !session?.connected ? <form action="/api/ai-providers" method="post" onSubmit={(event) => { event.preventDefault(); void providers?.connect(ceiling); }}>
        <label htmlFor={limitId}>Key credit limit</label><input id={limitId} name="ceiling" type="number" min="0.01" max="100" step="0.01" required value={ceiling} onChange={(event) => setCeiling(event.target.value)} />
        <small>OpenRouter will ask you to authorize a separate demo key, with a suggested one-hour expiry. A finite non-resetting limit is required.</small>
        <p className="provider-memory-note">By connecting, you allow our API server to hold this separate demo key in memory until the displayed expiry or explicit disconnect. Navigation, closing and reloading the page do not disconnect it. Each action still needs approval.</p>
        <button type="submit" className="provider-primary" disabled={!providers || providers.busy}>{providers?.busy ? "Connecting…" : "Connect OpenRouter"}</button>
      </form> : <>
        <dl><dt>Credit ceiling</dt><dd>{session.ceiling} OpenRouter credits</dd><dt>Connection ends by</dt><dd>{session.expires_at ? new Date(session.expires_at).toLocaleTimeString() : "—"}</dd></dl>
        <form action="/api/ai-providers" method="post" onSubmit={(event) => { event.preventDefault(); if (model) void providers?.select(model); }}>
          <label htmlFor={`${modelId}-search`}>Find a model</label><input id={`${modelId}-search`} name="search" type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search models or providers" />
          <label htmlFor={modelId}>Model for new runs</label><select id={modelId} name="model" required value={model} onChange={(event) => setModel(event.target.value)} disabled={providers?.busy}>
            <option value="">Choose a model</option>{!models.some((item) => item.id === model) && selected && <option value={selected.id}>{selected.name}</option>}
            {models.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.id}</option>)}
          </select>
          {!models.length && <p>No matching models. Try another search.</p>}
          <button type="submit" className="provider-primary" disabled={providers?.busy || !model || model === session.model}>{providers?.busy ? "Saving…" : "Use this model"}</button>
        </form>
        {session.model && <p role="status">Selected: {session.model}</p>}
        <button type="button" disabled={providers?.busy} onClick={() => void providers?.disconnect()}>Disconnect OpenRouter</button>
      </>}
    </section>
    <p className="provider-memory-note">Credentials stay in server memory, never in browser storage or app files. {session?.connected && session.retention !== "until_expiry" ? "This older connection keeps its original page-session policy: page unload or two minutes without a visible tab disconnects it. A new sign-in requires a new connection." : "The connection survives review pauses, page reloads and signing back in as the same user in this tenant. Its original expiry, selected model and remaining budget stay unchanged."} Signing out or switching tenant removes access from this view. Another user cannot restore your connection. An API restart requires a new connection. Disconnect or expiry stops new paid calls; requests already sent may finish. Saved paid responses remain available.</p>
    <p className="provider-memory-note">Disconnect forgets our copy. You can revoke the separate demo key in your <a href="https://openrouter.ai/settings/keys" target="_blank" rel="noopener noreferrer">OpenRouter key settings</a>. External provider invoices are outside the credit-only budget.</p>
    {providers?.error && <p role="alert">{providers.error}</p>}
  </dialog>;
}
