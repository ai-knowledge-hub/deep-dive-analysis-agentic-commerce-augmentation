"""Scope and integrity checks shared by private paid-response recovery writers."""

from datetime import datetime, timezone
import hashlib
import json
from infrastructure.db.catalog.product_research_context import context_hash

from domain.workflow.approval_execution import approval_execution_source_digest
from domain.workflow.approval_serialization import (
    approval_envelope_from_payload,
    approval_envelope_digest,
)
import infrastructure.db.agent.approval_persistence as approval_persistence
import infrastructure.db.agent.provider_recovery_grants as recovery_grants


def encoded(value):
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if len(text.encode()) > 131072:
        raise ValueError("Checkpoint metadata exceeds its bound")
    return text, sha(text)


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def decoded(text, digest):
    if sha(text) != digest:
        raise ValueError("Provider checkpoint integrity failed")
    return json.loads(text)


def product_context_hash(conn, run):
    return context_hash(
        conn, experiment_id=run["experiment_id"], client_id=run["client_id"]
    )


def source_definition(conn, run, *, include_product=False):
    experiment = conn.execute(
        "SELECT * FROM experiments WHERE id=? AND client_id=?",
        (run["experiment_id"], run["client_id"]),
    ).fetchone()
    if experiment is None or experiment["protocol_snapshot_version"]:
        raise ValueError("Checkpoint requires an unchanged unfrozen experiment")
    if conn.execute(
        "SELECT 1 FROM experiment_retrieval_snapshots WHERE experiment_id=?",
        (experiment["id"],),
    ).fetchone():
        raise ValueError("Partial retrieval writes require separate reconciliation")
    queries = [
        dict(row)
        for row in conn.execute(
            "SELECT * FROM query_battery_queries WHERE battery_id=? ORDER BY created_at, rowid",
            (experiment["battery_id"],),
        )
    ]
    # Includes disabled/query changes and experiment policy, not only the paid prefix.
    definition = {"experiment": dict(experiment), "queries": queries}
    if include_product:
        # Pin exactly what the model receives. Internal catalog notes and
        # bookkeeping timestamps do not change the paid request's context.
        definition["product_context_hash"] = product_context_hash(conn, run)
    return encoded(definition)[1]


def require_scope(
    conn,
    *,
    tenant_id,
    workflow_id,
    action_id,
    execution_id,
    lock_token=None,
    paused=False,
    review_only=False,
):
    scope = approval_persistence.runtime_scope_locked(
        conn, tenant_id=tenant_id, workflow_id=workflow_id, action_id=action_id
    )
    if scope is None:
        raise ValueError("Checkpoint scope unavailable")
    run, action = scope
    extra = conn.execute(
        "SELECT experiment_id,error_text FROM agent_runs WHERE id=?", (workflow_id,)
    ).fetchone()
    run.update(dict(extra))
    effect = conn.execute(
        "SELECT * FROM approval_effect_executions WHERE execution_id=? AND tenant_id=? AND workflow_id=? AND action_id=?",
        (execution_id, tenant_id, workflow_id, action_id),
    ).fetchone()
    approval = conn.execute(
        "SELECT * FROM approval_records WHERE approval_id=? AND tenant_id=? AND workflow_id=?",
        (action["approval_id"], tenant_id, workflow_id),
    ).fetchone()
    principal = conn.execute(
        "SELECT status FROM principals WHERE id=?", (run["principal_id"],)
    ).fetchone()
    member = conn.execute(
        "SELECT 1 FROM client_users WHERE client_id=? AND user_id=? AND lower(trim(role)) IN ('owner','admin','operator')",
        (tenant_id, run["principal_id"].removeprefix("human:")),
    ).fetchone()
    if (
        effect is None
        or approval is None
        or principal is None
        or not member
        or principal["status"] != "active"
        or action["capability_name"] != "freeze_retrieval_protocol"
        or effect["status"] != "started"
        or action["status"] != "executing"
        or run["status"] != ("paused" if paused else "running")
        or approval["current_status"] != "approved"
        or effect["approval_id"] != action["approval_id"]
        or effect["approval_envelope_digest"] != action["approval_envelope_digest"]
        or effect["authorization_source_digest"]
        != approval_execution_source_digest(run=run, action=action)
    ):
        raise ValueError("Checkpoint authority or lifecycle changed")
    envelope = approval_envelope_from_payload(json.loads(approval["envelope_json"]))
    if approval_envelope_digest(envelope) != effect["approval_envelope_digest"]:
        raise ValueError("Checkpoint approval integrity failed")
    if not review_only:
        grant = recovery_grants.latest(
            conn, tenant_id=tenant_id, workflow_id=workflow_id
        )
        if grant is not None and grant["contract"] == "provider-recovery-grant.v1":
            recovery_grants.require_effect(
                conn, tenant_id=tenant_id, workflow_id=workflow_id, effect=effect
            )
        elif envelope.binding.expires_at <= datetime.now(timezone.utc):
            raise ValueError("Checkpoint action approval expired")
    if lock_token is not None and (
        run["lock_token"] != lock_token
        or not run["lock_expires_at"]
        or conn.execute(
            "SELECT julianday(?) > julianday('now')", (run["lock_expires_at"],)
        ).fetchone()[0]
        != 1
    ):
        raise ValueError("Checkpoint execution lease lost")
    manifest = conn.execute(
        "SELECT * FROM provider_checkpoint_scopes WHERE execution_id=?", (execution_id,)
    ).fetchone()
    if manifest:
        value = decoded(manifest["manifest_json"], manifest["manifest_hash"])
        contract = value.get("contract")
        if contract not in {
            "provider-response-checkpoint.v1",
            "provider-response-checkpoint.v2",
        }:
            raise ValueError("Checkpoint contract is unsupported")
        if value != {
            "contract": contract,
            "authorization": effect["authorization_snapshot_digest"],
            "definition": source_definition(
                conn, run, include_product=contract.endswith(".v2")
            ),
        }:
            raise ValueError("Checkpoint experiment or authority changed")
    return run, action, effect, manifest
