-- Preserve legacy rows. New observations have exact scope and immutable identity.
ALTER TABLE belief_revisions ADD COLUMN observation_id TEXT;
ALTER TABLE belief_revisions ADD COLUMN observation_hash TEXT;
ALTER TABLE belief_revisions ADD COLUMN algorithm_version TEXT;
ALTER TABLE belief_revisions ADD COLUMN prior_revision_id TEXT REFERENCES belief_revisions(id);

CREATE UNIQUE INDEX belief_observation_scope ON belief_revisions
    (client_id, ifnull(brand_id, ''), ifnull(product_id, ''), hypothesis_key, observation_id)
    WHERE observation_id IS NOT NULL;

CREATE TRIGGER belief_observation_insert_guard BEFORE INSERT ON belief_revisions
BEGIN
    SELECT CASE WHEN
        (NEW.observation_id IS NULL AND (NEW.observation_hash IS NOT NULL OR NEW.algorithm_version IS NOT NULL OR NEW.prior_revision_id IS NOT NULL))
        OR (NEW.observation_id IS NOT NULL AND (
            NEW.algorithm_version IS NOT 'heuristic-belief.v2'
            OR NEW.observation_hash IS NULL OR length(NEW.observation_hash) != 64
            OR NEW.observation_hash GLOB '*[^0-9a-f]*'
            OR length(NEW.observation_id) NOT BETWEEN 1 AND 200
            OR length(NEW.client_id) = 0 OR length(NEW.hypothesis_key) = 0
            OR NEW.brand_id = '' OR NEW.product_id = ''
            OR typeof(NEW.prior) NOT IN ('integer','real') OR NEW.prior NOT BETWEEN 0 AND 1
            OR typeof(NEW.likelihood) NOT IN ('integer','real') OR NEW.likelihood NOT BETWEEN 0 AND 1
            OR typeof(NEW.posterior) NOT IN ('integer','real') OR NEW.posterior NOT BETWEEN 0 AND 1
            OR typeof(NEW.confidence) NOT IN ('integer','real') OR NEW.confidence NOT BETWEEN 0 AND 1
            OR NEW.evidence_ref_json IS NULL OR NOT json_valid(NEW.evidence_ref_json)
            OR json_type(NEW.evidence_ref_json) IS NOT 'object'
            OR (NEW.brand_id IS NOT NULL AND NOT EXISTS
                (SELECT 1 FROM brands WHERE id=NEW.brand_id AND client_id=NEW.client_id))
            OR (NEW.product_id IS NOT NULL AND NOT EXISTS
                (SELECT 1 FROM products p JOIN brands b ON b.id=p.brand_id
                 WHERE p.id=NEW.product_id AND b.client_id=NEW.client_id
                   AND (NEW.brand_id IS NULL OR b.id=NEW.brand_id)))
            OR (NEW.prior_revision_id IS NOT NULL AND NOT EXISTS
                (SELECT 1 FROM belief_revisions p WHERE p.id=NEW.prior_revision_id
                 AND p.client_id=NEW.client_id AND p.brand_id IS NEW.brand_id
                 AND p.product_id IS NEW.product_id AND p.hypothesis_key=NEW.hypothesis_key
                 AND p.algorithm_version=NEW.algorithm_version))
        ))
        THEN RAISE(ABORT, 'invalid belief observation identity') END;
    SELECT CASE WHEN EXISTS (
        SELECT 1 FROM belief_revisions old WHERE
        (old.id = NEW.id AND old.observation_id IS NOT NULL)
        OR (NEW.observation_id IS NOT NULL AND old.observation_id = NEW.observation_id
            AND old.client_id = NEW.client_id AND old.brand_id IS NEW.brand_id
            AND old.product_id IS NEW.product_id AND old.hypothesis_key = NEW.hypothesis_key)
    ) THEN RAISE(ABORT, 'belief observation replacement is forbidden') END;
END;

CREATE TRIGGER belief_observation_no_update BEFORE UPDATE ON belief_revisions
WHEN OLD.observation_id IS NOT NULL OR NEW.observation_id IS NOT NULL
    OR NEW.observation_hash IS NOT NULL OR NEW.algorithm_version IS NOT NULL
    OR NEW.prior_revision_id IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'belief observation is immutable'); END;

CREATE TRIGGER belief_observation_no_delete BEFORE DELETE ON belief_revisions
WHEN OLD.observation_id IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'belief observation is immutable'); END;
