-- Diagnostic assessments are append-only observations, never effect authority.
CREATE TABLE diagnostic_protocols (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL REFERENCES clients(id),
    experiment_id TEXT NOT NULL REFERENCES experiments(id),
    version INTEGER NOT NULL CHECK(version > 0),
    request_hash TEXT NOT NULL CHECK(length(request_hash)=64),
    payload_json TEXT NOT NULL CHECK(json_valid(payload_json)),
    actor_id TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE(client_id,experiment_id,version),
    UNIQUE(client_id,experiment_id,request_hash)
);
CREATE TABLE diagnostic_observations (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL REFERENCES clients(id),
    experiment_id TEXT NOT NULL REFERENCES experiments(id),
    protocol_id TEXT NOT NULL REFERENCES diagnostic_protocols(id),
    request_hash TEXT NOT NULL CHECK(length(request_hash)=64),
    payload_json TEXT NOT NULL CHECK(json_valid(payload_json)),
    actor_id TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX diagnostic_observations_protocol ON diagnostic_observations(client_id,experiment_id,protocol_id);
CREATE TRIGGER diagnostic_protocol_scope BEFORE INSERT ON diagnostic_protocols BEGIN
    SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM experiments e WHERE e.id=NEW.experiment_id AND e.client_id=NEW.client_id)
        OR EXISTS(SELECT 1 FROM diagnostic_protocols p WHERE p.id=NEW.id
            OR (p.client_id=NEW.client_id AND p.experiment_id=NEW.experiment_id AND
                (p.version=NEW.version OR p.request_hash=NEW.request_hash)))
        OR json_extract(NEW.payload_json,'$.schema_version') IS NOT 'merchant-diagnostic.v1'
        THEN RAISE(ABORT,'invalid diagnostic protocol scope or replacement') END;
END;
CREATE TRIGGER diagnostic_observation_scope BEFORE INSERT ON diagnostic_observations BEGIN
    SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM diagnostic_protocols p WHERE p.id=NEW.protocol_id AND p.client_id=NEW.client_id AND p.experiment_id=NEW.experiment_id)
        OR json_type(NEW.payload_json,'$.scenario_id') IS NOT 'text'
        OR json_type(NEW.payload_json,'$.variant_id') IS NOT 'text'
        OR json_type(NEW.payload_json,'$.pair_id') IS NOT 'text'
        OR NOT EXISTS(SELECT 1 FROM diagnostic_protocols p, json_each(p.payload_json,'$.definition.scenarios') s
            WHERE p.id=NEW.protocol_id AND json_extract(s.value,'$.id')=json_extract(NEW.payload_json,'$.scenario_id')
            AND json_extract(NEW.payload_json,'$.variant_id') IN
                (json_extract(p.payload_json,'$.definition.control_variant_id'),json_extract(p.payload_json,'$.definition.candidate_variant_id')))
        OR EXISTS(SELECT 1 FROM diagnostic_observations o WHERE o.id=NEW.id
            OR (o.protocol_id=NEW.protocol_id
                AND json_extract(o.payload_json,'$.scenario_id')=json_extract(NEW.payload_json,'$.scenario_id')
                AND json_extract(o.payload_json,'$.variant_id')=json_extract(NEW.payload_json,'$.variant_id')
                AND json_extract(o.payload_json,'$.pair_id')=json_extract(NEW.payload_json,'$.pair_id')))
        THEN RAISE(ABORT,'invalid diagnostic observation scope or replacement') END;
END;
CREATE TRIGGER diagnostic_protocol_no_update BEFORE UPDATE ON diagnostic_protocols BEGIN SELECT RAISE(ABORT,'diagnostic protocol is immutable'); END;
CREATE TRIGGER diagnostic_protocol_no_delete BEFORE DELETE ON diagnostic_protocols BEGIN SELECT RAISE(ABORT,'diagnostic protocol is immutable'); END;
CREATE TRIGGER diagnostic_observation_no_update BEFORE UPDATE ON diagnostic_observations BEGIN SELECT RAISE(ABORT,'diagnostic observation is immutable'); END;
CREATE TRIGGER diagnostic_observation_no_delete BEFORE DELETE ON diagnostic_observations BEGIN SELECT RAISE(ABORT,'diagnostic observation is immutable'); END;
