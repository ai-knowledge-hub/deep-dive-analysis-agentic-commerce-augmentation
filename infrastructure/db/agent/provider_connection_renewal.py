"""Durable, expiring access decisions for a quiescent run's remaining work."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_DOWN
import uuid

from domain.workflow.provider_budget import instant, declaration_credit_only
from infrastructure.db.core.connection import get_connection
from infrastructure.db.agent.checkpoint_scope import encoded
from infrastructure.db.agent import provider_budget as budget
from infrastructure.db.agent import provider_recovery_grants as grants
from infrastructure.db.agent import provider_reauthorization as recovery
from infrastructure.db.agent.approval_persistence import insert_agent_audit_event_locked


def _owner(conn, *, tenant_id, workflow_id, principal_id):
    run = conn.execute(
        "SELECT * FROM agent_runs WHERE id=? AND client_id=? AND principal_id=?",
        (workflow_id, tenant_id, principal_id),
    ).fetchone()
    if (
        not run
        or not conn.execute(
            "SELECT 1 FROM principals p JOIN client_users u ON 'human:' || u.user_id=p.id "
            "WHERE p.id=? AND p.status='active' AND u.client_id=? AND lower(trim(u.role)) IN ('owner','admin','operator')",
            (principal_id, tenant_id),
        ).fetchone()
    ):
        raise ValueError("Current creating-human membership is required")
    return run


def _proof(conn, *, tenant_id, workflow_id, principal_id, action_id=None):
    run = _owner(
        conn, tenant_id=tenant_id, workflow_id=workflow_id, principal_id=principal_id
    )
    if (
        run["status"] not in {"planned", "running", "paused"}
        or run["run_mode"] != "auto_execute_safe"
        or (
            run["lock_token"] is not None
            and conn.execute(
                "SELECT coalesce(length(?) >= 19 AND julianday(?) <= julianday('now'), 0)",
                (run["lock_expires_at"], run["lock_expires_at"]),
            ).fetchone()[0]
            != 1
        )
    ):
        raise ValueError("Reconnection requires a quiescent nonterminal sequential run")
    actions = conn.execute(
        "SELECT id,status FROM agent_actions WHERE agent_run_id=? ORDER BY sequence LIMIT 501",
        (workflow_id,),
    ).fetchall()
    if len(actions) > 500 or any(
        a["status"] not in {"proposed", "approved", "executed", "rejected"}
        for a in actions
    ):
        raise ValueError(
            "Settle executing or failed actions before reconnecting between steps"
        )
    if conn.execute(
        "SELECT 1 FROM approval_effect_executions WHERE workflow_id=? AND status IN ('started','uncertain')",
        (workflow_id,),
    ).fetchone():
        raise ValueError("Unreconciled effects require their own recovery")
    pending = next(
        (a for a in actions if a["status"] in {"proposed", "approved"}), None
    )
    if pending is None or (action_id is not None and action_id != pending["id"]):
        raise ValueError("Review the current next pending action")
    return {
        "action_id": pending["id"],
        "completed_actions": sum(a["status"] == "executed" for a in actions),
        "run_status": run["status"],
        # Keep the token private, but bind cleanup to the exact expired lease.
        "expired_lease_digest": encoded(
            {k: run[k] for k in ("lock_token", "lock_acquired_at", "lock_expires_at")}
        )[1]
        if run["lock_token"] is not None
        else None,
    }


def _recover_expired_lease(conn, *, state, **scope):
    if state["expired_lease_digest"] is None:
        return
    # Confirmation owns BEGIN IMMEDIATE. Recheck settled actions/effects before
    # clearing the exact lease; reads and proposal preparation never clear it.
    if _proof(conn, **scope) != state:
        raise ValueError("Lease or quiescence changed; review reconnection again")
    run = _owner(
        conn, **{k: scope[k] for k in ("tenant_id", "workflow_id", "principal_id")}
    )
    cleared = conn.execute(
        """UPDATE agent_runs SET lock_token=NULL,lock_acquired_at=NULL,
           lock_expires_at=NULL,updated_at=datetime('now')
           WHERE id=? AND client_id=? AND principal_id=? AND lock_token=?
             AND lock_expires_at=? AND julianday(lock_expires_at)<=julianday('now')""",
        (
            scope["workflow_id"],
            scope["tenant_id"],
            scope["principal_id"],
            run["lock_token"],
            run["lock_expires_at"],
        ),
    )
    if cleared.rowcount != 1:
        raise ValueError("Expired lease recovery lost its fence")


def connection_renewal_state(*, tenant_id, workflow_id, principal_id):
    conn = get_connection()
    try:
        state = _proof(
            conn,
            tenant_id=tenant_id,
            workflow_id=workflow_id,
            principal_id=principal_id,
        )
        declaration = budget.get_declaration(
            tenant_id=tenant_id, workflow_id=workflow_id
        )
        if (
            not declaration
            or not declaration_credit_only(declaration)
            or conn.execute(
                "SELECT 1 FROM provider_budget_outcomes WHERE workflow_id=?",
                (workflow_id,),
            ).fetchone()
        ):
            raise ValueError("An existing unsealed credit budget is required")
        _, charge = recovery.recorded_funding_usage(
            conn,
            tenant_id=tenant_id,
            workflow_id=workflow_id,
            ceiling=declaration["ceiling"],
        )
        remaining = Decimal(declaration["ceiling"]) - Decimal(charge)
        if remaining <= 0:
            raise ValueError("The original run budget is exhausted")
        prior = grants.latest(
            conn, tenant_id=tenant_id, workflow_id=workflow_id, active=False
        )
        evidence = (
            prior["key_evidence"] if prior else declaration["initial_key_evidence"]
        )
        return {
            "available": True,
            **state,
            "original_ceiling": declaration["ceiling"],
            "recorded_charge": charge,
            "remaining_credits": str(remaining),
            "maximum_replacement_ceiling": str(
                remaining.quantize(Decimal("0.01"), rounding=ROUND_DOWN)
            ),
            "previous_key_expires_at": evidence["expires_at"],
        }
    except ValueError as exc:
        return {"available": False, "reason": str(exc)}


def _review(conn, *, binding, snapshot, source, authorize, **scope):
    state = _proof(conn, **scope)
    return {
        **scope,
        "binding": binding,
        "state": state,
        "source_digest": source(scope["action_id"]),
        "funding": recovery._funding(
            conn,
            binding=binding,
            snapshot=snapshot,
            **{k: scope[k] for k in ("tenant_id", "workflow_id")},
        ),
    }


def prepare_connection_renewal(**kwargs):
    conn, transaction = recovery._transaction("provider_connection_prepare")
    try:
        value = _review(conn, **kwargs)
        if (
            conn.execute(
                "SELECT count(*) FROM provider_recovery_proposals WHERE workflow_id=?",
                (value["workflow_id"],),
            ).fetchone()[0]
            >= 200
        ):
            raise ValueError("Connection review limit reached")
        value.update(
            contract="provider-connection-proposal.v1",
            proposal_id=str(uuid.uuid4()),
            expires_at=(datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
        )
        text, digest = encoded(value)
        conn.execute(
            "INSERT INTO provider_recovery_proposals VALUES (?,?,?,?,?)",
            (
                value["proposal_id"],
                value["tenant_id"],
                value["workflow_id"],
                text,
                digest,
            ),
        )
        transaction.commit()
        return {"proposal": value, "proposal_digest": digest}
    except Exception:
        transaction.rollback()
        raise


def _receipt(value):
    return {k: value[k] for k in ("grant_id", "expires_at", "binding", "action_id")} | {
        "reconnected": True,
        "action_approval_granted": False,
    }


def confirm_connection_renewal(*, proposal_id, proposal_digest, **kwargs):
    conn, transaction = recovery._transaction("provider_connection_confirm")
    try:
        scope = {
            k: kwargs[k]
            for k in ("tenant_id", "workflow_id", "principal_id", "action_id")
        }
        _owner(
            conn, **{k: scope[k] for k in ("tenant_id", "workflow_id", "principal_id")}
        )
        kwargs["authorize"]()
        row = conn.execute(
            "SELECT * FROM provider_recovery_proposals WHERE proposal_id=? AND tenant_id=? AND workflow_id=?",
            (proposal_id, scope["tenant_id"], scope["workflow_id"]),
        ).fetchone()
        if row is None or row["proposal_hash"] != proposal_digest:
            raise ValueError("Exact reconnection proposal is required")
        proposal = grants.decode(row["proposal_json"], proposal_digest)
        if (
            proposal["contract"] != "provider-connection-proposal.v1"
            or any(proposal[k] != v for k, v in scope.items())
            or proposal["binding"] != kwargs["binding"]
        ):
            raise ValueError("Reconnection decision scope changed")
        existing = conn.execute(
            "SELECT * FROM provider_connection_grants WHERE grant_id=?", (proposal_id,)
        ).fetchone()
        if existing:
            value = grants.decode(existing["grant_json"], existing["grant_hash"])
            transaction.commit()
            return _receipt(value)
        if instant(proposal["expires_at"]) <= datetime.now(timezone.utc):
            raise ValueError(
                "Reconnection review expired; review again without restarting the run"
            )
        current = _review(conn, **kwargs)
        if current != {
            k: v
            for k, v in proposal.items()
            if k not in {"contract", "proposal_id", "expires_at"}
        }:
            raise ValueError(
                "Saved run or funding changed; review a fresh reconnection decision"
            )
        _recover_expired_lease(conn, state=current["state"], **scope)
        now = datetime.now(timezone.utc)
        value = {
            **current,
            "contract": "provider-connection-grant.v1",
            "grant_id": proposal_id,
            "execution_id": None,
            "wait_id": None,
            "credential_fingerprint": kwargs["binding"]["credential_fingerprint"],
            "key_evidence": kwargs["snapshot"],
            "confirmed_at": now.isoformat(),
            "expires_at": min(
                now + timedelta(hours=1),
                instant(kwargs["snapshot"]["expires_at"])
                if kwargs["snapshot"]["expires_at"]
                else now + timedelta(hours=1),
            ).isoformat(),
        }
        text, digest = encoded(value)
        conn.execute(
            "INSERT INTO provider_connection_grants VALUES (?,?,?,?,?,?,?)",
            (
                proposal_id,
                scope["tenant_id"],
                scope["workflow_id"],
                value["credential_fingerprint"],
                value["expires_at"],
                text,
                digest,
            ),
        )
        insert_agent_audit_event_locked(
            conn,
            workflow_id=scope["workflow_id"],
            action_id=scope["action_id"],
            event={
                "event_type": "provider_connection_renewed",
                "status": current["state"]["run_status"],
                "principal_type": "human",
                "principal_id": scope["principal_id"],
                "note": "Human reconnected saved run; no action approval or execution",
                "anchors": {
                    "provider_connection_grant_id": proposal_id,
                    "proposal_digest": proposal_digest,
                    "recovered_expired_lease_digest": current["state"][
                        "expired_lease_digest"
                    ],
                },
            },
        )
        transaction.commit()
        return _receipt(value)
    except Exception:
        transaction.rollback()
        raise
