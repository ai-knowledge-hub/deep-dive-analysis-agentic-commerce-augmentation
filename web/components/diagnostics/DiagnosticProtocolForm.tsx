"use client";

import React, { useId, useState } from "react";
import { scenarioCriteria, type DiagnosticDefinition, type DiagnosticState } from "../../lib/diagnostics";

type Props = { state: DiagnosticState; busy: boolean; onSave: (definition: DiagnosticDefinition) => void };
const utcInput = (value: string) => new Date(value).toISOString().slice(0, 16);

export function DiagnosticProtocolForm({ state, busy, onSave }: Props) {
  const id = useId();
  const existing = state.report?.protocol;
  const [phase, setPhase] = useState<"development" | "confirmation">("development");
  const [sourceCount, setSourceCount] = useState(Math.max(1, existing?.definition.sources.length ?? 0));
  const now = new Date().toISOString();
  const isControl = (v: DiagnosticState["setup"]["variants"][number]) => v.type === "baseline" || v.payload.role === "control";
  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (key: string) => String(form.get(key) ?? "").trim();
    const tasks = text("tasks").split("\n").map((v) => v.trim()).filter(Boolean);
    onSave({ product_sku: text("sku"), market: text("market"), control_variant_id: text("control"), candidate_variant_id: text("candidate"),
      phase, parent_protocol_id: phase === "confirmation" ? existing?.id ?? null : null,
      proposed_repair: text("repair"), evaluator_version: text("evaluator"),
      scenarios: tasks.map((task, i) => ({ id: `${phase}-scenario-${i + 1}`, version: "1", buyer_task: task, criteria: scenarioCriteria(task) })),
      sources: Array.from({ length: sourceCount }, (_, i) => ({ id: `reference-${i + 1}`, url: text(`url-${i}`),
        excerpt: text(`excerpt-${i}`), source_class: text(`class-${i}`), captured_at: new Date(`${text(`captured-${i}`)}Z`).toISOString(),
        valid_until: new Date(`${text(`until-${i}`)}Z`).toISOString() })),
    });
  }
  return <details><summary>{existing ? "Freeze a new diagnostic version" : "Define the buyer diagnostic"}</summary>
    <form method="post" action="/api/diagnostics" aria-labelledby={`${id}-title`} onSubmit={submit} className="panel__form">
      <h3 id={`${id}-title`}>Freeze the comparison criteria</h3>
      <p>Sources and representations are retained with this version. Enter only information you have captured; freezing does not fetch or verify a page.</p>
      <label htmlFor={`${id}-sku`}>Exact product SKU (required)</label><input className="field__input" id={`${id}-sku`} name="sku" required maxLength={160} defaultValue={existing?.definition.product_sku ?? state.setup.product_sku ?? ""} />
      <label htmlFor={`${id}-market`}>Market (required)</label><input className="field__input" id={`${id}-market`} name="market" required maxLength={160} defaultValue={existing?.definition.market ?? "GB"} />
      <label htmlFor={`${id}-control`}>Current representation (required)</label><select className="field__input" id={`${id}-control`} name="control" required defaultValue={existing?.definition.control_variant_id ?? ""}><option value="">Choose control</option>{state.setup.variants.filter(isControl).map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}</select>
      <label htmlFor={`${id}-candidate`}>Proposed representation (required)</label><select className="field__input" id={`${id}-candidate`} name="candidate" required defaultValue={existing?.definition.candidate_variant_id ?? ""}><option value="">Choose candidate</option>{state.setup.variants.filter((v) => !isControl(v)).map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}</select>
      <label htmlFor={`${id}-repair`}>What truthful information change are we testing? (required)</label><textarea className="field__input field__textarea" id={`${id}-repair`} name="repair" required maxLength={2000} defaultValue={existing?.definition.proposed_repair ?? ""} />
      {existing?.definition.phase === "development" && <><label htmlFor={`${id}-phase`}>Scenario set</label><select className="field__input" id={`${id}-phase`} value={phase} onChange={(e) => setPhase(e.target.value as typeof phase)}><option value="development">Development</option><option value="confirmation">Fresh confirmation scenarios</option></select></>}
      <p>Confirmation requires fresh tasks for the same representations. A separate scenario set alone does not establish independent evaluation.</p>
      <label htmlFor={`${id}-tasks`}>Buyer tasks — one per line, up to 20 (required)</label><textarea key={phase} className="field__input field__textarea" id={`${id}-tasks`} name="tasks" required maxLength={20000} rows={4} defaultValue={phase === "development" ? existing?.definition.scenarios.map((s) => s.buyer_task).join("\n") ?? "" : ""} />
      <p>Each task assesses access, factual representation, buyer constraints, offer verification and a supported next step.</p>
      <label htmlFor={`${id}-evaluator`}>Assessment rubric version (required)</label><input className="field__input" id={`${id}-evaluator`} name="evaluator" required maxLength={160} defaultValue={existing?.definition.evaluator_version ?? "human-review.v1"} />
      {Array.from({ length: sourceCount }, (_, i) => {
        const source = existing?.definition.sources[i];
        return <fieldset key={i}><legend>Reference {i + 1}</legend>
          <label htmlFor={`${id}-url-${i}`}>Source URL (required)</label><input className="field__input" id={`${id}-url-${i}`} name={`url-${i}`} type="url" required defaultValue={source?.url ?? ""} />
          <label htmlFor={`${id}-class-${i}`}>Source type</label><select className="field__input" id={`${id}-class-${i}`} name={`class-${i}`} defaultValue={source?.source_class ?? "operator_note"}><option value="manufacturer_claim">Manufacturer claim</option><option value="policy">Policy</option><option value="independent_report">Referenced independent report</option><option value="operator_note">Operator note</option></select>
          <label htmlFor={`${id}-excerpt-${i}`}>Relevant source excerpt or qualified note (required)</label><textarea className="field__input field__textarea" id={`${id}-excerpt-${i}`} name={`excerpt-${i}`} required maxLength={8000} defaultValue={source?.excerpt ?? ""} />
          <label htmlFor={`${id}-captured-${i}`}>Source captured at — UTC (required)</label><input className="field__input" type="datetime-local" id={`${id}-captured-${i}`} name={`captured-${i}`} required defaultValue={utcInput(source?.captured_at ?? now)} />
          <label htmlFor={`${id}-until-${i}`}>Recheck source by — UTC (required)</label><input className="field__input" type="datetime-local" id={`${id}-until-${i}`} name={`until-${i}`} required defaultValue={source ? utcInput(source.valid_until) : ""} />
        </fieldset>;
      })}
      <button type="button" disabled={busy || sourceCount >= 20} onClick={() => setSourceCount((n) => n + 1)}>Add reference</button>
      <button type="submit" disabled={busy}>{busy ? "Saving…" : "Freeze diagnostic"}</button>
    </form>
  </details>;
}
