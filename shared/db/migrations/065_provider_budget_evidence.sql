-- Opt-in acceptance evidence; no existing budgets, approvals or effects change.
CREATE TABLE provider_budget_declarations (
    workflow_id TEXT PRIMARY KEY REFERENCES agent_runs(id),
    tenant_id TEXT NOT NULL REFERENCES clients(id),
    credential_fingerprint TEXT NOT NULL UNIQUE CHECK(length(credential_fingerprint)=64),
    ceiling TEXT NOT NULL,
    declaration_json TEXT NOT NULL CHECK(json_valid(declaration_json)),
    declaration_hash TEXT NOT NULL CHECK(length(declaration_hash)=64),
    declared_at TEXT NOT NULL,
    UNIQUE(tenant_id, workflow_id)
);
CREATE TABLE provider_budget_checks (
    observation_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    workflow_id TEXT NOT NULL,
    call_id TEXT NOT NULL UNIQUE REFERENCES provider_usage_requests(call_id) DEFERRABLE INITIALLY DEFERRED,
    credential_fingerprint TEXT NOT NULL,
    snapshot_json TEXT NOT NULL CHECK(json_valid(snapshot_json)),
    snapshot_hash TEXT NOT NULL CHECK(length(snapshot_hash)=64),
    observed_at TEXT NOT NULL,
    FOREIGN KEY(tenant_id, workflow_id) REFERENCES provider_budget_declarations(tenant_id, workflow_id)
);
CREATE TABLE provider_budget_outcomes (
    workflow_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    outcome_json TEXT NOT NULL CHECK(json_valid(outcome_json)),
    outcome_hash TEXT NOT NULL CHECK(length(outcome_hash)=64),
    sealed_at TEXT NOT NULL,
    FOREIGN KEY(tenant_id, workflow_id) REFERENCES provider_budget_declarations(tenant_id, workflow_id)
);
ALTER TABLE provider_usage_requests ADD COLUMN credential_fingerprint TEXT;
ALTER TABLE provider_usage_requests ADD COLUMN budget_observation_id TEXT REFERENCES provider_budget_checks(observation_id);

CREATE TRIGGER provider_budget_declaration_insert BEFORE INSERT ON provider_budget_declarations
WHEN workflow_sha256(NEW.declaration_json) IS NOT NEW.declaration_hash
 OR EXISTS(SELECT 1 FROM provider_budget_declarations WHERE workflow_id=NEW.workflow_id OR credential_fingerprint=NEW.credential_fingerprint)
 OR NOT EXISTS(SELECT 1 FROM agent_runs WHERE id=NEW.workflow_id AND client_id=NEW.tenant_id
     AND status='planned' AND requires_approval=1
     AND (lock_token IS NULL OR julianday(lock_expires_at)<=julianday('now')))
 OR EXISTS(SELECT 1 FROM approval_effect_executions WHERE workflow_id=NEW.workflow_id)
 OR EXISTS(SELECT 1 FROM provider_usage_requests WHERE workflow_id=NEW.workflow_id)
 OR EXISTS(SELECT 1 FROM provider_usage_requests WHERE credential_fingerprint=NEW.credential_fingerprint)
 OR EXISTS(SELECT 1 FROM agent_actions WHERE agent_run_id=NEW.workflow_id AND status!='proposed')
BEGIN SELECT RAISE(ABORT, 'provider budget requires a fresh governed run and unused binding'); END;

CREATE TRIGGER provider_budget_check_insert BEFORE INSERT ON provider_budget_checks
WHEN workflow_sha256(NEW.snapshot_json) IS NOT NEW.snapshot_hash
 OR EXISTS(SELECT 1 FROM provider_budget_checks WHERE observation_id=NEW.observation_id OR call_id=NEW.call_id)
 OR NOT EXISTS(SELECT 1 FROM provider_budget_declarations WHERE tenant_id=NEW.tenant_id
     AND workflow_id=NEW.workflow_id AND credential_fingerprint=NEW.credential_fingerprint)
BEGIN SELECT RAISE(ABORT, 'provider budget check scope or integrity failed'); END;

CREATE TRIGGER provider_budget_request_gate BEFORE INSERT ON provider_usage_requests
WHEN EXISTS(SELECT 1 FROM provider_budget_declarations WHERE workflow_id=NEW.workflow_id)
 AND (
    EXISTS(SELECT 1 FROM provider_budget_outcomes WHERE workflow_id=NEW.workflow_id)
    OR NOT EXISTS(
        SELECT 1 FROM provider_budget_declarations AS declaration
        JOIN provider_budget_checks AS evidence ON evidence.workflow_id=declaration.workflow_id
        WHERE declaration.workflow_id=NEW.workflow_id AND declaration.tenant_id=NEW.tenant_id
          AND declaration.credential_fingerprint=NEW.credential_fingerprint
          AND evidence.observation_id=NEW.budget_observation_id
          AND evidence.tenant_id=NEW.tenant_id AND evidence.call_id=NEW.call_id
          AND evidence.credential_fingerprint=NEW.credential_fingerprint
          AND julianday(evidence.observed_at) BETWEEN julianday('now','-30 seconds') AND julianday('now','+5 seconds')
    )
    OR EXISTS(
        SELECT 1 FROM provider_usage_requests AS request
        LEFT JOIN provider_usage_observations AS observation ON observation.call_id=request.call_id
        WHERE request.workflow_id=NEW.workflow_id AND (
            observation.call_id IS NULL
            OR json_extract(observation.observation_json,'$.charge') IS NULL
            OR json_extract(observation.observation_json,'$.is_byok') IS NOT 0
        )
    )
 )
BEGIN SELECT RAISE(ABORT, 'provider budget request evidence is missing, unresolved or sealed'); END;

CREATE TRIGGER provider_budget_key_scope BEFORE INSERT ON provider_usage_requests
WHEN EXISTS(
    SELECT 1 FROM provider_budget_declarations
    WHERE credential_fingerprint=NEW.credential_fingerprint
      AND (workflow_id!=NEW.workflow_id OR tenant_id!=NEW.tenant_id)
)
BEGIN SELECT RAISE(ABORT, 'provider credential is reserved for another budget scope'); END;

CREATE TRIGGER provider_budget_outcome_insert BEFORE INSERT ON provider_budget_outcomes
WHEN workflow_sha256(NEW.outcome_json) IS NOT NEW.outcome_hash
 OR EXISTS(SELECT 1 FROM provider_budget_outcomes WHERE workflow_id=NEW.workflow_id)
 OR NOT EXISTS(SELECT 1 FROM agent_runs WHERE id=NEW.workflow_id AND client_id=NEW.tenant_id
     AND status IN ('completed','failed','canceled','cancelled')
     AND (lock_token IS NULL OR julianday(lock_expires_at)<=julianday('now')))
 OR EXISTS(SELECT 1 FROM agent_actions WHERE agent_run_id=NEW.workflow_id AND status='executing')
 OR EXISTS(SELECT 1 FROM approval_effect_executions WHERE workflow_id=NEW.workflow_id AND status IN ('started','uncertain'))
BEGIN SELECT RAISE(ABORT, 'provider budget outcome requires quiescent terminal evidence'); END;

CREATE TRIGGER provider_budget_declaration_no_update BEFORE UPDATE ON provider_budget_declarations
BEGIN SELECT RAISE(ABORT, 'provider budget declaration is immutable'); END;
CREATE TRIGGER provider_budget_declaration_no_delete BEFORE DELETE ON provider_budget_declarations
BEGIN SELECT RAISE(ABORT, 'provider budget declaration is durable'); END;
CREATE TRIGGER provider_budget_check_no_update BEFORE UPDATE ON provider_budget_checks
BEGIN SELECT RAISE(ABORT, 'provider budget check is immutable'); END;
CREATE TRIGGER provider_budget_check_no_delete BEFORE DELETE ON provider_budget_checks
BEGIN SELECT RAISE(ABORT, 'provider budget check is durable'); END;
CREATE TRIGGER provider_budget_outcome_no_update BEFORE UPDATE ON provider_budget_outcomes
BEGIN SELECT RAISE(ABORT, 'provider budget outcome is immutable'); END;
CREATE TRIGGER provider_budget_outcome_no_delete BEFORE DELETE ON provider_budget_outcomes
BEGIN SELECT RAISE(ABORT, 'provider budget outcome is durable'); END;
