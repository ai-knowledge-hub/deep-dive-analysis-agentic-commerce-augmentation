-- Expiry ends one authorization, not the saved workflow or action identity.
BEGIN IMMEDIATE;
DROP INDEX IF EXISTS idx_approval_records_one_lineage_per_action;
CREATE UNIQUE INDEX IF NOT EXISTS idx_approval_records_one_live_per_action
 ON approval_records(tenant_id, workflow_id, action_id)
 WHERE current_status IN ('requested', 'approved');

CREATE TABLE IF NOT EXISTS approval_renewal_proposals (
 proposal_id TEXT PRIMARY KEY,
 tenant_id TEXT NOT NULL,
 workflow_id TEXT NOT NULL,
 action_id TEXT NOT NULL REFERENCES agent_actions(id) ON DELETE RESTRICT,
 principal_id TEXT NOT NULL REFERENCES principals(id) ON DELETE RESTRICT,
 proposal_digest TEXT NOT NULL CHECK(length(proposal_digest)=64),
 proposal_json TEXT NOT NULL CHECK(json_valid(proposal_json)),
 expires_at TEXT NOT NULL,
 FOREIGN KEY(tenant_id,workflow_id) REFERENCES agent_runs(client_id,id) ON DELETE RESTRICT
);
CREATE TABLE IF NOT EXISTS approval_renewal_receipts (
 proposal_id TEXT PRIMARY KEY REFERENCES approval_renewal_proposals(proposal_id) ON DELETE RESTRICT,
 receipt_digest TEXT NOT NULL CHECK(length(receipt_digest)=64),
 receipt_json TEXT NOT NULL CHECK(json_valid(receipt_json)),
 approval_command_id TEXT NOT NULL REFERENCES approval_commands(command_id) ON DELETE RESTRICT,
 event_id TEXT NOT NULL REFERENCES agent_events(id) ON DELETE RESTRICT
);
CREATE TRIGGER IF NOT EXISTS approval_renewal_proposal_no_update BEFORE UPDATE ON approval_renewal_proposals
 BEGIN SELECT RAISE(ABORT,'approval renewal proposals are immutable'); END;
CREATE TRIGGER IF NOT EXISTS approval_renewal_proposal_no_delete BEFORE DELETE ON approval_renewal_proposals
 BEGIN SELECT RAISE(ABORT,'approval renewal proposals are immutable'); END;
CREATE TRIGGER IF NOT EXISTS approval_renewal_receipt_no_update BEFORE UPDATE ON approval_renewal_receipts
 BEGIN SELECT RAISE(ABORT,'approval renewal receipts are immutable'); END;
CREATE TRIGGER IF NOT EXISTS approval_renewal_receipt_no_delete BEFORE DELETE ON approval_renewal_receipts
 BEGIN SELECT RAISE(ABORT,'approval renewal receipts are immutable'); END;
COMMIT;
