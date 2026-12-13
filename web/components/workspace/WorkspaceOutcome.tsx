import React, { useEffect, useRef } from "react";
import { fromConversation } from "../../lib/routes";
import Link from "next/link";
import type { AgentRun } from "../../lib/types";
import type { WorkspaceOutcome as Outcome } from "../../lib/workspaceOutcome";

export function WorkspaceOutcome({ run, outcome, sessionId }: { sessionId?: string; run: AgentRun; outcome?: Outcome | null }) {
  const ended = ["completed", "failed", "canceled", "cancelled"].includes(run.status ?? "");
  const target = useRef<HTMLElement>(null);
  const visible = Boolean(outcome || ended);
  useEffect(() => {
    if (!visible || window.location.hash !== "#workspace-outcome") return;
    target.current?.focus({ preventScroll: true });
    target.current?.scrollIntoView?.({ block: "start" });
  }, [sessionId, visible]);
  if (!visible) return null;
  const scoped = outcome?.contract === "workspace-outcome.v1" && outcome.scope.workflow_id === run.id && outcome.scope.tenant_id === run.client_id;
  const data = scoped && outcome.state === "current" ? outcome : null;
  const verified = run.status === "completed" && data?.completion?.verified === true;
  return <section ref={target} tabIndex={-1} id="workspace-outcome" className="workspace-outcome" aria-label="Run outcome">
    <p className="workspace-eyebrow">Saved outcome</p>
    <h2>{verified ? "Run completed" : ended && run.status !== "completed" ? "Run ended before verified completion" : "Completion not verified"}</h2>
    {!data ? <p role="status">{scoped && outcome.state === "stale" ? "The evidence changed while this summary was loading." : "The verified result summary is unavailable."} Refresh run progress to check again. Completed work will not be repeated.</p> : <>
      {verified ? <p>The required steps have verified completion evidence. Review what the comparison supports before choosing further work.</p> : <p>A final successful outcome is not verified. Saved findings remain available for review.</p>}
      {data.work && <p className="workspace-note">{data.work.executed} of {data.work.included} included steps executed{data.work.has_more ? " · the step list is partial" : ""}.</p>}
      <h3>What the comparison shows</h3>
      <p className="workspace-simulation">Internal simulation · These scores do not measure real purchases or sales.</p>
      {data.measurements?.length ? <ul className="workspace-outcome-measurements">{data.measurements.map((m) => <li key={m.action_id}>{m.text}</li>)}</ul> : <p>No verified control/candidate measurements are available in this summary.</p>}
      <p>{data.validation_jobs?.length ? `${data.validation_jobs.length} linked validation job(s): ${data.validation_jobs.map((j) => j.status).join(", ")}. A completed job alone does not establish independent confirmation.` : "No accepted validation job is linked in this summary."}</p>
      <details><summary>What remains uncertain</summary><ul>{data.limitations?.map((text) => <li key={text}>{text}</li>)}</ul>{data.warnings?.map((text) => <p key={text}>{text}</p>)}</details>
      <h3>Recorded cost</h3>
      {data.charges?.observed_charge != null ? <p>{data.charges.observed_charge} OpenRouter credits · {data.charges.included_reported_request_count} of {data.charges.total_request_count} recorded requests have reported charges.</p> : <p>Provider charges are unavailable. Unmeasured cost is unknown, not zero.</p>}
      {Boolean(data.charges?.included_unreported_request_count) && <p>{data.charges!.included_unreported_request_count} included requests have pending or unknown charges.</p>}
      {data.charges?.has_more && <p>This summary excludes additional request records.</p>}
      <p className="workspace-note">Coverage is limited to instrumented OpenRouter requests inside approved actions. Other calls and external provider invoices may be unmeasured. This is not a total cost or hard-cap guarantee.</p>
      <h3>Next decision</h3><p>{data.next_decision}</p>
      <p className="workspace-note">Further work needs a separately reviewed plan and approvals.</p>
      {data.links?.diagnostic && <Link className="workspace-outcome-primary" href={fromConversation(data.links.diagnostic, sessionId, true)}>Review buyer scenarios and diagnostic report</Link>}
      <p className="workspace-note">This report covers the whole experiment. Check its evidence labels and saved version. Exports include captured prompts and responses.</p>
      <details><summary>Evidence and saved records</summary>
        {data.as_of && <p>Summary as of {new Date(data.as_of).toLocaleString()}.</p>}
        {data.completion?.decision_id && <p className="workspace-digest">Completion decision: {data.completion.decision_id}</p>}
        {data.measurements?.map((m) => <p className="workspace-digest" key={m.action_id}>Action {m.action_id} · Metric {m.metric_id}</p>)}
        {data.links && <nav className="workspace-record-links"><Link href={fromConversation(data.links.run, sessionId, true)}>Inspect saved run</Link>{data.links.experiment && <Link href={fromConversation(data.links.experiment, sessionId, true)}>View experiment evidence</Link>}</nav>}
      </details>
    </>}
  </section>;
}
