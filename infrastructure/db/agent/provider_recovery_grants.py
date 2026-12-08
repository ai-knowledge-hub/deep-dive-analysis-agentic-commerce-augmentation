"""Read immutable recovery grants; they never replace the original effect identity."""

from datetime import datetime, timezone
import hashlib
import json


def decode(text, digest):
    if hashlib.sha256(text.encode()).hexdigest() != digest:
        raise ValueError("Provider recovery evidence integrity failed")
    return json.loads(text)


def latest(conn, *, tenant_id, workflow_id, active=True):
    row = conn.execute(
        "SELECT * FROM provider_access_grants WHERE tenant_id=? AND workflow_id=? ORDER BY decision_order DESC LIMIT 1",
        (tenant_id, workflow_id),
    ).fetchone()
    if row is None:
        return None
    value = decode(row["grant_json"], row["grant_hash"])
    if any(
        value.get(k) != row[k]
        for k in (
            "grant_id",
            "tenant_id",
            "workflow_id",
            "execution_id",
            "wait_id",
            "credential_fingerprint",
            "expires_at",
        )
    ) or value.get("contract") not in {
        "provider-recovery-grant.v1",
        "provider-connection-grant.v1",
    }:
        raise ValueError("Provider recovery grant scope failed")
    if active and datetime.fromisoformat(value["expires_at"]) <= datetime.now(
        timezone.utc
    ):
        raise ValueError(
            "Provider recovery authorization expired; review a new recovery decision"
        )
    return value


def require_effect(conn, *, tenant_id, workflow_id, effect):
    grant = latest(conn, tenant_id=tenant_id, workflow_id=workflow_id)
    if grant is None or (
        grant["contract"] != "provider-recovery-grant.v1"
        or grant["execution_id"] != effect["execution_id"]
        or grant["authorization_snapshot_digest"]
        != effect["authorization_snapshot_digest"]
        or grant["authorization_source_digest"] != effect["authorization_source_digest"]
        or grant["approval_envelope_digest"] != effect["approval_envelope_digest"]
        or datetime.fromisoformat(grant["action_expires_at"])
        <= datetime.now(timezone.utc)
    ):
        raise ValueError("Fresh exact checkpoint reauthorization is required")
    return grant
