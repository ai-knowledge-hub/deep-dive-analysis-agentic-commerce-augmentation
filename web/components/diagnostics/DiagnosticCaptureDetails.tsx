import React, { useId } from "react";
import type { CaptureDraft } from "../../lib/diagnostic-capture";

type Props = { draft: CaptureDraft; change: (patch: Partial<CaptureDraft>) => void };

export function DiagnosticCaptureDetails({ draft: d, change }: Props) {
  const id = useId();
  const field = (key: keyof CaptureDraft, label: string, maxLength: number, required = false, type = "text") => <React.Fragment key={key}>
    <label htmlFor={`${id}-${key}`}>{label}{required ? " (required)" : ""}</label>
    <input className="field__input" id={`${id}-${key}`} name={key} type={type} maxLength={maxLength} required={required}
      value={String(d[key])} onChange={(e) => change({ [key]: e.target.value })} />
  </React.Fragment>;
  return <>
    <fieldset><legend>Observation conditions</legend>
      <label htmlFor={`${id}-mode`}>Evidence mode</label><select className="field__input" id={`${id}-mode`} name="mode" value={d.mode} onChange={(e) => change({ mode: e.target.value, authored: false, metric: "" })}>
        <option value="manual_inspection">Manual inspection</option><option value="internal_simulation">Internal simulation</option>
        <option value="assistant_observation">Actual assistant observation, reported by operator</option><option value="merchant_outcome">Merchant outcome, reported by operator</option>
      </select>
      {d.mode === "internal_simulation" && <label><input type="checkbox" name="authored" checked={d.authored} onChange={(e) => change({ authored: e.target.checked })} /> Authored example without an assistant/model run</label>}
      <label htmlFor={`${id}-inputContext`}>How was the evidence supplied?</label><select className="field__input" id={`${id}-inputContext`} name="inputContext" value={d.inputContext} onChange={(e) => change({ inputContext: e.target.value as CaptureDraft["inputContext"] })}>
        <option value="unknown">Unknown / not established</option><option value="supplied_packet">Supplied text or evidence packet</option><option value="live_surface">Live surface interaction</option>
      </select>
      {field("surface", "Observed surface", 160, true)}
      {field("provider", "Provider, if used", 160)}{field("model", "Model/version, if known", 160)}
      <label htmlFor={`${id}-occurred`}>Observation time — UTC (required)</label><input className="field__input" id={`${id}-occurred`} name="occurredAt" type="datetime-local" step="0.001" required value={d.occurredAt} onChange={(e) => change({ occurredAt: e.target.value })} />
      <label htmlFor={`${id}-context`}>Supplied buyer context (required)</label><textarea className="field__input" id={`${id}-context`} name="buyerContext" required maxLength={2000} value={d.buyerContext} onChange={(e) => change({ buyerContext: e.target.value })} />
      <label htmlFor={`${id}-tools`}>Available tools and versions — one per line</label><textarea className="field__input" id={`${id}-tools`} name="tools" value={d.tools} maxLength={4800} onChange={(e) => change({ tools: e.target.value })} />
      {field("budget", "Agreed test budget", 160, true)}
    </fieldset>
    <fieldset><legend>Prompt, response and provenance</legend>
      <p>Retain what was actually supplied and returned. Pasted content is evidence to review.</p>
      <label><input type="checkbox" name="promptMissing" checked={d.promptMissing} onChange={(e) => change({ promptMissing: e.target.checked })} /> The actual prompt is unavailable</label>
      {d.promptMissing ? <><label htmlFor={`${id}-missing`}>Why is the prompt unavailable? (required)</label><textarea className="field__input" id={`${id}-missing`} name="promptUnavailableReason" required maxLength={2000} value={d.promptUnavailableReason} onChange={(e) => change({ promptUnavailableReason: e.target.value })} /></>
        : <><label htmlFor={`${id}-prompt`}>Actual prompt (required)</label><textarea className="field__input" id={`${id}-prompt`} name="prompt" rows={5} required maxLength={16000} value={d.prompt} onChange={(e) => change({ prompt: e.target.value })} /></>}
      {field("conversationUrl", "Conversation or capture URL, if available", 4000, false, "url")}
      <label htmlFor={`${id}-presentation`}>Presentation notes — cards, citations or other relevant UI differences</label><textarea className="field__input" id={`${id}-presentation`} name="presentationNote" maxLength={4000} value={d.presentationNote} onChange={(e) => change({ presentationNote: e.target.value })} />
      <label htmlFor={`${id}-attempt`}>Attempt outcome</label><select className="field__input" id={`${id}-attempt`} name="attempt" value={d.attempt} onChange={(e) => change({ attempt: e.target.value })}><option value="completed">Completed capture</option><option value="failed">Failed attempt</option><option value="unavailable">Surface unavailable</option></select>
      <label htmlFor={`${id}-response`}>Captured response or failure note{d.attempt === "completed" ? " (required)" : ""}</label><textarea className="field__input" id={`${id}-response`} name="response" rows={6} required={d.attempt === "completed"} maxLength={16000} value={d.response} onChange={(e) => change({ response: e.target.value })} />
    </fieldset>
    <details><summary>Optional metric and cost</summary>
      {d.mode === "internal_simulation" && field("metric", "Linked internal experiment metric ID", 160)}
      <label htmlFor={`${id}-cost`}>Cost — leave blank if unknown</label><input className="field__input" id={`${id}-cost`} name="cost" type="number" min="0" step="any" value={d.cost} onChange={(e) => change({ cost: e.target.value })} />
      <label htmlFor={`${id}-unit`}>Cost unit (operator supplied)</label><select className="field__input" id={`${id}-unit`} name="costUnit" value={d.costUnit} onChange={(e) => change({ costUnit: e.target.value })}><option value="USD">USD</option><option value="OpenRouter credits">OpenRouter credits</option></select>
    </details>
  </>;
}
