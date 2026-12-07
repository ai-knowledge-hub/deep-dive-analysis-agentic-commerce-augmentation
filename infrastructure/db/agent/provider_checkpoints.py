"""Immutable response journal and explicit same-effect billing continuations."""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN
import json
import uuid

from domain.workflow.approval_execution import approval_effect_start_snapshot_digest

from domain.workflow.provider_budget import (
    policy_credit_only,
    require_key,
    verify_charges,
)
from domain.workflow.provider_errors import ProviderCheckpointPending
from infrastructure.db.core.connection import get_connection
from infrastructure.db.core.transactions import JoinedTransaction
import infrastructure.db.agent.approval_persistence as approval_persistence
import infrastructure.db.agent.provider_budget as provider_budget
from infrastructure.db.agent.checkpoint_scope import (
    decoded,
    encoded,
    require_scope,
    sha,
    source_definition,
)


def _now():
    return datetime.now(timezone.utc).isoformat()


def guard_checkpoint(**scope):
    require_scope(get_connection(), **scope)


def checkpoint_context_version(*, execution_id, **scope):
    row = (
        get_connection()
        .execute(
            "SELECT manifest_json,manifest_hash FROM provider_checkpoint_scopes WHERE execution_id=?",
            (execution_id,),
        )
        .fetchone()
    )
    if row is None:
        return 2
    value = decoded(row["manifest_json"], row["manifest_hash"])
    if value.get("contract") not in {
        "provider-response-checkpoint.v1",
        "provider-response-checkpoint.v2",
    }:
        raise ValueError("Checkpoint contract is unsupported")
    return 2 if value["contract"].endswith(".v2") else 1


def open_checkpoint(
    *, lock_token, context_version=1, expected_context_hash=None, **scope
):
    conn = get_connection()
    transaction = JoinedTransaction(conn, "provider_checkpoint")
    try:
        if type(context_version) is not int or context_version not in (1, 2):
            raise ValueError("Unsupported checkpoint context version")
        run, _, effect, manifest = require_scope(conn, lock_token=lock_token, **scope)
        if manifest is None:
            if context_version == 2:
                from infrastructure.db.agent.checkpoint_scope import (
                    product_context_hash,
                )

                if (
                    not expected_context_hash
                    or product_context_hash(conn, run) != expected_context_hash
                ):
                    raise ValueError(
                        "Product research context changed before the paid request"
                    )
            if conn.execute(
                "SELECT 1 FROM provider_usage_requests WHERE execution_id=?",
                (scope["execution_id"],),
            ).fetchone():
                raise ValueError("Historical paid responses were not checkpointed")
            text, digest = encoded(
                {
                    "contract": f"provider-response-checkpoint.v{context_version}",
                    "authorization": effect["authorization_snapshot_digest"],
                    "definition": source_definition(
                        conn, run, include_product=context_version == 2
                    ),
                }
            )
            conn.execute(
                "INSERT INTO provider_checkpoint_scopes VALUES (?,?,?)",
                (scope["execution_id"], text, digest),
            )
        transaction.commit()
    except Exception:
        transaction.rollback()
        raise


def read_response(*, ordinal, request_hash, model, lock_token, **scope):
    conn = get_connection()
    require_scope(conn, lock_token=lock_token, **scope)
    row = conn.execute(
        "SELECT r.*, c.content,c.content_hash FROM provider_usage_requests r LEFT JOIN provider_response_checkpoints c ON c.call_id=r.call_id WHERE r.execution_id=? AND r.request_ordinal=?",
        (scope["execution_id"], ordinal),
    ).fetchone()
    if row is None:
        count = conn.execute(
            "SELECT count(*) FROM provider_usage_requests WHERE execution_id=?",
            (scope["execution_id"],),
        ).fetchone()[0]
        if ordinal != count or ordinal >= 200:
            raise ValueError("Checkpoint request sequence changed or exhausted")
        return None
    if row["request_hash"] != request_hash or row["requested_model"] != model:
        raise ValueError("Checkpoint request payload changed")
    if row["content"] is None or sha(row["content"]) != row["content_hash"]:
        raise ValueError("Paid response is unavailable or corrupt; never repeat it")
    return {"content": row["content"]}


def save_response(conn, *, call_id, checkpoint):
    if (
        set(checkpoint) != {"content", "ordinal"}
        or type(checkpoint["content"]) is not str
    ):
        raise ValueError("Checkpoint response must be bounded text")
    text = checkpoint["content"]
    row = conn.execute(
        "SELECT request_ordinal,execution_id FROM provider_usage_requests WHERE call_id=?",
        (call_id,),
    ).fetchone()
    if (
        row is None
        or row["request_ordinal"] != checkpoint["ordinal"]
        or len(text.encode()) > 131072
    ):
        raise ValueError("Checkpoint response scope or size is invalid")
    existing = conn.execute(
        "SELECT content,content_hash FROM provider_response_checkpoints WHERE call_id=?",
        (call_id,),
    ).fetchone()
    if existing:
        if existing["content"] != text or existing["content_hash"] != sha(text):
            raise ValueError("Checkpoint response conflicts with saved evidence")
        return
    total = conn.execute(
        "SELECT coalesce(sum(length(CAST(c.content AS BLOB))),0) FROM provider_response_checkpoints c JOIN provider_usage_requests r ON r.call_id=c.call_id WHERE r.execution_id=?",
        (row["execution_id"],),
    ).fetchone()[0]
    if total + len(text.encode()) > 8388608:
        raise ValueError("Checkpoint response storage bound reached")
    conn.execute(
        "INSERT INTO provider_response_checkpoints VALUES (?,?,?)",
        (call_id, text, sha(text)),
    )


def _frontier(conn, execution_id):
    rows = conn.execute(
        "SELECT r.call_id,r.request_ordinal,r.request_hash,r.credential_fingerprint,c.content,c.content_hash,o.observation_json,o.observation_hash FROM provider_usage_requests r LEFT JOIN provider_response_checkpoints c ON c.call_id=r.call_id LEFT JOIN provider_usage_observations o ON o.call_id=r.call_id WHERE r.execution_id=? ORDER BY r.request_ordinal",
        (execution_id,),
    ).fetchall()
    if not rows or len(rows) > 200:
        raise ValueError("Complete paid response checkpoints are required")
    members = []
    for ordinal, row in enumerate(rows):
        if (
            row["request_ordinal"] != ordinal
            or row["content"] is None
            or sha(row["content"]) != row["content_hash"]
            or not row["observation_json"]
        ):
            raise ValueError("Missing or ambiguous paid response; continuation blocked")
        observation = decoded(row["observation_json"], row["observation_hash"])
        if (
            observation["outcome"] != "response"
            or observation["charge"] is None
            or observation["is_byok"] is not False
        ):
            raise ValueError("Unresolved provider charge; continuation blocked")
        members.append(
            {
                "call_id": row["call_id"],
                "request_hash": row["request_hash"],
                "content_hash": row["content_hash"],
                "usage_hash": row["observation_hash"],
                "credential_fingerprint": row["credential_fingerprint"],
            }
        )
    return encoded(members)[1], len(members)


def pause_checkpoint(*, lock_token, **scope):
    conn = get_connection()
    transaction = JoinedTransaction(conn, "provider_checkpoint_pause")
    try:
        run, _, _, manifest = require_scope(conn, lock_token=lock_token, **scope)
        if manifest is None:
            raise ValueError("No checkpoint scope exists")
        frontier, count = _frontier(conn, scope["execution_id"])
        wait_id = str(uuid.uuid4())
        now = _now()
        payload, digest = encoded(
            {
                "wait_id": wait_id,
                "execution_id": scope["execution_id"],
                "manifest_hash": manifest["manifest_hash"],
                "frontier": frontier,
                "responses": count,
            }
        )
        conn.execute(
            "INSERT INTO provider_checkpoint_waits VALUES (?,?,?,?,?)",
            (wait_id, scope["execution_id"], payload, digest, now),
        )
        conn.execute(
            "UPDATE agent_runs SET status='paused',error_text=?,updated_at=? WHERE id=?",
            (str(ProviderCheckpointPending()), now, scope["workflow_id"]),
        )
        _event(conn, run, scope["action_id"], "run_paused", "paused", wait_id, digest)
        transaction.commit()
        return {"checkpoint_digest": digest, "saved_responses": count}
    except Exception:
        transaction.rollback()
        raise


def checkpoint_state(*, tenant_id, workflow_id, action_id, review_only=False):
    conn = get_connection()
    effect = conn.execute(
        "SELECT execution_id,status FROM approval_effect_executions WHERE tenant_id=? AND workflow_id=? AND action_id=?",
        (tenant_id, workflow_id, action_id),
    ).fetchone()
    if effect is None:
        return {"available": False, "reason": "No checkpointed effect exists"}
    saved = conn.execute("SELECT count(*) FROM provider_response_checkpoints c JOIN provider_usage_requests r ON r.call_id=c.call_id WHERE r.execution_id=?", (effect[0],)).fetchone()[0]
    if effect["status"] != "started":
        return {"available": False, "saved_responses": saved,
                "reason": f"This action has ended. {saved} saved paid response(s) are retained for inspection; they do not authorize restarting a failed action." if saved else "This action has ended and has no saved paid responses."}
    row = conn.execute(
        "SELECT w.* FROM provider_checkpoint_waits w LEFT JOIN provider_checkpoint_resumes r ON r.wait_id=w.wait_id WHERE w.execution_id=? AND r.wait_id IS NULL ORDER BY w.rowid DESC LIMIT 1",
        (effect[0],),
    ).fetchone()
    if row is None:
        return {
            "available": False,
            "reason": "No saved continuation is available; historical responses cannot be reconstructed",
        }
    payload = decoded(row["checkpoint_json"], row["checkpoint_digest"])
    scope = dict(
        tenant_id=tenant_id,
        workflow_id=workflow_id,
        action_id=action_id,
        execution_id=effect[0],
    )
    _, _, _, manifest = require_scope(
        conn, paused=True, review_only=review_only, **scope
    )
    frontier, count = _frontier(conn, effect[0])
    if manifest is None or payload != {
        "wait_id": row["wait_id"],
        "execution_id": effect[0],
        "manifest_hash": manifest["manifest_hash"],
        "frontier": frontier,
        "responses": count,
    }:
        raise ValueError("Checkpoint evidence changed")
    result = {
        "available": True,
        "checkpoint_digest": row["checkpoint_digest"],
        "saved_responses": count,
        "execution_id": effect[0],
        "wait_id": row["wait_id"],
    }
    if review_only:
        try:
            require_scope(conn, paused=True, **scope)
            result["authorization_required"] = False
        except ValueError:
            result["authorization_required"] = True
        declaration = provider_budget.get_declaration(
            tenant_id=tenant_id, workflow_id=workflow_id
        )
        usage = provider_budget._recorded_usage(
            conn, tenant_id=tenant_id, workflow_id=workflow_id
        )
        if declaration:
            verify_charges(
                usage,
                ceiling=declaration["ceiling"],
                provider_usage=usage["observed_charge"],
            )
            result.update(
                original_ceiling=declaration["ceiling"],
                recorded_charge=usage["observed_charge"],
                maximum_replacement_ceiling=str(
                    (
                        Decimal(declaration["ceiling"])
                        - Decimal(usage["observed_charge"])
                    ).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
                ),
            )
    return result


def abandonment_state(*, tenant_id, workflow_id, action_id):
    """Prove a settled, unconsumed wait is quiescent, without renewing authority.

    Expired session or action approval must not prevent a fresh human cancel
    decision. This predicate grants neither replay nor provider dispatch.
    """
    conn = get_connection()
    row = conn.execute(
        """SELECT e.*, r.status AS run_status,r.lock_token,a.status AS action_status,
                  a.capability_name,s.manifest_json,s.manifest_hash
           FROM approval_effect_executions e JOIN agent_runs r ON r.id=e.workflow_id
           JOIN agent_actions a ON a.id=e.action_id AND a.agent_run_id=r.id
           JOIN provider_checkpoint_scopes s ON s.execution_id=e.execution_id
           WHERE e.tenant_id=? AND e.workflow_id=? AND e.action_id=? AND r.client_id=?""",
        (tenant_id, workflow_id, action_id, tenant_id),
    ).fetchone()
    if row is None or (
        row["run_status"] != "paused"
        or row["lock_token"]
        or row["action_status"] != "executing"
        or row["status"] != "started"
        or row["capability_name"] != "freeze_retrieval_protocol"
    ):
        return None
    wait = conn.execute(
        "SELECT * FROM provider_checkpoint_waits WHERE execution_id=? ORDER BY rowid DESC LIMIT 1",
        (row["execution_id"],),
    ).fetchone()
    if (
        wait is None
        or conn.execute(
            "SELECT 1 FROM provider_checkpoint_resumes WHERE wait_id=?",
            (wait["wait_id"],),
        ).fetchone()
    ):
        return None
    snapshot = json.loads(row["authorization_snapshot_json"])
    if (
        approval_effect_start_snapshot_digest(snapshot)
        != row["authorization_snapshot_digest"]
    ):
        raise ValueError("Checkpoint original authorization is corrupt")
    manifest = decoded(row["manifest_json"], row["manifest_hash"])
    if (
        manifest.get("contract")
        not in {"provider-response-checkpoint.v1", "provider-response-checkpoint.v2"}
        or manifest.get("authorization") != row["authorization_snapshot_digest"]
    ):
        raise ValueError("Checkpoint original scope is corrupt")
    experiment_id = snapshot["executable_inputs"]["experiment_id"]
    experiment = conn.execute(
        "SELECT protocol_snapshot_version FROM experiments WHERE id=? AND client_id=?",
        (experiment_id, tenant_id),
    ).fetchone()
    if (
        experiment is None
        or experiment[0]
        or conn.execute(
            "SELECT 1 FROM experiment_retrieval_snapshots WHERE experiment_id=?",
            (experiment_id,),
        ).fetchone()
    ):
        raise ValueError("Written retrieval evidence requires separate reconciliation")
    frontier, count = _frontier(conn, row["execution_id"])
    payload = decoded(wait["checkpoint_json"], wait["checkpoint_digest"])
    if payload != {
        "wait_id": wait["wait_id"],
        "execution_id": row["execution_id"],
        "manifest_hash": row["manifest_hash"],
        "frontier": frontier,
        "responses": count,
    }:
        raise ValueError("Checkpoint wait is incomplete or changed")
    return {
        "action_id": action_id,
        "execution_id": row["execution_id"],
        "wait_id": wait["wait_id"],
        "checkpoint_digest": wait["checkpoint_digest"],
        "saved_responses": count,
    }


def abandon_waits(conn, *, tenant_id, workflow_id, confirmations):
    """Called only inside the existing exact cancellation transaction."""
    actions = {entry["action_id"] for entry in confirmations}
    unresolved = {
        row[0]
        for row in conn.execute(
            """SELECT id FROM agent_actions WHERE agent_run_id=? AND status='executing'
           UNION SELECT action_id FROM approval_effect_executions
           WHERE workflow_id=? AND status IN ('started','uncertain')""",
            (workflow_id, workflow_id),
        )
    }
    if actions != unresolved or len(actions) != len(confirmations):
        raise ValueError("Unrelated in-flight work blocks checkpoint abandonment")
    for entry in confirmations:
        if (
            abandonment_state(
                tenant_id=tenant_id,
                workflow_id=workflow_id,
                action_id=entry["action_id"],
            )
            != entry
        ):
            raise ValueError("Checkpoint abandonment evidence changed")
    for entry in confirmations:
        conn.execute(
            "UPDATE approval_effect_executions SET status='uncertain',error_code='checkpoint_abandoned',updated_at=? WHERE execution_id=?",
            (_now(), entry["execution_id"]),
        )
        conn.execute(
            "UPDATE agent_actions SET status='failed',error_text='Checkpoint abandoned by confirmed cancellation; paid evidence retained',updated_at=? WHERE id=?",
            (_now(), entry["action_id"]),
        )


def resume_checkpoint(
    *, checkpoint_digest, lock_token, principal_id, snapshot, authorize, **scope
):
    conn = get_connection()
    transaction = JoinedTransaction(conn, "provider_checkpoint_resume")
    try:
        run, _, effect, _ = require_scope(
            conn, paused=True, lock_token=lock_token, **scope
        )
        state = checkpoint_state(
            **{k: scope[k] for k in ("tenant_id", "workflow_id", "action_id")}
        )
        if (
            not state["available"]
            or state["checkpoint_digest"] != checkpoint_digest
            or state["execution_id"] != scope["execution_id"]
            or run["principal_id"] != principal_id
            or run.get("error_text", run.get("error"))
            != str(ProviderCheckpointPending())
        ):
            raise ValueError("Exact checkpoint confirmation is unavailable")
        head = conn.execute(
            "SELECT anchors_json FROM agent_events WHERE agent_run_id=? ORDER BY rowid DESC LIMIT 1",
            (scope["workflow_id"],),
        ).fetchone()
        if (
            head is None
            or json.loads(head[0]).get("checkpoint_digest") != checkpoint_digest
        ):
            raise ValueError("Run changed after the checkpoint was reviewed")
        declaration = provider_budget.get_policy(
            tenant_id=scope["tenant_id"],
            workflow_id=scope["workflow_id"],
            credential_fingerprint=snapshot["credential_fingerprint"],
        )
        if declaration is None:
            raise ValueError("Checkpoint continuation requires its original budget")
        require_key(
            snapshot,
            ceiling=declaration["ceiling"],
            dispatch=True,
            credit_only=policy_credit_only(declaration),
        )
        provider_budget.verify_policy_usage(conn, policy=declaration, snapshot=snapshot)
        authorization = authorize()
        if (
            authorization.authorization_source_digest
            != effect["authorization_source_digest"]
            or authorization.envelope_digest != effect["approval_envelope_digest"]
        ):
            raise ValueError("Original checkpoint approval changed")
        text, digest = encoded(snapshot)
        now = _now()
        conn.execute(
            "INSERT INTO provider_checkpoint_resumes VALUES (?,?,?,?,?)",
            (state["wait_id"], text, digest, principal_id, now),
        )
        conn.execute(
            "UPDATE agent_runs SET status='running',error_text=NULL,updated_at=? WHERE id=?",
            (now, scope["workflow_id"]),
        )
        _event(
            conn,
            run,
            scope["action_id"],
            "run_resumed",
            "running",
            state["wait_id"],
            checkpoint_digest,
        )
        transaction.commit()
        return authorization
    except Exception:
        transaction.rollback()
        raise


def _event(conn, run, action_id, event_type, status, wait_id, digest, *, grant_id=None):
    approval_persistence.insert_agent_audit_event_locked(
        conn,
        workflow_id=run["id"],
        action_id=action_id,
        event={
            "event_type": event_type,
            "status": status,
            "principal_type": "human",
            "principal_id": run["principal_id"],
            "note": "Human checkpoint recovery authorization"
            if grant_id
            else "Checkpointed provider billing continuation",
            "anchors": {
                "checkpoint_digest": digest,
                "wait_id": wait_id,
                **({"provider_recovery_grant_id": grant_id} if grant_id else {}),
            },
        },
    )
