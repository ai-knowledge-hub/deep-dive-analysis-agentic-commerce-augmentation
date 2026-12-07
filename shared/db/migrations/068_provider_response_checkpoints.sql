-- Paid response text is private recovery data, never execution authority.
ALTER TABLE provider_usage_requests ADD COLUMN request_ordinal INTEGER
    CHECK(request_ordinal IS NULL OR request_ordinal BETWEEN 0 AND 999);
CREATE UNIQUE INDEX provider_request_ordinal
    ON provider_usage_requests(execution_id, request_ordinal)
    WHERE request_ordinal IS NOT NULL;

CREATE TABLE provider_checkpoint_scopes (
    execution_id TEXT PRIMARY KEY REFERENCES approval_effect_executions(execution_id),
    manifest_json TEXT NOT NULL CHECK(json_valid(manifest_json)),
    manifest_hash TEXT NOT NULL CHECK(length(manifest_hash)=64)
);
CREATE TABLE provider_response_checkpoints (
    call_id TEXT PRIMARY KEY REFERENCES provider_usage_requests(call_id),
    content TEXT NOT NULL CHECK(length(CAST(content AS BLOB))<=131072),
    content_hash TEXT NOT NULL CHECK(length(content_hash)=64)
);
CREATE TABLE provider_checkpoint_waits (
    wait_id TEXT PRIMARY KEY,
    execution_id TEXT NOT NULL REFERENCES provider_checkpoint_scopes(execution_id),
    checkpoint_json TEXT NOT NULL CHECK(json_valid(checkpoint_json)),
    checkpoint_digest TEXT NOT NULL UNIQUE CHECK(length(checkpoint_digest)=64),
    created_at TEXT NOT NULL
);
CREATE TABLE provider_checkpoint_resumes (
    wait_id TEXT PRIMARY KEY REFERENCES provider_checkpoint_waits(wait_id),
    snapshot_json TEXT NOT NULL CHECK(json_valid(snapshot_json)),
    snapshot_hash TEXT NOT NULL CHECK(length(snapshot_hash)=64),
    principal_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TRIGGER provider_checkpoint_resume_required BEFORE UPDATE OF status ON agent_runs
WHEN OLD.status='paused' AND NEW.status IN ('running','planned') AND EXISTS (
    SELECT 1 FROM provider_checkpoint_waits w
    JOIN approval_effect_executions e ON e.execution_id=w.execution_id
    LEFT JOIN provider_checkpoint_resumes r ON r.wait_id=w.wait_id
    WHERE e.workflow_id=OLD.id AND r.wait_id IS NULL)
BEGIN SELECT RAISE(ABORT, 'exact checkpoint continuation required'); END;

CREATE TRIGGER provider_checkpoint_request_order BEFORE INSERT ON provider_usage_requests
WHEN EXISTS(SELECT 1 FROM provider_checkpoint_scopes WHERE execution_id=NEW.execution_id)
 AND (NEW.request_ordinal IS NULL OR NEW.request_ordinal !=
      (SELECT count(*) FROM provider_usage_requests WHERE execution_id=NEW.execution_id)
      OR NEW.request_ordinal>=200)
BEGIN SELECT RAISE(ABORT, 'checkpointed request requires exact next ordinal'); END;
CREATE TRIGGER provider_checkpoint_request_scope BEFORE INSERT ON provider_usage_requests
WHEN NEW.request_ordinal IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM provider_checkpoint_scopes WHERE execution_id=NEW.execution_id)
BEGIN SELECT RAISE(ABORT, 'ordered request requires checkpoint scope'); END;
CREATE TRIGGER provider_response_checkpoint_insert BEFORE INSERT ON provider_response_checkpoints
WHEN workflow_sha256(NEW.content) IS NOT NEW.content_hash OR NOT EXISTS (
    SELECT 1 FROM provider_usage_requests r
    JOIN provider_checkpoint_scopes s ON s.execution_id=r.execution_id
    JOIN provider_usage_observations o ON o.call_id=r.call_id
    WHERE r.call_id=NEW.call_id AND r.request_ordinal IS NOT NULL
      AND json_extract(o.observation_json,'$.outcome')='response'
      AND json_extract(o.observation_json,'$.charge') IS NOT NULL
      AND json_extract(o.observation_json,'$.is_byok')=0
)
BEGIN SELECT RAISE(ABORT, 'checkpoint requires settled attributable response'); END;
CREATE TRIGGER provider_checkpoint_scope_hash BEFORE INSERT ON provider_checkpoint_scopes
WHEN workflow_sha256(NEW.manifest_json) IS NOT NEW.manifest_hash
BEGIN SELECT RAISE(ABORT, 'checkpoint manifest integrity failed'); END;
CREATE TRIGGER provider_checkpoint_wait_hash BEFORE INSERT ON provider_checkpoint_waits
WHEN workflow_sha256(NEW.checkpoint_json) IS NOT NEW.checkpoint_digest
BEGIN SELECT RAISE(ABORT, 'checkpoint integrity failed'); END;
CREATE TRIGGER provider_checkpoint_resume_hash BEFORE INSERT ON provider_checkpoint_resumes
WHEN workflow_sha256(NEW.snapshot_json) IS NOT NEW.snapshot_hash
BEGIN SELECT RAISE(ABORT, 'checkpoint resume evidence integrity failed'); END;
CREATE TRIGGER provider_checkpoint_scopes_no_update BEFORE UPDATE ON provider_checkpoint_scopes
BEGIN SELECT RAISE(ABORT, 'provider checkpoint evidence is immutable'); END;
CREATE TRIGGER provider_checkpoint_scopes_no_delete BEFORE DELETE ON provider_checkpoint_scopes
BEGIN SELECT RAISE(ABORT, 'provider checkpoint evidence is durable'); END;
CREATE TRIGGER provider_response_checkpoints_no_update BEFORE UPDATE ON provider_response_checkpoints
BEGIN SELECT RAISE(ABORT, 'provider checkpoint evidence is immutable'); END;
CREATE TRIGGER provider_response_checkpoints_no_delete BEFORE DELETE ON provider_response_checkpoints
BEGIN SELECT RAISE(ABORT, 'provider checkpoint evidence is durable'); END;
CREATE TRIGGER provider_checkpoint_waits_no_update BEFORE UPDATE ON provider_checkpoint_waits
BEGIN SELECT RAISE(ABORT, 'provider checkpoint evidence is immutable'); END;
CREATE TRIGGER provider_checkpoint_waits_no_delete BEFORE DELETE ON provider_checkpoint_waits
BEGIN SELECT RAISE(ABORT, 'provider checkpoint evidence is durable'); END;
CREATE TRIGGER provider_checkpoint_resumes_no_update BEFORE UPDATE ON provider_checkpoint_resumes
BEGIN SELECT RAISE(ABORT, 'provider checkpoint evidence is immutable'); END;
CREATE TRIGGER provider_checkpoint_resumes_no_delete BEFORE DELETE ON provider_checkpoint_resumes
BEGIN SELECT RAISE(ABORT, 'provider checkpoint evidence is durable'); END;
