"""Fenced expiry waits and human-confirmed repair of pre-execution projections."""

from datetime import datetime, timedelta, timezone
import json
import uuid
import sqlite3

from domain.workflow.approval_errors import ApprovalRequestPersistenceError
from domain.workflow.approval_serialization import approval_envelope_from_payload
from infrastructure.db.core.connection import get_connection
from infrastructure.db.core.transactions import JoinedTransaction
from infrastructure.db.agent.checkpoint_scope import encoded, decoded
from infrastructure.db.agent.approval_persistence import insert_agent_audit_event_locked
from infrastructure.db.agent.approval_retry_fence import related_effect_started_locked
from infrastructure.db.agent.approval_renewal_scope import (
    require_owner as _owner,
    restore_unstarted_claim,
)


def _now():
    return datetime.now(timezone.utc)


def _unstarted(conn, *, tenant_id, workflow_id, action_id):
    action = conn.execute(
        "SELECT * FROM agent_actions WHERE id=? AND agent_run_id=?",
        (action_id, workflow_id),
    ).fetchone()
    if (
        not action
        or any(action[k] for k in ("receipt_id", "validation_job_id"))
        or json.loads(action["outputs_json"] or "{}")
    ):
        raise ValueError("Outcome evidence blocks approval renewal")
    if related_effect_started_locked(
        conn, tenant_id=tenant_id, workflow_id=workflow_id, action_id=action_id
    ):
        raise ValueError(
            "A committed effect requires receipt reconciliation, not new approval"
        )
    if conn.execute(
        "SELECT 1 FROM provider_usage_requests WHERE workflow_id=? AND action_id=?",
        (workflow_id, action_id),
    ).fetchone():
        raise ValueError("Recorded provider work must not be repeated")
    approval = conn.execute(
        "SELECT * FROM approval_records WHERE approval_id=? AND workflow_id=? AND tenant_id=? AND action_id=?",
        (action["approval_id"], workflow_id, tenant_id, action_id),
    ).fetchone()
    if (
        not approval
        or approval["envelope_digest"] != action["approval_envelope_digest"]
    ):
        raise ValueError("An exact authoritative approval is required")
    envelope = approval_envelope_from_payload(json.loads(approval["envelope_json"]))
    if (
        approval["current_status"] not in {"approved", "requested"}
        or _now() < envelope.binding.expires_at
    ):
        raise ValueError("Only an elapsed, unconsumed approval may be refreshed")
    return action, approval


def _proof(conn, **scope):
    _owner(conn, scope)
    run = conn.execute(
        "SELECT * FROM agent_runs WHERE id=? AND client_id=?",
        (scope["workflow_id"], scope["tenant_id"]),
    ).fetchone()
    if (
        run["status"] not in {"planned", "running", "paused", "failed"}
        or run["run_mode"] != "auto_execute_safe"
        or run["lock_token"]
    ):
        raise ValueError("Approval refresh requires a quiescent sequential run")
    action, approval = _unstarted(
        conn, **{k: scope[k] for k in ("tenant_id", "workflow_id", "action_id")}
    )
    actions = conn.execute(
        "SELECT * FROM agent_actions WHERE agent_run_id=? ORDER BY sequence,id LIMIT 501",
        (run["id"],),
    ).fetchall()
    pending = next((a for a in actions if a["status"] != "executed"), None)
    if (
        len(actions) > 500
        or not pending
        or pending["id"] != action["id"]
        or any(
            a["status"] != "proposed"
            for a in actions
            if a["sequence"] > action["sequence"]
        )
        or action["status"] not in {"proposed", "approved", "failed"}
    ):
        raise ValueError("Only the next unstarted action can be refreshed")
    if conn.execute(
        "SELECT 1 FROM approval_effect_executions WHERE workflow_id=? AND status!='succeeded'",
        (run["id"],),
    ).fetchone():
        raise ValueError("Unresolved run effects require separate recovery")
    if conn.execute(
        "SELECT 1 FROM provider_budget_outcomes WHERE workflow_id=?", (run["id"],)
    ).fetchone():
        raise ValueError("A sealed provider budget cannot be reopened")
    if run["status"] == "failed" or action["status"] == "failed":
        denial = conn.execute(
            "SELECT * FROM agent_events WHERE agent_run_id=? ORDER BY rowid DESC LIMIT 1",
            (run["id"],),
        ).fetchone()
        anchors = json.loads(denial["anchors_json"] or "{}") if denial else {}
        lifecycle = conn.execute(
            "SELECT * FROM workflow_completion_lifecycle_events WHERE workflow_id=? ORDER BY authoritative_event_sequence DESC LIMIT 1",
            (run["id"],),
        ).fetchone()
        if (
            run["status"] != "failed"
            or action["status"] != "failed"
            or not run["workflow_event_projection_required"]
            or not denial
            or denial["action_id"] != action["id"]
            or denial["event_type"] != "approval_authorization_denied"
            or anchors.get("denial_code") != "approval_expired"
            or anchors.get("authorization_phase") not in {"admission", "pre_effect"}
            or anchors.get("approval_id") != approval["approval_id"]
            or anchors.get("approval_envelope_digest") != approval["envelope_digest"]
            or not lifecycle
            or lifecycle["completion_status"] != "incomplete"
            or lifecycle["projected_run_status"] not in {"running", "planned", "paused"}
            or lifecycle["projected_run_state"] != run["state"]
            or conn.execute(
                "SELECT 1 FROM agent_events WHERE agent_run_id=? AND event_type IN "
                "('run_failed','run_completed','run_canceled','run_cancelled','workflow_failed','workflow_completed','workflow_canceled') LIMIT 1",
                (run["id"],),
            ).fetchone()
            or conn.execute(
                "SELECT 1 FROM workflow_completion_lifecycle_events WHERE workflow_id=? "
                "AND projected_run_status IN ('failed','completed','canceled','cancelled') LIMIT 1",
                (run["id"],),
            ).fetchone()
        ):
            raise ValueError(
                "Terminal or ambiguous work cannot be reopened; this is not a proven expiry projection failure"
            )
    # Bind all existing work, approvals, charges and run authority, without exposing it.
    facts = {"run": dict(run), "actions": [dict(a) for a in actions]}
    for table in (
        "approval_records",
        "approval_effect_executions",
        "provider_usage_requests",
        "provider_usage_observations",
        "workflow_completion_lifecycle_events",
    ):
        facts[table] = [
            dict(r)
            for r in conn.execute(
                f"SELECT * FROM {table} WHERE workflow_id=? ORDER BY rowid",
                (run["id"],),
            )
        ]
    return {
        "source_digest": encoded(facts)[1],
        "completed_actions": sum(a["status"] == "executed" for a in actions),
        "prior_run_status": run["status"],
        "prior_action_status": action["status"],
        "expired_approval_id": approval["approval_id"],
    }


def approval_renewal_state(**scope):
    try:
        return {"available": True, **_proof(get_connection(), **scope)}
    except ValueError as exc:
        return {"available": False, "reason": str(exc)}


def prepare_approval_renewal(*, source, **scope):
    conn = get_connection()
    tx = JoinedTransaction(conn, "prepare_approval_renewal")
    try:
        proof = _proof(conn, **scope)
        now = _now()
        proposal = {
            "contract": "approval-renewal-proposal.v1",
            "proposal_id": str(uuid.uuid4()),
            **scope,
            "proof": proof,
            "source_digest": source(),
            "issued_at": now.isoformat(),
            "expires_at": (now + timedelta(minutes=10)).isoformat(),
        }
        raw, digest = encoded(proposal)
        conn.execute(
            "INSERT INTO approval_renewal_proposals VALUES (?,?,?,?,?,?,?,?)",
            (
                proposal["proposal_id"],
                scope["tenant_id"],
                scope["workflow_id"],
                scope["action_id"],
                scope["principal_id"],
                digest,
                raw,
                proposal["expires_at"],
            ),
        )
        tx.commit()
        return {"proposal": proposal, "proposal_digest": digest}
    except Exception:
        tx.rollback()
        raise


def confirm_approval_renewal(
    *, proposal_id, proposal_digest, source, replace_request, **scope
):
    conn = get_connection()
    tx = JoinedTransaction(conn, "confirm_approval_renewal")
    try:
        _owner(conn, scope)
        row = conn.execute(
            "SELECT * FROM approval_renewal_proposals WHERE proposal_id=?",
            (proposal_id,),
        ).fetchone()
        if (
            not row
            or any(row[k] != v for k, v in scope.items())
            or row["proposal_digest"] != proposal_digest
        ):
            raise ValueError(
                "The exact approval refresh proposal belongs to a different scope"
            )
        proposal = decoded(row["proposal_json"], proposal_digest)
        if (
            any(proposal.get(k) != v for k, v in scope.items())
            or proposal.get("proposal_id") != proposal_id
            or proposal.get("contract") != "approval-renewal-proposal.v1"
            or proposal.get("expires_at") != row["expires_at"]
        ):
            raise ValueError("Stored approval review integrity failed")
        replay = conn.execute(
            "SELECT * FROM approval_renewal_receipts WHERE proposal_id=?",
            (proposal_id,),
        ).fetchone()
        if replay:
            receipt = decoded(replay["receipt_json"], replay["receipt_digest"])
            if (
                any(receipt.get(k) != v for k, v in scope.items())
                or receipt.get("proposal_id") != proposal_id
                or receipt.get("proposal_digest") != proposal_digest
                or receipt.get("command_id") != replay["approval_command_id"]
                or receipt.get("event_id") != replay["event_id"]
            ):
                raise ValueError("Stored approval refresh receipt integrity failed")
            tx.commit()
            return {"receipt": receipt, "replayed": True}
        if _now() >= datetime.fromisoformat(proposal["expires_at"]):
            raise ValueError(
                "Approval refresh review expired; prepare it again. Saved work is unchanged"
            )
        if (
            _proof(conn, **scope) != proposal["proof"]
            or source() != proposal["source_digest"]
        ):
            raise ValueError(
                "Saved work or authority changed; review approval refresh again"
            )
        conn.execute(
            "UPDATE agent_runs SET status='paused',error_text=NULL,updated_at=datetime('now') WHERE id=?",
            (scope["workflow_id"],),
        )
        conn.execute(
            "UPDATE agent_actions SET status='proposed',error_text=NULL,updated_at=datetime('now') WHERE id=?",
            (scope["action_id"],),
        )
        fresh = replace_request("approval-renewal:" + proposal_id)
        _point_to_request(conn, scope["action_id"], fresh)
        event_id = str(uuid.uuid4())
        receipt = {
            "contract": "approval-renewal-receipt.v1",
            "proposal_id": proposal_id,
            "proposal_digest": proposal_digest,
            **scope,
            **fresh,
            "completed_actions": proposal["proof"]["completed_actions"],
            "status": "awaiting_fresh_approval",
            "event_id": event_id,
            "completed_at": _now().isoformat(),
        }
        insert_agent_audit_event_locked(
            conn,
            workflow_id=scope["workflow_id"],
            action_id=scope["action_id"],
            event={
                "id": event_id,
                "event_type": "approval_renewal_confirmed",
                "status": "paused",
                "principal_type": "human",
                "principal_id": scope["principal_id"],
                "note": "Human refreshed elapsed approval; completed work preserved; no execution authorized",
                "anchors": {
                    "proposal_id": proposal_id,
                    "proposal_digest": proposal_digest,
                    "expired_approval_id": proposal["proof"]["expired_approval_id"],
                    **fresh,
                },
            },
        )
        raw, digest = encoded(receipt)
        conn.execute(
            "INSERT INTO approval_renewal_receipts VALUES (?,?,?,?,?)",
            (proposal_id, digest, raw, fresh["command_id"], event_id),
        )
        tx.commit()
        return {"receipt": receipt, "replayed": False}
    except Exception:
        tx.rollback()
        raise


def _point_to_request(conn, action_id, fresh):
    conn.execute(
        "UPDATE agent_actions SET approval_id=?,approval_envelope_digest=? WHERE id=?",
        (fresh["approval_id"], fresh["envelope_digest"], action_id),
    )


def pause_expired_approval(
    *, tenant_id, workflow_id, action_id, lock_token, event, replace_request
):
    """Pause safely; return whether a replacement request committed.

    A storage failure instead parks the original unstarted claim for review.
    """
    conn = get_connection()
    tx = None
    caller_transaction = conn.in_transaction
    try:
        tx = JoinedTransaction(conn, "pause_expired_approval")
        run = conn.execute(
            "SELECT * FROM agent_runs WHERE id=? AND client_id=? AND lock_token=? AND julianday(lock_expires_at)>julianday('now')",
            (workflow_id, tenant_id, lock_token),
        ).fetchone()
        action, _ = _unstarted(
            conn, tenant_id=tenant_id, workflow_id=workflow_id, action_id=action_id
        )
        if not run or run["status"] != "running" or action["status"] != "executing":
            raise ValueError("Approval expiry pause lost its execution fence")
        insert_agent_audit_event_locked(
            conn, workflow_id=workflow_id, action_id=action_id, event=event
        )
        conn.execute(
            "UPDATE agent_runs SET status='paused',error_text=NULL,updated_at=datetime('now') WHERE id=?",
            (workflow_id,),
        )
        conn.execute(
            "UPDATE agent_actions SET status='proposed',error_text=NULL,updated_at=datetime('now') WHERE id=?",
            (action_id,),
        )
        fresh = replace_request("approval-expiry:" + event["anchors"]["approval_id"])
        _point_to_request(conn, action_id, fresh)
        insert_agent_audit_event_locked(
            conn,
            workflow_id=workflow_id,
            action_id=action_id,
            event={
                "event_type": "approval_waiting",
                "status": "paused",
                "note": "Approval elapsed before execution. Review a fresh request to continue this saved action.",
                "anchors": {
                    "expired_approval_id": event["anchors"]["approval_id"],
                    **fresh,
                },
            },
        )
        tx.commit()
        return True
    except (sqlite3.Error, ApprovalRequestPersistenceError):
        if tx is not None:
            tx.rollback()
        elif not caller_transaction:
            conn.rollback()
        restore_unstarted_claim(
            conn,
            tenant_id=tenant_id,
            workflow_id=workflow_id,
            action_id=action_id,
            lock_token=lock_token,
            event=event,
            verify_unstarted=_unstarted,
        )
        return False
    except Exception:
        if tx is not None:
            tx.rollback()
        raise
