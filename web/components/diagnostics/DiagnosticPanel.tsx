"use client";

import "./diagnostics.css";
import React, { useEffect, useRef, useState } from "react";
import { diagnosticRequest, type DiagnosticDefinition, type DiagnosticObservation, type DiagnosticState } from "../../lib/diagnostics";
import { DiagnosticObservationForm } from "./DiagnosticObservationForm";
import { DiagnosticProtocolForm } from "./DiagnosticProtocolForm";
import { DiagnosticReportView } from "./DiagnosticReportView";
import { useDiagnosticFragment } from "./useDiagnosticFragment";

type Props = { clientId: string; experimentId: string };

export function DiagnosticPanel(props: Props) {
  return <ScopedDiagnosticPanel key={`${props.clientId}:${props.experimentId}`} {...props} />;
}

function ScopedDiagnosticPanel({ clientId, experimentId }: Props) {
  const [state, setState] = useState<DiagnosticState | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const errorRef = useRef<HTMLParagraphElement>(null);
  const panelRef = useRef<HTMLElement>(null);
  const mounted = useRef(true);
  const requestSerial = useRef(0);
  useEffect(() => {
    mounted.current = true;
    const controller = new AbortController();
    const ticket = ++requestSerial.current;
    void diagnosticRequest<DiagnosticState>(clientId, experimentId, { operation: "read" }, controller.signal)
      .then((value) => { if (!controller.signal.aborted && ticket === requestSerial.current) setState(value); })
      .catch((e) => { if (!controller.signal.aborted && ticket === requestSerial.current) setError(e.message); });
    return () => { mounted.current = false; controller.abort(); };
  }, [clientId, experimentId]);
  useEffect(() => { if (error) errorRef.current?.focus(); }, [error]);
  useDiagnosticFragment(panelRef, experimentId, Boolean(state) || Boolean(error));
  async function save(payload: Record<string, unknown>, message: string) {
    const ticket = ++requestSerial.current;
    setBusy(true); setError(""); setNotice("");
    try {
      const saved = await diagnosticRequest<{ protocol?: { id: string } }>(clientId, experimentId, payload);
      const protocolId = payload.operation === "freeze" ? saved.protocol?.id : payload.protocol_id;
      const fresh = await diagnosticRequest<DiagnosticState>(clientId, experimentId, { operation: "read", protocol_id: protocolId });
      if (mounted.current && ticket === requestSerial.current) { setState(fresh); setNotice(message); return true; }
    } catch (e) { if (mounted.current && ticket === requestSerial.current) setError(e instanceof Error ? e.message : "Diagnostic capture failed."); }
    finally { if (mounted.current && ticket === requestSerial.current) setBusy(false); }
    return false;
  }
  async function refresh(protocolId?: string) {
    const ticket = ++requestSerial.current;
    setBusy(true); setError("");
    try {
      const fresh = await diagnosticRequest<DiagnosticState>(clientId, experimentId, { operation: "read", protocol_id: protocolId ?? state?.report?.protocol.id });
      if (mounted.current && ticket === requestSerial.current) setState(fresh);
    } catch (e) { if (mounted.current && ticket === requestSerial.current) setError(e instanceof Error ? e.message : "Diagnostic refresh failed."); }
    finally { if (mounted.current && ticket === requestSerial.current) setBusy(false); }
  }
  function download() {
    if (!state?.text) return;
    const href = URL.createObjectURL(new Blob([state.text], { type: "text/plain;charset=utf-8" }));
    const link = document.createElement("a"); link.href = href; link.download = "product-diagnostic.txt"; link.click();
    setTimeout(() => URL.revokeObjectURL(href), 0);
  }
  return <section ref={panelRef} tabIndex={-1} id="product-diagnostic" className="panel__card diagnostic-panel" aria-label="Buyer scenario diagnostic">
    <div className="panel__header"><h2>Buyer scenario diagnostic</h2><button type="button" disabled={busy} onClick={() => void refresh()}>Refresh diagnostic</button></div>
    <p>Compare what a buyer can verify and do, using source-linked scenario assessments. Capture records are separate from workflow completion and automatic learning.</p>
    {error && <p ref={errorRef} tabIndex={-1} role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {!state && !error && <p role="status">Loading diagnostic…</p>}
    {state && <>
      {state.versions.length > 0 && <label>Diagnostic version <select aria-label="Diagnostic version" disabled={busy} value={state.report?.protocol.id ?? ""} onChange={(e) => void refresh(e.target.value)}>{state.versions.map((v) => <option key={v.id} value={v.id}>Version {v.version} · {v.phase} · {new Date(v.created_at).toLocaleString()}</option>)}</select></label>}
      {state.report ? <><DiagnosticReportView report={state.report} /><p>The text export includes full captured prompts, responses and notes.</p><button type="button" onClick={download}>Download diagnostic report</button>
        {state.can_record && <DiagnosticObservationForm key={state.report.protocol.id} report={state.report} busy={busy}
          onSave={(observation: DiagnosticObservation["observation"]) => save({ operation: "observe", protocol_id: state.report!.protocol.id, observation }, "Observation saved.")} />}
      </> : <p>No diagnostic is frozen for {state.setup.product_name} yet. Choose current and proposed variants, buyer tasks and source references below.</p>}
      {!state.can_record ? <p>Operator access is required to record diagnostic evidence.</p> : state.setup.variants.length < 2 ? <p>Create a control and a candidate representation in this experiment before freezing the diagnostic.</p>
        : <DiagnosticProtocolForm key={state.report?.protocol.id ?? "new"} state={state} busy={busy}
            onSave={(definition: DiagnosticDefinition) => void save({ operation: "freeze", definition }, "Diagnostic version frozen. Its sources and representations are retained.")} />}
    </>}
  </section>;
}
