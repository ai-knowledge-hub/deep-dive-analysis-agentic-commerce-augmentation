import React from "react";
import { diagnosticStages, stageNames, type DiagnosticReport } from "../../lib/diagnostics";

export function DiagnosticReportView({ report }: { report: DiagnosticReport }) {
  const p = report.protocol;
  return <div>
    <h3>{p.definition.product_sku} · {p.definition.market}</h3>
    <p>Frozen version {p.version} · {p.definition.phase} scenarios · assessed as of {new Date(report.as_of).toLocaleString()}</p>
    <p><strong>Proposed information repair:</strong> {p.definition.proposed_repair}</p>
    <details><summary>Frozen current and proposed representations</summary><p>Effective experiment inputs; offer values are not independently verified.</p>{(["control", "candidate"] as const).map((role) => {
      const variant = p.variants[p.definition[`${role}_variant_id`]];
      const effective = report.representations?.[role];
      return <section key={role}><h4>{role === "control" ? "Current / control" : "Proposed / candidate"}: {variant.label}</h4>
        {!effective ? <p>Effective representation unavailable. Refresh the diagnostic after updating the service.</p> : <>
          <p>{effective.name}</p><p style={{ whiteSpace: "pre-wrap" }}>{effective.description}</p>
          <dl>{Object.entries({ Price: effective.price, Currency: effective.metadata.currency, "Offer URL": effective.url, Source: effective.source }).map(([label, value]) => <React.Fragment key={label}><dt>{label}</dt><dd style={{ overflowWrap: "anywhere" }}>{value == null ? "Not provided" : JSON.stringify(value)}</dd></React.Fragment>)}</dl>
          <p>Effective metadata</p><pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{JSON.stringify(effective.metadata, null, 2)}</pre>
        </>}
        {Boolean(variant.payload.copy) && typeof variant.payload.copy === "string" && <p style={{ whiteSpace: "pre-wrap" }}>Additional variant copy (not used by experiment runner): {variant.payload.copy}</p>}
      </section>;
    })}</details>
    <p>{report.assessment_authority}</p><p>{report.limitation}</p>
    <p>Independent confirmation: unverified. A fresh scenario set or different recorded reviewer alone does not establish independence.</p>
    {report.representation_changed && <p role="status">The current representations have changed. Freeze a new version before retesting; the findings below describe the saved versions.</p>}
    <details><summary>Frozen buyer tasks and criteria ({p.definition.scenarios.length})</summary>{p.definition.scenarios.map((s) => <section key={s.id}><h4>{s.buyer_task}</h4><dl>{diagnosticStages.map((stage) => <React.Fragment key={stage}><dt>{stageNames[stage]}</dt><dd>{s.criteria[stage]}</dd></React.Fragment>)}</dl></section>)}</details>
    {report.groups.length === 0 && <p>No observations recorded. All {p.definition.scenarios.length} scenarios remain unobserved.</p>}
    {report.groups.map((g, i) => <section key={i} aria-label={g.label}>
      <h3>{g.label}</h3>
      <p>{g.surface}{g.provider ? ` · ${g.provider}` : ""}{g.model ? ` · ${g.model}` : ""}</p>
      <p><strong>Next decision:</strong> {g.decision.replaceAll("_", " ")}</p>
      <p>Complete scenarios: {g.complete_scenarios}/{g.expected_scenarios} · attempts: {g.attempt_count} · paired trials: {g.paired_trial_count}</p>
      <p>Reported improved scenarios: {g.reported_improved_scenarios} · regressions: {g.reported_regressed_scenarios}. These counts describe the recorded assessments.</p>
      {g.candidate_flagged && <p>Candidate has a recorded material unsupported claim. Revise it before relying on aggregate results.</p>}
      {g.comparisons.map((pair) => <details key={`${pair.scenario_id}:${pair.pair_id}`} open>
        <summary>{p.definition.scenarios.find((s) => s.id === pair.scenario_id)?.buyer_task} · Trial {pair.pair_id}</summary>
        {pair.issues.length > 0 && <p>Evidence gaps: {pair.issues.map((issue) => issue.replaceAll("_", " ")).join("; ")}.</p>}
        {(["control", "candidate"] as const).map((side) => {
          const row = pair[side];
          const provenance = row?.observation.provenance;
          return <section key={side} aria-label={`${side} findings`}><h4>{side === "control" ? "Current / control" : "Proposed / candidate"}</h4>
            {!row ? <p>Unobserved — no recorded attempt.</p> : <>
              <p>Attempt: {row.observation.attempt_status}. Cost: {row.observation.cost_amount === null ? "unknown" : `${row.observation.cost_amount} ${row.observation.cost_unit} (operator supplied)`}.</p>
              <dl>{diagnosticStages.map((stage) => {
                const finding = row.observation.findings[stage];
                return <React.Fragment key={stage}><dt>{stageNames[stage]} — {finding.status}</dt><dd>{finding.reason}{finding.source_ids.length > 0 && <span> · References: {finding.source_ids.map((ref) => p.definition.sources.findIndex((s) => s.id === ref) + 1).join(", ")}</span>}</dd></React.Fragment>;
              })}</dl>
              <details><summary>Captured response and provenance</summary>
                <p className="diagnostic-capture-text">{row.observation.response || "No response available."}</p>
                <p style={{ overflowWrap: "anywhere" }}>Capture {row.id} · Recorded by {row.actor_id} · Observed {row.observation.occurred_at} · Saved {row.created_at}</p>
                <p>Input context: {row.observation.conditions.input_context?.replaceAll("_", " ") ?? "not recorded"}. Context: {row.observation.conditions.buyer_context}. Tools: {row.observation.conditions.tools.join(", ") || "none recorded"}. Budget: {row.observation.conditions.budget}.</p>
                {provenance ? <>
                  <p>{provenance.findings_confirmed === true ? "Operator-recorded review confirmation; not independent attestation." : "Review confirmation not recorded."}</p>
                  <p className="diagnostic-capture-text">{provenance.prompt === null ? `Prompt unavailable: ${provenance.prompt_unavailable_reason}` : `Actual prompt: ${provenance.prompt}`}</p>
                  <p className="diagnostic-capture-text">Conversation reference: {provenance.conversation_url ?? "not recorded"}</p>
                  <p className="diagnostic-capture-text">Presentation note: {provenance.presentation_note ?? "not recorded"}</p>
                </> : <p>Prompt provenance and review confirmation not recorded for this legacy capture.</p>}
                {row.observation.source_metric_id && <p>Linked internal metric: {row.observation.source_metric_id}</p>}
              </details>
            </>}
          </section>;
        })}
      </details>)}
      {p.definition.scenarios.filter((s) => !g.comparisons.some((c) => c.scenario_id === s.id)).map((s) => <p key={s.id}>Unobserved buyer task: {s.buyer_task}</p>)}
    </section>)}
    <details><summary>Frozen source references</summary>{p.definition.sources.map((source, i) => <section key={source.id}><h4>Reference {i + 1} · {source.source_class.replaceAll("_", " ")}</h4><a href={source.url} target="_blank" rel="noopener noreferrer">{source.url}</a><p style={{ whiteSpace: "pre-wrap" }}>{source.excerpt}</p><p>Captured {source.captured_at} · recheck by {source.valid_until}.</p></section>)}</details>
  </div>;
}
