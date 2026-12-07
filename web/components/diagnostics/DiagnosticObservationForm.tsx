"use client";

import React, { useEffect, useId, useRef, useState } from "react";
import { stageNames, type DiagnosticObservation, type DiagnosticReport } from "../../lib/diagnostics";
import { captureObservation, newCaptureDraft, nextCaptureTrial, type CaptureDraft, type CaptureRole } from "../../lib/diagnostic-capture";
import { DiagnosticCaptureDetails } from "./DiagnosticCaptureDetails";
import { DiagnosticCaptureFindings } from "./DiagnosticCaptureFindings";

type Props = { report: DiagnosticReport; busy: boolean; onSave: (value: DiagnosticObservation["observation"]) => Promise<boolean> };

export function DiagnosticObservationForm({ report, busy, onSave }: Props) {
  const id = useId();
  const protocol = report.protocol;
  const [step, setStep] = useState(1);
  const [expanded, setExpanded] = useState(false);
  const [scenarioId, setScenarioId] = useState(protocol.definition.scenarios[0].id);
  const [role, setRole] = useState<CaptureRole>("control");
  const [pairId, setPairId] = useState(() => nextCaptureTrial(report, scenarioId));
  const [draft, setDraft] = useState<CaptureDraft | null>(null);
  const [error, setError] = useState("");
  const headingRef = useRef<HTMLHeadingElement>(null);
  const errorRef = useRef<HTMLParagraphElement>(null);
  const saving = useRef(false);
  useEffect(() => { if (expanded) headingRef.current?.focus(); }, [step, expanded]);
  useEffect(() => { if (error) errorRef.current?.focus(); }, [error]);
  const selected = protocol.definition.scenarios.find((s) => s.id === (draft?.scenarioId ?? scenarioId))!;
  const effectiveRole = draft?.role ?? role;
  const effective = report.representations?.[effectiveRole];
  const variant = protocol.variants[protocol.definition[`${effectiveRole}_variant_id`]];
  function change(patch: Partial<CaptureDraft>) {
    setError(""); setDraft((current) => current ? { ...current, ...patch, confirmed: patch.confirmed ?? false } : current);
  }
  function chooseAgain() {
    setDraft(null); setError(""); setPairId(nextCaptureTrial(report, scenarioId)); setStep(1);
  }
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || saving.current) return;
    if (!event.currentTarget.reportValidity()) return;
    setError("");
    try {
      if (step === 1) {
        if (report.representation_changed) throw new Error("The product has changed. Freeze a new diagnostic version before capturing.");
        setDraft(newCaptureDraft(report, scenarioId, role, pairId.trim())); setStep(2); return;
      }
      if (!draft) return;
      if (step === 2) { setDraft({ ...draft, confirmed: false }); setStep(3); return; }
      const value = captureObservation(report, draft);
      saving.current = true;
      if (await onSave(value)) setStep(4);
    } catch (e) { setError(e instanceof Error ? e.message : "The capture could not be saved."); }
    finally { saving.current = false; }
  }
  function pairedCapture() {
    if (!draft) return;
    const other = draft.role === "control" ? "candidate" : "control";
    setRole(other); setScenarioId(draft.scenarioId); setPairId(draft.pairId);
    setDraft(newCaptureDraft(report, draft.scenarioId, other, draft.pairId, draft)); setError(""); setStep(2);
  }
  const otherRecorded = draft && report.groups.some((g) => g.comparisons.some((p) => p.scenario_id === draft.scenarioId && p.pair_id === draft.pairId && p[draft.role === "control" ? "candidate" : "control"]));
  const titles = ["Choose the comparison", "Retain the observed evidence", "Review and confirm findings", "Capture saved"];
  return <details onToggle={(event) => setExpanded(event.currentTarget.open)}><summary>Record a scenario observation</summary>
    <ol className="diagnostic-capture-steps" aria-label="Capture progress">{titles.slice(0, 3).map((title, index) => <li key={title} aria-current={step === index + 1 ? "step" : undefined}>{index + 1}. {title}</li>)}</ol>
    <h3 ref={headingRef} tabIndex={-1} id={`${id}-title`}>{titles[step - 1]}</h3>
    {error && <p ref={errorRef} tabIndex={-1} role="alert">{error}</p>}
    <p>Frozen version {protocol.version} · {protocol.definition.product_sku} · {protocol.definition.market}</p>
    {step < 4 && <p>Save or discard this draft before switching diagnostic versions or leaving the page.</p>}
    {step !== 1 && <p><strong>{selected.buyer_task}</strong><br />{effectiveRole === "control" ? "Current / control" : "Proposed / candidate"}: {variant.label} · Trial {draft?.pairId}</p>}
    {step === 4 ? <>
      <p role="status">The capture and operator review are saved. Evidence completeness and agent-run completion remain separate.</p>
      {!otherRecorded && <button type="button" disabled={busy} onClick={pairedCapture}>Capture the other representation</button>}
      {otherRecorded && <p>Both representations have a capture for this trial. Review their comparison in the diagnostic report.</p>}
      <button type="button" disabled={busy} onClick={chooseAgain}>Choose another comparison</button>
    </> : <form method="post" action="/api/diagnostics" aria-labelledby={`${id}-title`} onSubmit={submit} className="panel__form">
      <fieldset disabled={busy}><legend>Capture details</legend>
        {step === 1 ? <>
          <label htmlFor={`${id}-scenario`}>Buyer task</label><select className="field__input" id={`${id}-scenario`} name="scenario" value={scenarioId} onChange={(e) => { setScenarioId(e.target.value); setPairId(nextCaptureTrial(report, e.target.value)); }}>{protocol.definition.scenarios.map((s) => <option key={s.id} value={s.id}>{s.buyer_task}</option>)}</select>
          <label htmlFor={`${id}-role`}>Representation</label><select className="field__input" id={`${id}-role`} name="role" value={role} onChange={(e) => setRole(e.target.value as CaptureRole)}><option value="control">Current / control</option><option value="candidate">Proposed / candidate</option></select>
          <label htmlFor={`${id}-pair`}>Trial ID (required)</label><input className="field__input" id={`${id}-pair`} name="pairId" required maxLength={160} value={pairId} onChange={(e) => setPairId(e.target.value)} />
          <p>Use the same trial ID for its current/candidate pair. An exact retry preserves the original capture; changed evidence needs a new trial ID.</p>
          <details><summary>Inspect the frozen representation and criteria</summary>
            {!effective ? <p>Effective representation unavailable. Refresh the diagnostic.</p> : <><p>{effective.name}</p><p className="diagnostic-capture-text">{effective.description}</p><pre className="diagnostic-capture-text">{JSON.stringify(effective.metadata, null, 2)}</pre></>}
            <dl>{Object.entries(selected.criteria).map(([stage, criterion]) => <React.Fragment key={stage}><dt>{stageNames[stage as keyof typeof stageNames]}</dt><dd>{criterion}</dd></React.Fragment>)}</dl>
          </details>
          {report.representation_changed && <p>The current product differs from this frozen version. Freeze a new version before starting a capture.</p>}
          <button type="submit">Continue to capture</button>
        </> : draft && <>
          {step === 2 ? <DiagnosticCaptureDetails draft={draft} change={change} /> : <DiagnosticCaptureFindings protocol={protocol} draft={draft} change={change} />}
          {step === 3 && <button type="button" onClick={() => { change({ confirmed: false }); setStep(2); }}>Back to capture</button>}
          <button type="submit">{busy ? "Saving…" : step === 2 ? "Continue to review" : "Confirm and save capture"}</button>
          <button type="button" onClick={chooseAgain}>Discard draft and choose another comparison</button>
        </>}
      </fieldset>
    </form>}
  </details>;
}
