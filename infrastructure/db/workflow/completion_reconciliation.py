"""Transactional, receipt-only closure of an already executed sequential run."""

from contextlib import contextmanager
import sqlite3
import uuid

from infrastructure.db.core.transactions import JoinedTransaction
from infrastructure.db.workflow.outcome_reads import (
    list_accepted_task_results_locked,
)
from infrastructure.db.workflow.semantic_validation import (
    validate_completed_action_receipts,
)


@contextmanager
def completed_run_reconciliation(conn: sqlite3.Connection, *, tenant_id, workflow_id):
    """Own one write transaction; this path can never execute a capability."""
    if conn.in_transaction:
        raise ValueError("Completion reconciliation requires its own transaction")
    tx = JoinedTransaction(conn, "completion_reconcile")
    try:
        run = conn.execute(
            "SELECT * FROM agent_runs WHERE id=? AND client_id=?",
            (workflow_id, tenant_id),
        ).fetchone()
        if run is None:
            raise ValueError("Completion workflow is unavailable in this tenant")
        if run["status"] not in {"running", "completed"}:
            raise ValueError(
                "Closure requires a running run; stopped work is never resumed here"
            )
        if run["lock_token"] is not None:
            expired = conn.execute(
                "SELECT julianday(?)<=julianday('now')", (run["lock_expires_at"],)
            ).fetchone()[0]
            if expired != 1:
                raise ValueError(
                    "Completion closure rejects active or unknown execution leases"
                )
        actions = conn.execute(
            "SELECT id,status FROM agent_actions WHERE agent_run_id=? ORDER BY sequence,id LIMIT 501",
            (workflow_id,),
        ).fetchall()
        if (
            not actions
            or len(actions) > 500
            or any(a["status"] != "executed" for a in actions)
        ):
            raise ValueError(
                "Completion closure requires every bounded action to be executed"
            )
        token = str(uuid.uuid4())
        conn.execute(
            "UPDATE agent_runs SET lock_token=?,lock_acquired_at=datetime('now'),"
            "lock_expires_at=datetime('now','+60 seconds') WHERE id=? AND client_id=?",
            (token, workflow_id, tenant_id),
        )
        records = list_accepted_task_results_locked(
            conn,
            tenant_id=tenant_id,
            workflow_id=workflow_id,
            graph_revision=int(run["active_graph_revision"]),
        )
        if len(records) != len(actions) or {r["result"].task_id for r in records} != {
            a["id"] for a in actions
        }:
            raise ValueError("Closure requires the complete accepted result set")
        validate_completed_action_receipts(
            conn, tenant_id=tenant_id, workflow_id=workflow_id, results=records
        )
        yield None if run["status"] == "completed" else token
        cleared = conn.execute(
            "UPDATE agent_runs SET lock_token=NULL,lock_acquired_at=NULL,lock_expires_at=NULL "
            "WHERE id=? AND client_id=? AND lock_token=?",
            (workflow_id, tenant_id, token),
        )
        if cleared.rowcount != 1:
            raise ValueError("Completion closure lease ownership changed")
        tx.commit()
    except BaseException:
        tx.rollback()
        raise
