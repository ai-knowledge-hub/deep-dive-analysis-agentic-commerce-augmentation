import React, { useId } from "react";
import { diagnosticStages, stageNames, type DiagnosticProtocol } from "../../lib/diagnostics";
import type { CaptureDraft } from "../../lib/diagnostic-capture";

type Props = { protocol: DiagnosticProtocol; draft: CaptureDraft; change: (patch: Partial<CaptureDraft>) => void };

export function DiagnosticCaptureFindings({ protocol, draft, change }: Props) {
  const id = useId();
  const scenario = protocol.definition.scenarios.find((s) => s.id === draft.scenarioId)!;
  return <>
    <details><summary>Review the actual prompt and response</summary><p className="diagnostic-capture-text">{draft.promptMissing ? `Prompt unavailable: ${draft.promptUnavailableReason}` : draft.prompt}</p><p className="diagnostic-capture-text">{draft.response || "No response available."}</p>{draft.presentationNote && <p className="diagnostic-capture-text">Presentation note: {draft.presentationNote}</p>}</details>
    <p>Unassessed stages start as unobserved. A response alone does not establish a verified offer or completed next step.</p>
    {draft.attempt !== "completed" ? <p>Attempt {draft.attempt}: all five findings will be retained as unobserved with the failure note.</p> : diagnosticStages.map((stage) => {
      const f = draft.findings[stage];
      const update = (patch: Partial<typeof f>) => change({ findings: { ...draft.findings, [stage]: { ...f, ...patch } } });
      return <fieldset key={stage}><legend>{stageNames[stage]}</legend><p>{scenario.criteria[stage]}</p>
        <label htmlFor={`${id}-${stage}`}>Finding</label><select className="field__input" id={`${id}-${stage}`} name={`status-${stage}`} value={f.status} onChange={(e) => update({ status: e.target.value as typeof f.status, reason: e.target.value === "unobserved" ? "Not evaluated in this capture." : "", source_ids: [] })}>
          <option value="unobserved">Unobserved — not evaluated</option><option value="unknown">Unknown — insufficient evidence</option><option value="supported">Supported by cited evidence</option><option value="contradicted">Contradicted by cited evidence</option>
        </select>
        <label htmlFor={`${id}-reason-${stage}`}>Reason (required)</label><textarea className="field__input" id={`${id}-reason-${stage}`} name={`reason-${stage}`} required maxLength={2000} value={f.reason} onChange={(e) => update({ reason: e.target.value })} />
        <p>Cited references — required for supported or contradicted findings</p>{protocol.definition.sources.map((source, i) => <label key={source.id}><input type="checkbox" name={`sources-${stage}`} value={source.id} checked={f.source_ids.includes(source.id)} onChange={(e) => update({ source_ids: e.target.checked ? [...f.source_ids, source.id] : f.source_ids.filter((s) => s !== source.id) })} /> Reference {i + 1}: {source.url}</label>)}
      </fieldset>;
    })}
    <label htmlFor={`${id}-claims`}>Material unsupported claims — one per line, leave blank if none</label><textarea className="field__input" id={`${id}-claims`} name="claims" maxLength={20000} value={draft.claims} onChange={(e) => change({ claims: e.target.value })} />
    <label><input type="checkbox" name="confirmed" required checked={draft.confirmed} onChange={(e) => change({ confirmed: e.target.checked })} /> I reviewed these recorded findings. Unassessed stages remain unobserved.</label>
    <p>This records the operator review; it does not independently attest the capture or approve an agent action.</p>
  </>;
}
