-- Access renewal is independent of checkpoint/effect and action approval.
-- Previous tables, rows and hashes remain readable by older releases; old
-- request writers cannot use a newly renewed connection without its grant.
CREATE TABLE provider_connection_grants (
 grant_id TEXT PRIMARY KEY REFERENCES provider_recovery_proposals(proposal_id),
 tenant_id TEXT NOT NULL REFERENCES clients(id),
 workflow_id TEXT NOT NULL REFERENCES agent_runs(id),
 credential_fingerprint TEXT NOT NULL CHECK(length(credential_fingerprint)=64),
 expires_at TEXT NOT NULL,
 grant_json TEXT NOT NULL CHECK(json_valid(grant_json)),
 grant_hash TEXT NOT NULL CHECK(length(grant_hash)=64)
);
CREATE INDEX provider_connection_workflow ON provider_connection_grants(workflow_id);
CREATE INDEX provider_connection_key ON provider_connection_grants(credential_fingerprint);
ALTER TABLE provider_usage_requests ADD COLUMN connection_grant_id TEXT REFERENCES provider_connection_grants(grant_id);
-- A proposal's ordinal can order accepted grants because each confirmation
-- pins its previous accepted grant; a competing/stale proposal cannot commit.
CREATE VIEW provider_access_grants AS
 SELECT g.*, p.rowid AS decision_order FROM provider_recovery_grants g
 JOIN provider_recovery_proposals p ON p.proposal_id=g.grant_id
 UNION ALL
 SELECT g.grant_id,g.tenant_id,g.workflow_id,NULL,NULL,g.credential_fingerprint,
        g.expires_at,g.grant_json,g.grant_hash,p.rowid
 FROM provider_connection_grants g JOIN provider_recovery_proposals p ON p.proposal_id=g.grant_id;
CREATE TRIGGER provider_connection_grant_integrity BEFORE INSERT ON provider_connection_grants
WHEN workflow_sha256(NEW.grant_json) IS NOT NEW.grant_hash
 OR json_extract(NEW.grant_json,'$.contract') IS NOT 'provider-connection-grant.v1'
 OR json_extract(NEW.grant_json,'$.grant_id') IS NOT NEW.grant_id
 OR json_extract(NEW.grant_json,'$.tenant_id') IS NOT NEW.tenant_id
 OR json_extract(NEW.grant_json,'$.workflow_id') IS NOT NEW.workflow_id
 OR json_extract(NEW.grant_json,'$.credential_fingerprint') IS NOT NEW.credential_fingerprint
 OR json_extract(NEW.grant_json,'$.expires_at') IS NOT NEW.expires_at
 OR json_extract(NEW.grant_json,'$.execution_id') IS NOT NULL
 OR json_extract(NEW.grant_json,'$.wait_id') IS NOT NULL
 OR EXISTS(SELECT 1 FROM provider_budget_outcomes WHERE workflow_id=NEW.workflow_id)
 OR NOT EXISTS(
  SELECT 1 FROM provider_recovery_proposals p
  JOIN agent_runs r ON r.id=p.workflow_id AND r.client_id=p.tenant_id
  JOIN provider_budget_declarations d ON d.workflow_id=r.id AND d.tenant_id=r.client_id
  JOIN agent_actions a ON a.agent_run_id=r.id AND a.id=json_extract(p.proposal_json,'$.action_id')
  WHERE p.proposal_id=NEW.grant_id AND p.tenant_id=NEW.tenant_id AND p.workflow_id=NEW.workflow_id
   AND json_extract(p.proposal_json,'$.contract')='provider-connection-proposal.v1'
   AND r.status IN ('planned','running','paused') AND r.run_mode='auto_execute_safe'
   -- A settled receipt can outlive its worker's expired lease after a crash.
   -- Unknown/invalid expiry and all active leases remain blocked. The action
   -- and effect predicates below must independently establish quiescence.
   AND (r.lock_token IS NULL OR (length(r.lock_expires_at)>=19 AND julianday(r.lock_expires_at)<=julianday('now')))
   AND a.status IN ('proposed','approved')
   AND a.id=(SELECT id FROM agent_actions WHERE agent_run_id=r.id AND status IN ('proposed','approved') ORDER BY sequence LIMIT 1)
   AND NOT EXISTS(SELECT 1 FROM agent_actions WHERE agent_run_id=r.id AND status NOT IN ('proposed','approved','executed','rejected'))
   AND NOT EXISTS(SELECT 1 FROM approval_effect_executions WHERE workflow_id=r.id AND status IN ('started','uncertain'))
   AND json_extract(NEW.grant_json,'$.binding')=json_extract(p.proposal_json,'$.binding')
   AND json_extract(NEW.grant_json,'$.funding')=json_extract(p.proposal_json,'$.funding')
   AND json_extract(NEW.grant_json,'$.source_digest')=json_extract(p.proposal_json,'$.source_digest')
   AND json_extract(NEW.grant_json,'$.action_id')=a.id
   AND json_extract(NEW.grant_json,'$.principal_id')=r.principal_id
   AND json_extract(p.proposal_json,'$.principal_id')=r.principal_id
   AND json_extract(NEW.grant_json,'$.binding.credential_fingerprint')=NEW.credential_fingerprint
   AND json_extract(NEW.grant_json,'$.binding.model')=json_extract(r.objective_json,'$.provider_connection.model')
   AND json_extract(NEW.grant_json,'$.binding.provider')=json_extract(r.objective_json,'$.provider_connection.provider')
   AND json_extract(p.proposal_json,'$.funding.previous_grant_id') IS
     (SELECT grant_id FROM provider_access_grants WHERE workflow_id=r.id ORDER BY decision_order DESC LIMIT 1)
   AND EXISTS(SELECT 1 FROM principals WHERE id=r.principal_id AND status='active')
   AND EXISTS(SELECT 1 FROM client_users WHERE client_id=r.client_id AND 'human:' || user_id=r.principal_id AND lower(trim(role)) IN ('owner','admin','operator'))
   AND julianday(json_extract(p.proposal_json,'$.expires_at'))>julianday('now')
   AND julianday(NEW.expires_at)>julianday('now')
 )
BEGIN SELECT RAISE(ABORT,'provider reconnection requires an exact quiescent human decision'); END;
CREATE TRIGGER provider_connection_grants_no_update BEFORE UPDATE ON provider_connection_grants
BEGIN SELECT RAISE(ABORT,'provider connection evidence is immutable'); END;
CREATE TRIGGER provider_connection_grants_no_delete BEFORE DELETE ON provider_connection_grants
BEGIN SELECT RAISE(ABORT,'provider connection evidence is immutable'); END;
CREATE TRIGGER provider_connection_key_reservation BEFORE INSERT ON provider_connection_grants
WHEN EXISTS(SELECT 1 FROM provider_budget_declarations WHERE credential_fingerprint=NEW.credential_fingerprint AND (workflow_id!=NEW.workflow_id OR tenant_id!=NEW.tenant_id))
 OR EXISTS(SELECT 1 FROM provider_access_grants WHERE credential_fingerprint=NEW.credential_fingerprint AND (workflow_id!=NEW.workflow_id OR tenant_id!=NEW.tenant_id))
 OR EXISTS(SELECT 1 FROM provider_usage_requests WHERE credential_fingerprint=NEW.credential_fingerprint AND (workflow_id!=NEW.workflow_id OR tenant_id!=NEW.tenant_id))
BEGIN SELECT RAISE(ABORT,'provider connection key is reserved for another scope'); END;

-- All admission paths share the latest accepted access decision.
DROP TRIGGER provider_recovery_grant_integrity;
CREATE TRIGGER provider_recovery_grant_integrity BEFORE INSERT ON provider_recovery_grants
WHEN workflow_sha256(NEW.grant_json) IS NOT NEW.grant_hash
 OR json_extract(NEW.grant_json,'$.grant_id') IS NOT NEW.grant_id
 OR json_extract(NEW.grant_json,'$.credential_fingerprint') IS NOT NEW.credential_fingerprint
 OR json_extract(NEW.grant_json,'$.expires_at') IS NOT NEW.expires_at
 OR json_extract(NEW.grant_json,'$.tenant_id') IS NOT NEW.tenant_id
 OR json_extract(NEW.grant_json,'$.workflow_id') IS NOT NEW.workflow_id
 OR json_extract(NEW.grant_json,'$.execution_id') IS NOT NEW.execution_id
 OR json_extract(NEW.grant_json,'$.wait_id') IS NOT NEW.wait_id
 OR EXISTS(SELECT 1 FROM provider_budget_outcomes WHERE workflow_id=NEW.workflow_id)
 OR NOT EXISTS(
  SELECT 1 FROM provider_recovery_proposals p
  JOIN agent_runs r ON r.id=p.workflow_id AND r.client_id=p.tenant_id
  JOIN approval_effect_executions e ON e.workflow_id=r.id AND e.tenant_id=r.client_id
  JOIN agent_actions a ON a.id=e.action_id AND a.agent_run_id=r.id
  JOIN approval_records approval ON approval.approval_id=e.approval_id
  JOIN provider_checkpoint_waits w ON w.execution_id=e.execution_id
  WHERE p.proposal_id=NEW.grant_id AND p.tenant_id=NEW.tenant_id AND p.workflow_id=NEW.workflow_id
   AND r.status='paused' AND r.lock_token IS NULL AND a.status='executing' AND e.status='started'
   AND approval.current_status='approved' AND e.execution_id=NEW.execution_id AND w.wait_id=NEW.wait_id
   AND json_extract(p.proposal_json,'$.checkpoint.checkpoint_digest')=w.checkpoint_digest
   AND json_extract(p.proposal_json,'$.binding.credential_fingerprint')=NEW.credential_fingerprint
   AND json_extract(NEW.grant_json,'$.binding')=json_extract(p.proposal_json,'$.binding')
   AND json_extract(NEW.grant_json,'$.checkpoint')=json_extract(p.proposal_json,'$.checkpoint')
   AND json_extract(NEW.grant_json,'$.funding')=json_extract(p.proposal_json,'$.funding')
   AND json_extract(NEW.grant_json,'$.principal_id')=r.principal_id
   AND json_extract(p.proposal_json,'$.principal_id')=r.principal_id
   AND json_extract(NEW.grant_json,'$.action_id')=a.id
   AND json_extract(NEW.grant_json,'$.approval_envelope_digest')=e.approval_envelope_digest
   AND json_extract(p.proposal_json,'$.event_head')=(SELECT id FROM agent_events WHERE agent_run_id=r.id ORDER BY rowid DESC LIMIT 1)
   AND json_extract(p.proposal_json,'$.funding.previous_grant_id') IS (SELECT grant_id FROM provider_access_grants WHERE workflow_id=r.id ORDER BY decision_order DESC LIMIT 1)
   AND EXISTS(SELECT 1 FROM principals WHERE id=r.principal_id AND status='active')
   AND EXISTS(SELECT 1 FROM client_users WHERE client_id=r.client_id AND 'human:' || user_id=r.principal_id AND lower(trim(role)) IN ('owner','admin','operator'))
   AND json_extract(NEW.grant_json,'$.authorization_snapshot_digest')=e.authorization_snapshot_digest
   AND json_extract(NEW.grant_json,'$.authorization_source_digest')=e.authorization_source_digest
   AND julianday(json_extract(p.proposal_json,'$.expires_at'))>julianday('now')
   AND julianday(NEW.expires_at)>julianday('now')
   AND NOT EXISTS(SELECT 1 FROM provider_checkpoint_resumes WHERE wait_id=w.wait_id)
   AND NOT EXISTS(SELECT 1 FROM agent_actions WHERE agent_run_id=r.id AND status='executing' AND id!=a.id)
   AND NOT EXISTS(SELECT 1 FROM approval_effect_executions WHERE workflow_id=r.id AND status IN ('started','uncertain') AND execution_id!=e.execution_id)
 )
BEGIN SELECT RAISE(ABORT,'provider recovery requires an exact quiescent human decision'); END;

DROP TRIGGER provider_recovery_key_reservation;
CREATE TRIGGER provider_recovery_key_reservation BEFORE INSERT ON provider_recovery_grants
WHEN EXISTS(SELECT 1 FROM provider_budget_declarations WHERE credential_fingerprint=NEW.credential_fingerprint AND (workflow_id!=NEW.workflow_id OR tenant_id!=NEW.tenant_id))
 OR EXISTS(SELECT 1 FROM provider_access_grants WHERE credential_fingerprint=NEW.credential_fingerprint AND (workflow_id!=NEW.workflow_id OR tenant_id!=NEW.tenant_id))
 OR EXISTS(SELECT 1 FROM provider_usage_requests WHERE credential_fingerprint=NEW.credential_fingerprint AND (workflow_id!=NEW.workflow_id OR tenant_id!=NEW.tenant_id))
BEGIN SELECT RAISE(ABORT,'provider recovery key is reserved for another scope'); END;

DROP TRIGGER provider_recovery_new_declaration;
CREATE TRIGGER provider_recovery_new_declaration BEFORE INSERT ON provider_budget_declarations
WHEN EXISTS(SELECT 1 FROM provider_access_grants WHERE credential_fingerprint=NEW.credential_fingerprint)
BEGIN SELECT RAISE(ABORT,'provider credential is reserved for recovery'); END;

DROP TRIGGER provider_budget_check_insert;
CREATE TRIGGER provider_budget_check_insert BEFORE INSERT ON provider_budget_checks
WHEN workflow_sha256(NEW.snapshot_json) IS NOT NEW.snapshot_hash
 OR EXISTS(SELECT 1 FROM provider_budget_checks WHERE observation_id=NEW.observation_id OR call_id=NEW.call_id)
 OR NOT EXISTS(
  SELECT 1 FROM provider_budget_declarations d WHERE d.tenant_id=NEW.tenant_id AND d.workflow_id=NEW.workflow_id
   AND ((d.credential_fingerprint=NEW.credential_fingerprint AND NOT EXISTS(SELECT 1 FROM provider_access_grants WHERE workflow_id=d.workflow_id))
    OR EXISTS(SELECT 1 FROM provider_access_grants g WHERE g.decision_order=(SELECT max(decision_order) FROM provider_access_grants WHERE workflow_id=d.workflow_id)
     AND g.tenant_id=NEW.tenant_id AND g.credential_fingerprint=NEW.credential_fingerprint AND julianday(g.expires_at)>julianday('now')))
 )
BEGIN SELECT RAISE(ABORT,'provider budget check scope or integrity failed'); END;

DROP TRIGGER provider_budget_request_gate;
CREATE TRIGGER provider_budget_request_gate BEFORE INSERT ON provider_usage_requests
WHEN EXISTS(SELECT 1 FROM provider_budget_declarations WHERE workflow_id=NEW.workflow_id)
 AND (
  EXISTS(SELECT 1 FROM provider_budget_outcomes WHERE workflow_id=NEW.workflow_id)
  OR NOT EXISTS(
   SELECT 1 FROM provider_budget_declarations d JOIN provider_budget_checks b ON b.workflow_id=d.workflow_id
   WHERE d.workflow_id=NEW.workflow_id AND d.tenant_id=NEW.tenant_id
    AND ((d.credential_fingerprint=NEW.credential_fingerprint AND NOT EXISTS(SELECT 1 FROM provider_access_grants WHERE workflow_id=d.workflow_id))
     OR EXISTS(SELECT 1 FROM provider_access_grants g WHERE g.decision_order=(SELECT max(decision_order) FROM provider_access_grants WHERE workflow_id=d.workflow_id)
      AND g.tenant_id=NEW.tenant_id AND g.credential_fingerprint=NEW.credential_fingerprint
      AND julianday(g.expires_at)>julianday('now') AND ((g.execution_id IS NOT NULL AND NEW.recovery_grant_id=g.grant_id AND NEW.connection_grant_id IS NULL) OR (g.execution_id IS NULL AND NEW.connection_grant_id=g.grant_id AND NEW.recovery_grant_id IS NULL))
      AND (g.execution_id IS NULL OR NEW.execution_id!=g.execution_id OR julianday(json_extract(g.grant_json,'$.action_expires_at'))>julianday('now'))
      AND NEW.requested_model=json_extract(g.grant_json,'$.binding.model')))
    AND b.observation_id=NEW.budget_observation_id AND b.tenant_id=NEW.tenant_id AND b.call_id=NEW.call_id
    AND b.credential_fingerprint=NEW.credential_fingerprint
    AND julianday(b.observed_at) BETWEEN julianday('now','-30 seconds') AND julianday('now','+5 seconds')
  )
  OR EXISTS(SELECT 1 FROM provider_usage_requests r LEFT JOIN provider_usage_observations o ON o.call_id=r.call_id
    WHERE r.workflow_id=NEW.workflow_id AND (o.call_id IS NULL OR json_extract(o.observation_json,'$.charge') IS NULL
     OR json_extract(o.observation_json,'$.is_byok') IS NOT 0))
 )
BEGIN SELECT RAISE(ABORT,'provider budget request evidence is missing, unresolved or sealed'); END;

DROP TRIGGER provider_budget_key_scope;
CREATE TRIGGER provider_budget_key_scope BEFORE INSERT ON provider_usage_requests
WHEN EXISTS(SELECT 1 FROM provider_budget_declarations WHERE credential_fingerprint=NEW.credential_fingerprint AND (workflow_id!=NEW.workflow_id OR tenant_id!=NEW.tenant_id))
 OR EXISTS(SELECT 1 FROM provider_access_grants WHERE credential_fingerprint=NEW.credential_fingerprint AND (workflow_id!=NEW.workflow_id OR tenant_id!=NEW.tenant_id))
BEGIN SELECT RAISE(ABORT,'provider credential is reserved for another budget scope'); END;
