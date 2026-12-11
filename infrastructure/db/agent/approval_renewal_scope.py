"""Creating-human membership and fenced restoration of unstarted expiry claims."""

from infrastructure.db.core.transactions import JoinedTransaction


def require_owner(conn, scope):
    if not conn.execute(
        "SELECT 1 FROM agent_runs r JOIN principals p ON p.id=r.principal_id "
        "JOIN client_users u ON 'human:'||u.user_id=p.id AND u.client_id=r.client_id "
        "WHERE r.id=? AND r.client_id=? AND p.id=? "
        "AND r.principal_type='human' AND p.principal_type='human' AND p.status='active' "
        "AND lower(trim(u.role)) IN ('owner','admin','operator')",
        (scope["workflow_id"], scope["tenant_id"], scope["principal_id"]),
    ).fetchone():
        raise ValueError(
            "The current creating human and tenant membership are required"
        )


def restore_unstarted_claim(
    conn, *, tenant_id, workflow_id, action_id, lock_token, event, verify_unstarted
):
    """After rollback, downgrade only this still-owned, independently unstarted claim.

    The failed audit writer is deliberately excluded. The old ledger remains
    intact and the parked rows explain that a fresh request still needs review.
    No approval, effect, result, budget or completed action is changed.
    """
    tx = JoinedTransaction(conn, "restore_expired_approval_claim")
    try:
        run = conn.execute(
            "SELECT 1 FROM agent_runs WHERE id=? AND client_id=? AND lock_token=? AND status='running'",
            (workflow_id, tenant_id, lock_token),
        ).fetchone()
        action, _ = verify_unstarted(
            conn, tenant_id=tenant_id, workflow_id=workflow_id, action_id=action_id
        )
        if (
            not run
            or action["status"] != "executing"
            or action["approval_id"] != event["anchors"]["approval_id"]
            or action["approval_envelope_digest"]
            != event["anchors"]["approval_envelope_digest"]
        ):
            raise RuntimeError(
                "Expiry claim ownership changed; inspect saved work before continuing"
            )
        note = "Approval expired; saving the fresh request failed. Review approval refresh to continue."
        conn.execute(
            "UPDATE agent_runs SET status='paused',error_text=?,updated_at=datetime('now') WHERE id=?",
            (note, workflow_id),
        )
        conn.execute(
            "UPDATE agent_actions SET status='approved',error_text=?,updated_at=datetime('now') WHERE id=?",
            (note, action_id),
        )
        tx.commit()
    except ValueError as exc:
        tx.rollback()
        # Do not fall into the runtime's ordinary, unfenced failure writer if
        # another owner or a committed effect won after the first rollback.
        raise RuntimeError(
            "Expiry claim changed; reconcile its recorded owner or effect"
        ) from exc
    except Exception:
        tx.rollback()
        raise
