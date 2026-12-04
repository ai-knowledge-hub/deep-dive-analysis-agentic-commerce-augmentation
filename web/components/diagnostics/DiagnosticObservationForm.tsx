"use client";

import React, { useId, useState } from "react";
import { diagnosticStages, stageNames, type DiagnosticProtocol, type DiagnosticObservation } from "../../lib/diagnostics";

type Props = { protocol: DiagnosticProtocol; busy: boolean; onSave: (value: DiagnosticObservation["observation"]) => void };

export function DiagnosticObservationForm({ protocol, busy, onSave }: Props) {
  const id = useId();
  const [attempt, setAttempt] = useState("completed");
  const [mode, setMode] = useState("manual_inspection");
  const [scenario, setScenario] = useState(protocol.definition.scenarios[0].id);
  const now = useState(() => new Date().toISOString().slice(0, 23))[0];
  const selected = protocol.definition.scenarios.find((s) => s.id === scenario)!;
  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (key: string) => String(form.get(key) ?? "").trim();
    const findings = Object.fromEntries(diagnosticStages.map((stage) => [stage, attempt === "completed"
      ? { status: text(`status-${stage}`), reason: text(`reason-${stage}`), source_ids: form.getAll(`sources-${stage}`).map(String) }
      : { status: "unobserved", reason: `Attempt ${attempt}: ${text("response") || "No response available"}`.slice(0, 2000), source_ids: [] }])) as DiagnosticObservation["observation"]["findings"];
    onSave({ scenario_id: scenario, variant_id: text("variant"), pair_id: text("pair"), occurred_at: new Date(`${text("occurred")}Z`).toISOString(),
      conditions: { mode, capture: form.has("example") ? "authored_example" : "operator_capture", surface: text("surface"), provider: text("provider") || null,
        model: text("model") || null, buyer_context: text("context"), tools: text("tools").split("\n").map((v) => v.trim()).filter(Boolean), budget: text("budget") },
      attempt_status: attempt, response: text("response"), findings, material_unsupported_claims: text("claims").split("\n").map((v) => v.trim()).filter(Boolean),
      source_metric_id: text("metric") || null, cost_amount: text("cost") === "" ? null : Number(text("cost")), cost_unit: text("cost") === "" ? null : text("unit"),
    });
  }
  return <details><summary>Record a scenario observation</summary>
    <form key={scenario} method="post" action="/api/diagnostics" aria-labelledby={`${id}-title`} onSubmit={submit} className="panel__form">
      <h3 id={`${id}-title`}>Capture evidence for one trial</h3>
      <p>Each trial has one control and one candidate capture per scenario. Reuse its trial ID for an exact retry; use a new ID for a new attempt. These are recorded assessments, not independent attestations.</p>
      <label htmlFor={`${id}-scenario`}>Buyer task</label><select className="field__input" id={`${id}-scenario`} name="scenario" value={scenario} onChange={(e) => setScenario(e.target.value)}>{protocol.definition.scenarios.map((s) => <option key={s.id} value={s.id}>{s.buyer_task}</option>)}</select>
      <label htmlFor={`${id}-variant`}>Representation</label><select className="field__input" id={`${id}-variant`} name="variant"><option value={protocol.definition.control_variant_id}>Current / control</option><option value={protocol.definition.candidate_variant_id}>Proposed / candidate</option></select>
      <label htmlFor={`${id}-pair`}>Trial ID (required)</label><input className="field__input" id={`${id}-pair`} name="pair" defaultValue="trial-1" required maxLength={160} />
      <label htmlFor={`${id}-occurred`}>Observation time — UTC (required)</label><input className="field__input" id={`${id}-occurred`} name="occurred" type="datetime-local" step="0.001" required defaultValue={now} />
      <label htmlFor={`${id}-mode`}>Evidence mode</label><select className="field__input" id={`${id}-mode`} name="mode" value={mode} onChange={(e) => setMode(e.target.value)}><option value="manual_inspection">Manual inspection</option><option value="internal_simulation">Internal simulation</option><option value="assistant_observation">Actual assistant observation, reported by operator</option><option value="merchant_outcome">Merchant outcome, reported by operator</option></select>
      {mode === "internal_simulation" && <label><input type="checkbox" name="example" /> Authored example without an assistant/model run</label>}
      <label htmlFor={`${id}-surface`}>Observed surface (required)</label><input className="field__input" id={`${id}-surface`} name="surface" required maxLength={160} />
      <label htmlFor={`${id}-provider`}>Provider, if used</label><input className="field__input" id={`${id}-provider`} name="provider" maxLength={160} />
      <label htmlFor={`${id}-model`}>Model/version, if used</label><input className="field__input" id={`${id}-model`} name="model" maxLength={160} />
      <label htmlFor={`${id}-context`}>Supplied buyer context (required)</label><textarea className="field__input field__textarea" id={`${id}-context`} name="context" required maxLength={2000} defaultValue={`${protocol.definition.market}: ${selected.buyer_task}`} />
      <label htmlFor={`${id}-tools`}>Available tools and versions — one per line</label><textarea className="field__input field__textarea" id={`${id}-tools`} name="tools" />
      <label htmlFor={`${id}-budget`}>Agreed test budget (required)</label><input className="field__input" id={`${id}-budget`} name="budget" required maxLength={160} defaultValue="No paid calls" />
      <label htmlFor={`${id}-attempt`}>Attempt outcome</label><select className="field__input" id={`${id}-attempt`} value={attempt} onChange={(e) => setAttempt(e.target.value)}><option value="completed">Completed capture</option><option value="failed">Failed attempt</option><option value="unavailable">Surface unavailable</option></select>
      <label htmlFor={`${id}-response`}>Captured response or failure note{attempt === "completed" ? " (required)" : ""}</label><textarea className="field__input field__textarea" id={`${id}-response`} name="response" required={attempt === "completed"} maxLength={16000} rows={4} />
      {attempt === "completed" && diagnosticStages.map((stage) => <fieldset key={stage}><legend>{stageNames[stage]}</legend><p>{selected.criteria[stage]}</p>
        <label htmlFor={`${id}-${stage}`}>Finding</label><select className="field__input" id={`${id}-${stage}`} name={`status-${stage}`} defaultValue="unknown"><option value="unknown">Unknown — insufficient evidence</option><option value="unobserved">Unobserved — not evaluated</option><option value="supported">Supported by cited evidence</option><option value="contradicted">Contradicted by cited evidence</option></select>
        <label htmlFor={`${id}-reason-${stage}`}>Reason (required)</label><textarea className="field__input field__textarea" id={`${id}-reason-${stage}`} name={`reason-${stage}`} required maxLength={2000} />
        <p>Cited references — required for supported or contradicted findings</p>{protocol.definition.sources.map((s, i) => <label key={s.id}><input type="checkbox" name={`sources-${stage}`} value={s.id} /> Reference {i + 1}: {s.url}</label>)}
      </fieldset>)}
      <label htmlFor={`${id}-claims`}>Material unsupported claims in the response — one per line, leave blank if none</label><textarea className="field__input field__textarea" id={`${id}-claims`} name="claims" />
      <details><summary>Optional provenance and cost</summary>
        <label htmlFor={`${id}-metric`}>Linked experiment metric ID (internal simulation only)</label><input className="field__input" id={`${id}-metric`} name="metric" maxLength={160} />
        <label htmlFor={`${id}-cost`}>Cost — leave blank if unknown</label><input className="field__input" id={`${id}-cost`} name="cost" type="number" min="0" step="any" />
        <label htmlFor={`${id}-unit`}>Cost unit (operator supplied)</label><select className="field__input" id={`${id}-unit`} name="unit"><option value="USD">USD</option><option value="OpenRouter credits">OpenRouter credits</option></select>
      </details>
      <button type="submit" disabled={busy}>{busy ? "Saving…" : "Record observation"}</button>
    </form>
  </details>;
}
