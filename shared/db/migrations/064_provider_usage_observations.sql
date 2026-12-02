-- Observations only: these records never authorize execution or completion.
CREATE TABLE provider_usage_requests (
    call_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES clients(id),
    workflow_id TEXT NOT NULL REFERENCES agent_runs(id),
    action_id TEXT NOT NULL REFERENCES agent_actions(id),
    execution_id TEXT NOT NULL REFERENCES approval_effect_executions(execution_id),
    requested_model TEXT NOT NULL CHECK(length(requested_model) BETWEEN 1 AND 200),
    request_hash TEXT NOT NULL CHECK(length(request_hash) = 64),
    lease_token_hash TEXT NOT NULL CHECK(length(lease_token_hash) = 64),
    started_at TEXT NOT NULL,
    UNIQUE(call_id, tenant_id, workflow_id, action_id, execution_id)
);
CREATE INDEX provider_usage_requests_scope
ON provider_usage_requests(tenant_id, workflow_id, started_at, call_id);

CREATE TABLE provider_usage_observations (
    call_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    workflow_id TEXT NOT NULL,
    action_id TEXT NOT NULL,
    execution_id TEXT NOT NULL,
    provider_request_id TEXT,
    observation_json TEXT NOT NULL CHECK(json_valid(observation_json)),
    observation_hash TEXT NOT NULL CHECK(length(observation_hash) = 64),
    observed_at TEXT NOT NULL,
    FOREIGN KEY(call_id, tenant_id, workflow_id, action_id, execution_id)
        REFERENCES provider_usage_requests(call_id, tenant_id, workflow_id, action_id, execution_id),
    CHECK(provider_request_id IS json_extract(observation_json, '$.provider_request_id')),
    UNIQUE(tenant_id, provider_request_id)
);

CREATE TRIGGER provider_usage_request_scope BEFORE INSERT ON provider_usage_requests
WHEN EXISTS(SELECT 1 FROM provider_usage_requests WHERE call_id = NEW.call_id)
 OR NOT EXISTS (
    SELECT 1 FROM approval_effect_executions AS effect
    JOIN agent_runs AS run ON run.id = effect.workflow_id
    JOIN agent_actions AS action ON action.id = effect.action_id
    WHERE effect.execution_id = NEW.execution_id
      AND effect.tenant_id = NEW.tenant_id AND run.client_id = NEW.tenant_id
      AND effect.workflow_id = NEW.workflow_id AND action.agent_run_id = NEW.workflow_id
      AND effect.action_id = NEW.action_id AND effect.status = 'started'
      AND run.status = 'running' AND action.status = 'executing'
      AND run.lock_token IS NOT NULL
      AND workflow_sha256(run.lock_token) = NEW.lease_token_hash
      AND julianday(run.lock_expires_at) > julianday('now')
 )
BEGIN SELECT RAISE(ABORT, 'provider request requires exact active effect scope'); END;

CREATE TRIGGER provider_usage_observation_insert BEFORE INSERT ON provider_usage_observations
WHEN workflow_sha256(NEW.observation_json) IS NOT NEW.observation_hash
 OR EXISTS(SELECT 1 FROM provider_usage_observations
    WHERE call_id = NEW.call_id OR (
        NEW.provider_request_id IS NOT NULL AND tenant_id = NEW.tenant_id
        AND provider_request_id = NEW.provider_request_id
    ))
BEGIN SELECT RAISE(ABORT, 'provider usage observation is immutable'); END;
CREATE TRIGGER provider_usage_request_no_update BEFORE UPDATE ON provider_usage_requests
BEGIN SELECT RAISE(ABORT, 'provider usage request is immutable'); END;
CREATE TRIGGER provider_usage_request_no_delete BEFORE DELETE ON provider_usage_requests
BEGIN SELECT RAISE(ABORT, 'provider usage request is durable'); END;
CREATE TRIGGER provider_usage_observation_no_update BEFORE UPDATE ON provider_usage_observations
BEGIN SELECT RAISE(ABORT, 'provider usage observation is immutable'); END;
CREATE TRIGGER provider_usage_observation_no_delete BEFORE DELETE ON provider_usage_observations
BEGIN SELECT RAISE(ABORT, 'provider usage observation is durable'); END;
