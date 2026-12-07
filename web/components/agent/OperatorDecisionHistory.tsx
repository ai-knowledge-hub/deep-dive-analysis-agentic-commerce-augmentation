import React from "react";
import type { OperatorCommandRecord } from "../../lib/operatorConversationTypes";
import { commandLabels } from "./OperatorCommandDecision";

function decisionStatus(record: OperatorCommandRecord) {
  if (record.receipt) {
    const at = Date.parse(record.receipt.completed_at);
    return `${record.receipt.outcome}${Number.isFinite(at) ? ` · ${new Date(at).toLocaleString()}` : ""}`;
  }
  return Date.parse(record.proposal.expires_at) <= Date.now() ? "expired" : "awaiting confirmation";
}

export function OperatorDecisionHistory({ records, totalCount, hasMore, loading, error, onLoadOlder, workspace, children }: {
  records: OperatorCommandRecord[]; totalCount: number; hasMore: boolean; loading: boolean;
  error: string | null; onLoadOlder: () => void; workspace: boolean; children?: React.ReactNode;
}) {
  return <section className="operator-chat__artifacts" aria-label="Durable operator commands">
    <div className="control-section__header"><strong>{workspace ? "Your decisions" : "Operator commands"}</strong>
      <span className="control-chip">{records.length}{totalCount > records.length ? ` of ${totalCount}` : ""}</span></div>
    {error && <p className="panel__notice panel__notice--warning">Durable operator command history could not be loaded: {error}</p>}
    {hasMore && <div className="panel__notice panel__notice--warning">Showing the newest {records.length} of {totalCount} durable commands. Older proposal and receipt evidence is available.
      <div className="panel__actions"><button type="button" className="button button--ghost button--sm" disabled={loading} onClick={onLoadOlder}>{loading ? "Loading…" : "Load older commands"}</button></div></div>}
    {children}
    {records.length > 0 && <details className="panel__details"><summary className="panel__details-summary">Durable command history ({records.length})</summary>
      <ul className="operator-chat__fact-list">{records.map((record) => <li key={record.proposal.proposal_id}>
        <span>{commandLabels[record.proposal.command_type]} proposal {record.proposal.proposal_id} · {decisionStatus(record)}</span>
        <small>Proposal digest {record.proposal.proposal_digest} · receipt {record.receipt?.receipt_id ?? "not issued"}</small>
      </li>)}</ul>
    </details>}
  </section>;
}
