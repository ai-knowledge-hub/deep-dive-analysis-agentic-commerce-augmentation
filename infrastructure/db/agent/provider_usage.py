"""Append-only request accounting, independent of action/result success."""

from datetime import datetime, timezone
import hashlib
import json

from domain.workflow.provider_usage import summarize_charges, validate_observation
from infrastructure.db.core.connection import get_connection
from infrastructure.db.core.transactions import JoinedTransaction
import infrastructure.db.agent.provider_budget as provider_budget
import infrastructure.db.agent.provider_checkpoints as _checkpoints
import infrastructure.db.agent.provider_reauthorization as _reauthorization
import infrastructure.db.agent.provider_recovery_grants as _grants
import infrastructure.db.agent.provider_connection_renewal as _renewal


MAX_REQUESTS = 1000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _transaction():
    conn = get_connection()
    if conn.in_transaction:
        raise ValueError(
            "Provider accounting requires an independently durable transaction"
        )
    return conn, JoinedTransaction(conn, "provider_usage")


def start_request(
    *,
    tenant_id,
    workflow_id,
    action_id,
    execution_id,
    lock_token,
    call_id,
    requested_model,
    request_hash,
    credential_fingerprint=None,
    budget_snapshot=None,
    request_ordinal=None,
):
    conn, transaction = _transaction()
    try:
        if request_ordinal is not None:
            _checkpoints.guard_checkpoint(
                tenant_id=tenant_id,
                workflow_id=workflow_id,
                action_id=action_id,
                execution_id=execution_id,
                lock_token=lock_token,
            )
        budget_observation_id = provider_budget.prepare_request(
            conn,
            tenant_id=tenant_id,
            workflow_id=workflow_id,
            call_id=call_id,
            credential_fingerprint=credential_fingerprint,
            snapshot=budget_snapshot,
        )
        grant = _grants.latest(conn, tenant_id=tenant_id, workflow_id=workflow_id)
        conn.execute(
            """INSERT INTO provider_usage_requests
               (call_id, tenant_id, workflow_id, action_id, execution_id,
                requested_model, request_hash, lease_token_hash, started_at,
                credential_fingerprint, budget_observation_id, request_ordinal, recovery_grant_id, connection_grant_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                call_id,
                tenant_id,
                workflow_id,
                action_id,
                execution_id,
                requested_model,
                request_hash,
                hashlib.sha256(lock_token.encode()).hexdigest(),
                _now(),
                credential_fingerprint,
                budget_observation_id,
                request_ordinal,
                grant["grant_id"]
                if grant and grant["contract"] == "provider-recovery-grant.v1"
                else None,
                grant["grant_id"]
                if grant and grant["contract"] == "provider-connection-grant.v1"
                else None,
            ),
        )
        transaction.commit()
    except Exception:
        transaction.rollback()
        raise


def settle_request(
    *,
    tenant_id,
    workflow_id,
    action_id,
    execution_id,
    call_id,
    observation,
    checkpoint=None,
):
    validate_observation(observation)
    payload = json.dumps(
        observation, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    digest = hashlib.sha256(payload.encode()).hexdigest()
    conn, transaction = _transaction()
    checkpoint_failed = False
    try:
        scope = (call_id, tenant_id, workflow_id, action_id, execution_id)
        request = conn.execute(
            """SELECT 1 FROM provider_usage_requests WHERE call_id=? AND tenant_id=?
               AND workflow_id=? AND action_id=? AND execution_id=?""",
            scope,
        ).fetchone()
        if request is None:
            raise ValueError("Provider usage request scope does not match")
        existing = conn.execute(
            "SELECT observation_json FROM provider_usage_observations WHERE call_id=?",
            (call_id,),
        ).fetchone()
        if existing is not None:
            if existing["observation_json"] != payload:
                raise ValueError(
                    "Provider usage settlement conflicts with immutable evidence"
                )
        else:
            conn.execute(
                """INSERT INTO provider_usage_observations
                   (call_id, tenant_id, workflow_id, action_id, execution_id,
                    provider_request_id, observation_json, observation_hash, observed_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (*scope, observation["provider_request_id"], payload, digest, _now()),
            )
        if checkpoint is not None:
            response_write = JoinedTransaction(conn, "response_checkpoint")
            try:
                _checkpoints.save_response(conn, call_id=call_id, checkpoint=checkpoint)
                response_write.commit()
            except Exception:
                response_write.rollback()
                checkpoint_failed = True
        transaction.commit()
    except Exception:
        transaction.rollback()
        raise
    if checkpoint_failed:
        raise ValueError(
            "Paid response could not be checkpointed. Billing evidence is retained; "
            "execution and recovery are blocked."
        )


def get_summary(*, tenant_id: str, workflow_id: str, limit: int = MAX_REQUESTS) -> dict:
    if type(limit) is not int or not 1 <= limit <= MAX_REQUESTS:
        raise ValueError("Provider usage page limit is invalid")
    conn = get_connection()
    if (
        conn.execute(
            "SELECT 1 FROM agent_runs WHERE id=? AND client_id=?",
            (workflow_id, tenant_id),
        ).fetchone()
        is None
    ):
        raise LookupError("Agent run not found")
    # One statement observes both membership/count and late settlements together.
    records = conn.execute(
        """SELECT request.*, observation.observation_json, observation.observation_hash, observation.observed_at,
                  count(*) OVER () AS total_count
           FROM provider_usage_requests AS request
           LEFT JOIN provider_usage_observations AS observation ON observation.call_id=request.call_id
           WHERE request.tenant_id=? AND request.workflow_id=?
           ORDER BY request.started_at, request.call_id LIMIT ?""",
        (tenant_id, workflow_id, limit),
    ).fetchall()
    rows = []
    for row in records:
        observation = (
            json.loads(row["observation_json"])
            if row["observation_json"]
            else {"charge": None, "outcome": "pending"}
        )
        if row["observation_json"]:
            if (
                hashlib.sha256(row["observation_json"].encode()).hexdigest()
                != row["observation_hash"]
            ):
                raise ValueError("Provider usage observation integrity failed")
            validate_observation(observation)
        rows.append(
            {
                "call_id": row["call_id"],
                "action_id": row["action_id"],
                "execution_id": row["execution_id"],
                "requested_model": row["requested_model"],
                "request_hash": row["request_hash"],
                "started_at": row["started_at"],
                "observed_at": row["observed_at"],
                **observation,
            }
        )
    return {
        **summarize_charges(
            rows, total_count=records[0]["total_count"] if records else 0
        ),
        "budget": provider_budget.get_summary(
            tenant_id=tenant_id, workflow_id=workflow_id
        ),
    }


get_budget_policy = provider_budget.get_policy
get_budget_declaration = provider_budget.get_declaration
declare_budget = provider_budget.declare_budget
require_unenrolled_key = provider_budget.require_unenrolled_key

# One store boundary composes response persistence with usage settlement.
open_checkpoint = _checkpoints.open_checkpoint
checkpoint_context_version = _checkpoints.checkpoint_context_version
guard_checkpoint = _checkpoints.guard_checkpoint
read_checkpoint_response = _checkpoints.read_response
pause_checkpoint = _checkpoints.pause_checkpoint
checkpoint_state = _checkpoints.checkpoint_state
checkpoint_abandonment = _checkpoints.abandonment_state
resume_checkpoint = _checkpoints.resume_checkpoint
get_recovery_grant = _reauthorization.get_recovery_grant
prepare_reauthorization = _reauthorization.prepare_reauthorization
confirm_reauthorization = _reauthorization.confirm_reauthorization
connection_renewal_state = _renewal.connection_renewal_state
prepare_connection_renewal = _renewal.prepare_connection_renewal
confirm_connection_renewal = _renewal.confirm_connection_renewal
